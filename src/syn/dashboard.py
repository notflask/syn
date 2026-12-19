"""SYN v1.0 HTTP dashboard, Streamable HTTP MCP gateway, OAuth 2.1 server and background workers."""
import asyncio
import base64
import logging
from contextlib import asynccontextmanager
from contextvars import ContextVar
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import string
import sys
import time
from urllib.parse import parse_qs, urlencode, urlsplit

from cryptography.fernet import Fernet, InvalidToken
import httpx
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from starlette.routing import Route
import uvicorn

from . import __version__
from .backup import list_backups, snapshot, verify_snapshot
from .core import ArchiveEnvelope, ROLES, Store, SynError, bounded
from .drive import Drive, SCOPES, Sync, identifier
from .hooks import client_snippet
from .oauth import (
    authenticate_bearer,
    authorization_server_metadata,
    create_authorization_code,
    exchange_code,
    get_client,
    protected_resource_metadata,
    redirect_with_params,
    refresh_access_token,
    register_client,
    render_consent_page,
    revoke_token,
)
from .revisions import change
from .server import make_server
from .system import (
    check_for_updates,
    configure_update,
    get_costs,
    get_update_status,
    prepare_update_backup,
    resource_stats,
    update_costs,
)

current = ContextVar("client")
WEB = Path(__file__).parent / "web"
TOKEN_URL = "https://oauth2.googleapis.com/token"
DRIVE = "https://www.googleapis.com/drive/v3/"
SESSION_TTL = 28800


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def password(value: str, salt: bytes) -> bytes:
    return hashlib.scrypt(value.encode(), salt=salt, n=32768, r=8, p=1, maxmem=67108864)


def setup(directory: Path, login: str, origin: str) -> str:
    login = bounded(login.strip(), 80)
    origin = origin.rstrip("/")
    url = urlsplit(origin)
    if (
        not url.hostname
        or url.username
        or url.path
        or url.query
        or url.fragment
        or (url.scheme != "https" and origin not in ("http://127.0.0.1:8765", "http://localhost:8765"))
    ):
        raise ValueError("HTTPS-Adresse ohne Pfad oder lokale Standardadresse erforderlich")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = directory / "archive.key"
    if not key.exists():
        if (directory / "syn.db").exists() and not os.getenv("SYN_ARCHIVE_KEY"):
            raise ValueError("Für bestehende Datenbank ursprünglichen SYN_ARCHIVE_KEY bereitstellen")
        material = os.environ.get("SYN_ARCHIVE_KEY", "").encode() or Fernet.generate_key()
        Fernet(material)
        with key.open("xb") as file:
            file.write(material)
        try:
            os.chmod(key, 0o600)
        except OSError:
            pass
    store = open_store(directory)
    with store.connection(True) as db:
        if db.execute("SELECT 1 FROM admin").fetchone():
            raise ValueError("Bereits eingerichtet. Start mit python -m syn.dashboard serve")
        secret = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(24))
        salt = secrets.token_bytes(16)
        db.execute("INSERT INTO admin VALUES(1,?,?,?,?)", (login, salt, password(secret, salt), origin))
        db.execute("INSERT OR IGNORE INTO spaces(id,name) VALUES ('project','Projekt')")
    return secret


def open_store(directory: Path) -> Store:
    return Store(directory / "syn.db", ArchiveEnvelope((directory / "archive.key").read_bytes().strip()))


def application(store: Store):
    backup_lock = asyncio.Lock()
    backup_info = {}

    async def backup(force=False):
        async with backup_lock:
            try:
                created = await asyncio.to_thread(snapshot, store, force)
                backup_info.pop("error", None)
                if created:
                    backup_info["last"] = created
            except Exception as exc:
                backup_info["error"] = type(exc).__name__

    sync = Sync(store)
    store.drive_verify = sync.verify
    store.drive_verify_batch = sync.verify_many
    with store.connection() as db:
        admin = db.execute("SELECT * FROM admin").fetchone()
        origin = admin["origin"]
    failures = []
    oauth_reg_hits = []
    pending = {}
    oauth_csrf = {}
    secure = origin.startswith("https:")
    callback = origin + "/google/callback"
    host = urlsplit(origin).netloc

    mcp = make_server(
        store,
        current.get,
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[host],
            allowed_origins=[origin],
        ),
    )
    app = mcp.streamable_http_app()
    original_lifespan = app.router.lifespan_context

    def setting(name, value=None, clear=False):
        with store.connection(value is not None or clear) as db:
            if clear:
                db.execute("DELETE FROM settings WHERE name=?", (name,))
            elif value is not None:
                db.execute(
                    "INSERT OR REPLACE INTO settings VALUES(?,?)",
                    (name, store.archive.seal(json.dumps(value).encode())),
                )
            else:
                row = db.execute("SELECT value FROM settings WHERE name=?", (name,)).fetchone()
                return json.loads(store.archive.cipher.decrypt(row[0])) if row else {}

    def session_valid(sid: str, now: int) -> bool:
        if not sid:
            return False
        shash = digest(sid)
        with store.connection(True) as db:
            db.execute("DELETE FROM sessions WHERE expires_at<=?", (now,))
            row = db.execute(
                "UPDATE sessions SET last_seen=? WHERE sid=? AND expires_at>? RETURNING sid",
                (now, shash, now),
            ).fetchone()
            return bool(row)

    def create_session(now: int, label: str = "") -> str:
        sid = secrets.token_urlsafe(32)
        with store.connection(True) as db:
            db.execute("DELETE FROM sessions WHERE expires_at<=?", (now,))
            db.execute(
                "INSERT INTO sessions(sid,created_at,expires_at,last_seen,label) VALUES(?,?,?,?,?)",
                (digest(sid), now, now + SESSION_TTL, now, label[:80]),
            )
        return sid

    def destroy_session(sid: str):
        if not sid:
            return
        with store.connection(True) as db:
            db.execute("DELETE FROM sessions WHERE sid=?", (digest(sid),))

    def clear_all_sessions():
        with store.connection(True) as db:
            db.execute("DELETE FROM sessions")
        pending.clear()
        oauth_csrf.clear()

    @asynccontextmanager
    async def lifespan(app):
        last_prune = [0.0]

        async def worker():
            while True:
                await backup()
                sync_cfg = setting("drive_sync")
                if sync.config() and sync_cfg:
                    await asyncio.to_thread(sync.cycle)
                if time.monotonic() - last_prune[0] > 3600:
                    retention = setting("activity_retention")
                    await asyncio.to_thread(
                        store.prune_activity,
                        int(retention.get("max_rows", 5000)),
                        int(retention.get("max_age_days", 90)),
                    )
                    last_prune[0] = time.monotonic()
                await asyncio.to_thread(store.memory.maybe_unload)
                interval = max(30, min(int(sync_cfg.get("interval_sec", 60) if sync_cfg else 60), 3600))
                await asyncio.sleep(interval)

        async def index_memory():
            while True:
                count = await asyncio.to_thread(store.memory.index)
                await asyncio.sleep(1 if count else 5)

        async with original_lifespan(app):
            indexing = asyncio.create_task(index_memory())
            task = asyncio.create_task(worker())
            try:
                yield
            finally:
                task.cancel()
                indexing.cancel()
                await asyncio.gather(task, indexing, return_exceptions=True)

    app.router.lifespan_context = lifespan

    async def google_files(config):
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(TOKEN_URL, data={**config, "grant_type": "refresh_token"})
            response.raise_for_status()
            headers = {"Authorization": "Bearer " + response.json()["access_token"]}
            params = {
                "q": "trashed=false and mimeType!='application/vnd.google-apps.folder'",
                "fields": "nextPageToken,incompleteSearch,files(id,name,modifiedTime,size,mimeType)",
                "pageSize": 1000,
                "orderBy": "modifiedTime desc",
                "spaces": "drive",
            }
            count, recent = 0, []
            while True:
                result = await client.get(DRIVE + "files", headers=headers, params=params)
                result.raise_for_status()
                page = result.json()
                if page.get("incompleteSearch"):
                    raise ValueError()
                count += len(page["files"])
                recent.extend(page["files"][: max(0, 30 - len(recent))])
                if not page.get("nextPageToken"):
                    return {"count": count, "files": recent, "at": int(time.time())}
                params["pageToken"] = page["nextPageToken"]

    def _parse_basic_auth(header: str):
        if not header.startswith("Basic "):
            return None, None
        try:
            decoded = base64.b64decode(header[6:].strip()).decode("utf-8")
            cid, csec = decoded.split(":", 1)
            return cid, csec
        except Exception:
            return None, None

    async def oauth_endpoint(request: Request):
        path = request.url.path
        now = int(time.time())
        if path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"):
            return JSONResponse(protected_resource_metadata(origin))
        if path == "/.well-known/oauth-authorization-server":
            return JSONResponse(authorization_server_metadata(origin))
        if path == "/oauth/register":
            oauth_reg_hits[:] = [t for t in oauth_reg_hits if now - t < 300]
            if len(oauth_reg_hits) >= 20:
                return JSONResponse({"error": "too_many_requests"}, status_code=429)
            oauth_reg_hits.append(now)
            body = await request.json()
            try:
                return JSONResponse(register_client(store, body), status_code=201)
            except SynError as exc:
                return JSONResponse({"error": "invalid_client_metadata", "error_description": str(exc)}, status_code=400)
        if path == "/oauth/authorize":
            sid = request.cookies.get("syn", "")
            logged_in = session_valid(sid, now)
            if request.method == "GET":
                q = request.query_params
                client_id = q.get("client_id", "")
                redirect_uri = q.get("redirect_uri", "")
                response_type = q.get("response_type", "")
                code_challenge = q.get("code_challenge", "")
                challenge_method = q.get("code_challenge_method", "")
                state = q.get("state", "")
                scope = q.get("scope", "")
                client = get_client(store, client_id)
                if not client or redirect_uri not in client["redirect_uris"]:
                    return HTMLResponse("Ungültiger OAuth-Client oder Weiterleitungsadresse.", status_code=400)
                if response_type != "code" or challenge_method != "S256" or not code_challenge:
                    return RedirectResponse(
                        redirect_with_params(redirect_uri, {"error": "invalid_request", **({"state": state} if state else {})})
                    )
                csrf = secrets.token_urlsafe(24)
                oauth_csrf[csrf] = now + 600
                spaces = sorted((s for s in store.list_spaces() if s["enabled"]), key=lambda s: s["id"] != "project")
                html_doc = render_consent_page(
                    client_name=client["client_name"],
                    redirect_uri=redirect_uri,
                    spaces=spaces,
                    csrf=csrf,
                    params={
                        "client_id": client_id,
                        "redirect_uri": redirect_uri,
                        "code_challenge": code_challenge,
                        "state": state,
                        "scope": scope,
                    },
                    logged_in=logged_in,
                )
                return HTMLResponse(html_doc)
            # POST /oauth/authorize
            form_raw = (await request.body()).decode("utf-8", errors="ignore")
            form = {k: v[0] for k, v in parse_qs(form_raw, keep_blank_values=True).items()}
            csrf = form.get("csrf", "")
            if oauth_csrf.pop(csrf, 0) < now:
                return HTMLResponse("Anfrage abgelaufen. Bitte erneut starten.", status_code=400)
            client_id = form.get("client_id", "")
            redirect_uri = form.get("redirect_uri", "")
            state = form.get("state", "")
            client = get_client(store, client_id)
            if not client or redirect_uri not in client["redirect_uris"]:
                return HTMLResponse("Ungültiger OAuth-Client.", status_code=400)
            if form.get("decision") != "allow":
                return RedirectResponse(
                    redirect_with_params(redirect_uri, {"error": "access_denied", **({"state": state} if state else {})}),
                    status_code=302,
                )
            new_sid = None
            if not logged_in:
                failures[:] = [t for t in failures if now - t < 60]
                if len(failures) >= 8:
                    return HTMLResponse("Zu viele Anmeldeversuche. Bitte warten.", status_code=429)
                with store.connection() as db:
                    row = db.execute("SELECT * FROM admin").fetchone()
                try:
                    ok = hmac.compare_digest(password(bounded(form.get("password", ""), 256), row["salt"]), row["verifier"]) and form.get("login", "") == row["login"]
                except SynError:
                    ok = False
                if not ok:
                    failures.append(now)
                    csrf2 = secrets.token_urlsafe(24)
                    oauth_csrf[csrf2] = now + 600
                    spaces = sorted((s for s in store.list_spaces() if s["enabled"]), key=lambda s: s["id"] != "project")
                    return HTMLResponse(
                        render_consent_page(
                            client_name=client["client_name"],
                            redirect_uri=redirect_uri,
                            spaces=spaces,
                            csrf=csrf2,
                            params={k: form.get(k, "") for k in ("client_id", "redirect_uri", "code_challenge", "state", "scope")},
                            logged_in=False,
                            error="Anmeldung fehlgeschlagen",
                        ),
                        status_code=401,
                    )
                new_sid = create_session(now, "OAuth-Freigabe")
            code = create_authorization_code(
                store,
                client_id,
                redirect_uri,
                form.get("code_challenge", ""),
                form.get("scope", ""),
                form.get("space", "project"),
                form.get("role", "writer"),
            )
            params = {"code": code}
            if state:
                params["state"] = state
            response = RedirectResponse(redirect_with_params(redirect_uri, params), status_code=302)
            if new_sid:
                response.set_cookie("syn", new_sid, httponly=True, secure=secure, samesite="lax", max_age=SESSION_TTL)
            return response
        if path == "/oauth/token":
            ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
            if ctype == "application/json":
                form = await request.json()
            else:
                body = (await request.body()).decode("utf-8", errors="ignore")
                form = {k: v[0] for k, v in parse_qs(body, keep_blank_values=True).items()}
            basic_id, basic_secret = _parse_basic_auth(request.headers.get("authorization", ""))
            client_id = form.get("client_id") or basic_id or ""
            client_secret = form.get("client_secret") or basic_secret
            grant_type = form.get("grant_type", "")
            try:
                if grant_type == "authorization_code":
                    tokens = exchange_code(
                        store,
                        client_id,
                        client_secret,
                        form.get("code", ""),
                        form.get("redirect_uri", ""),
                        form.get("code_verifier", ""),
                    )
                elif grant_type == "refresh_token":
                    tokens = refresh_access_token(store, client_id, client_secret, form.get("refresh_token", ""))
                else:
                    return JSONResponse({"error": "unsupported_grant_type"}, status_code=400)
                return JSONResponse(tokens)
            except SynError as exc:
                return JSONResponse({"error": "invalid_grant", "error_description": str(exc)}, status_code=400)
        if path == "/oauth/revoke":
            body = (await request.body()).decode("utf-8", errors="ignore")
            form = {k: v[0] for k, v in parse_qs(body, keep_blank_values=True).items()}
            revoke_token(store, form.get("token", ""))
            return JSONResponse({})
        return JSONResponse({"error": "not_found"}, status_code=404)

    async def endpoint(request: Request):
        path = request.url.path
        if path == "/healthz":
            with store.connection() as db:
                db.execute("SELECT 1").fetchone()
            return JSONResponse({"status": "ok", "version": __version__})
        if path in ("/", "/app.js", "/graph.js", "/style.css", "/favicon.svg"):
            return FileResponse(WEB / ("index.html" if path == "/" else path[1:]))
        now = int(time.time())
        sid = request.cookies.get("syn", "")

        def fail(reason="Anfrage ungültig", status=400):
            return JSONResponse({"error": reason}, status_code=status)

        data = {}
        if request.method == "POST":
            ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
            if request.headers.get("origin") != origin or ctype != "application/json":
                return fail("Ursprung ungültig", 403)
            data = await request.json()
        if path == "/api/login":
            failures[:] = [t for t in failures if now - t < 60]
            if len(failures) >= 8:
                return fail("Bitte eine Minute warten", 429)
            with store.connection() as db:
                row = db.execute("SELECT * FROM admin").fetchone()
            try:
                ok = (
                    hmac.compare_digest(password(bounded(data["password"], 256), row["salt"]), row["verifier"])
                    and data["login"] == row["login"]
                )
            except (KeyError, SynError):
                ok = False
            if not ok:
                failures.append(now)
                return fail("Anmeldung fehlgeschlagen", 401)
            ua = request.headers.get("user-agent", "")[:60]
            sid = create_session(now, ua)
            response = JSONResponse({})
            response.set_cookie("syn", sid, httponly=True, secure=secure, samesite="lax", max_age=SESSION_TTL)
            return response
        if not session_valid(sid, now):
            return fail("Bitte anmelden", 401)
        if path == "/api/logout":
            destroy_session(sid)
            pending.pop(sid, None)
            response = JSONResponse({})
            response.delete_cookie("syn")
            return response
        if path == "/api/state":
            with store.connection() as db:
                def rows(sql, params=()):
                    return [dict(row) for row in db.execute(sql, params)]

                raw_clients = rows(
                    """SELECT c.principal,c.label,c.last_used,
                        (c.digest IS NOT NULL) AS has_api_key,
                        (SELECT count(*) FROM oauth_tokens t WHERE t.principal=c.principal AND t.refresh_expires_at>unixepoch()) AS oauth_sessions
                       FROM clients c
                       WHERE c.digest IS NOT NULL
                          OR EXISTS(SELECT 1 FROM oauth_tokens t WHERE t.principal=c.principal AND t.refresh_expires_at>unixepoch())
                       ORDER BY c.label"""
                )
                grants_all = rows("SELECT principal,space,role FROM grants ORDER BY space")
                grants_by_principal = {}
                for g in grants_all:
                    grants_by_principal.setdefault(g["principal"], []).append({"space": g["space"], "role": g["role"]})
                clients_out = []
                for c in raw_clients:
                    g_list = grants_by_principal.get(c["principal"], [])
                    primary = g_list[0] if g_list else {"space": "", "role": ""}
                    clients_out.append(
                        {
                            **c,
                            "space": primary["space"],
                            "role": primary["role"],
                            "grants": g_list,
                            "auth_type": "oauth" if (not c["has_api_key"] and c["oauth_sessions"] > 0) else "bearer",
                        }
                    )
                backups_meta = list_backups(store)
                return JSONResponse(
                    dict(
                        version=__version__,
                        origin=origin,
                        login=db.execute("SELECT login FROM admin").fetchone()[0],
                        callback=callback,
                        connected=bool(setting("google")),
                        drive=setting("inventory"),
                        failed=db.execute("SELECT count(*) FROM jobs WHERE status='failed'").fetchone()[0],
                        memory=store.memory.status(),
                        backups=[b["name"] for b in backups_meta],
                        backups_meta=backups_meta,
                        backup_info=backup_info,
                        backup_export=setting("drive_backup_export"),
                        approvals=rows(
                            """SELECT a.*,i.title,i.space FROM approvals a JOIN items i ON i.id=a.item
                            WHERE a.rev=i.rev ORDER BY a.created DESC LIMIT 100"""
                        ),
                        sync=setting("drive_sync"),
                        sync_status=setting("sync_status"),
                        cache=sync.cache.stats(),
                        spaces=rows("""SELECT s.id,s.name,s.drive_folder,s.enabled,
                            (SELECT count(*) FROM items i WHERE i.space=s.id AND i.state='live'
                             AND (i.expires_at IS NULL OR i.expires_at>unixepoch())) AS total
                            FROM spaces s WHERE s.enabled=1 ORDER BY s.id!='project',s.id"""),
                        usage=rows("""SELECT at/3600 AS hour,count(*) AS total FROM activity
                            WHERE at>=(unixepoch()/3600-23)*3600 AND action IN ('recall','read')
                            GROUP BY at/3600 ORDER BY hour"""),
                        all_spaces=rows("SELECT id,name,drive_folder,enabled FROM spaces ORDER BY id"),
                        clients=clients_out,
                        oauth_clients=rows("SELECT client_id,client_name,redirect_uris,created_at FROM oauth_clients ORDER BY created_at DESC LIMIT 50"),
                        sessions=rows("SELECT substr(sid,1,12) AS id,created_at,expires_at,last_seen,label FROM sessions WHERE expires_at>unixepoch() ORDER BY last_seen DESC"),
                        resources=resource_stats(store),
                        costs=get_costs(store),
                        update=get_update_status(store),
                        activity_retention=setting("activity_retention") or {"max_rows": 5000, "max_age_days": 90},
                        stats=rows(
                            """SELECT count(*) total,count(*) FILTER(WHERE kind='document') documents,
                            (SELECT count(*) FROM activity WHERE action='read') reads,
                            (SELECT count(*) FROM jobs WHERE status='ready') queued FROM items
                            WHERE state='live' AND (expires_at IS NULL OR expires_at>unixepoch())"""
                        )[0],
                        events=rows(
                            """SELECT a.id,at,action,coalesce(c.label,a.principal) actor,i.title,a.rev
                            FROM activity a LEFT JOIN clients c ON c.principal=a.principal
                            LEFT JOIN items i ON i.id=a.item AND i.state='live'
                            AND (i.expires_at IS NULL OR i.expires_at>unixepoch())
                            ORDER BY a.id DESC LIMIT 200"""
                        ),
                    )
                )
        if path == "/api/items":
            q = request.query_params
            return JSONResponse(
                store.browse_items(
                    space=q.get("space") or None,
                    query=q.get("q", ""),
                    kind=q.get("kind", ""),
                    limit=int(q.get("limit", 50)),
                    offset=int(q.get("offset", 0)),
                )
            )
        if path == "/api/graph":
            q = request.query_params
            return JSONResponse(
                await asyncio.to_thread(
                    store.memory_graph,
                    q.get("space") or None,
                    int(q.get("limit", 200)),
                )
            )
        if path == "/api/snippets":
            space = request.query_params.get("space") or "project"
            return JSONResponse(
                {
                    kind: client_snippet(kind, origin, space=space)
                    for kind in ("claude-code", "claude-desktop", "gemini", "codex", "antigravity", "chatgpt")
                }
            )
        if path == "/api/drive-folders":
            parent = request.query_params.get("parent", "root")
            return JSONResponse(await asyncio.to_thread(sync.list_folders, parent))
        if path == "/api/item-read":
            item_id = bounded(str(data.get("id", "")), 128)
            with store.connection() as db:
                row = db.execute(
                    "SELECT id,space,kind,origin,rev,state,title,source,created_at,updated_at,expires_at FROM items WHERE id=? AND state='live'",
                    (item_id,),
                ).fetchone()
                if not row:
                    return fail("Eintrag nicht gefunden", 404)
                chunks_rows = [
                    dict(c)
                    for c in db.execute(
                        "SELECT seq,locator,body FROM chunks WHERE item=? AND rev=? ORDER BY seq LIMIT 50",
                        (item_id, row["rev"]),
                    )
                ]
                entities_rows = [
                    tuple(e)
                    for e in db.execute(
                        "SELECT kind,name FROM entities WHERE item=? ORDER BY kind,name LIMIT 32",
                        (item_id,),
                    )
                ]
            return JSONResponse({**dict(row), "chunks": chunks_rows, "entities": entities_rows})
        if path == "/api/item-move":
            from .revisions import move_item
            with store.connection(True) as db:
                return JSONResponse(move_item(store, db, data["id"], int(data["rev"]), data["target"]))
        if path == "/api/item-delete":
            item_id = bounded(str(data.get("id", "")), 128)
            with store.connection() as db:
                row = db.execute("SELECT id,space,rev FROM items WHERE id=? AND state='live'", (item_id,)).fetchone()
                if not row:
                    return fail("Eintrag nicht gefunden", 404)
                admin_login = db.execute("SELECT login FROM admin").fetchone()[0]
            if "rev" in data and row["rev"] != data["rev"]:
                return fail("Revision geändert. Bitte neu laden.")
            admin_principal = "admin:" + admin_login
            store.grant(admin_principal, row["space"], "owner")
            req_id = "admin-del-" + secrets.token_hex(8)
            change(store, admin_principal, row["space"], row["id"], row["rev"], req_id)
            res = change(store, admin_principal, row["space"], row["id"], row["rev"], req_id, approve=True)
            await asyncio.to_thread(sync.cache.trim, 0, True)
            return JSONResponse(res)
        if path == "/api/password":
            new = bounded(data["new"], 256)
            if len(new) < 16:
                return fail("Mindestens 16 Zeichen erforderlich")
            with store.connection(True) as db:
                row = db.execute("SELECT * FROM admin").fetchone()
                if not hmac.compare_digest(password(data["old"], row["salt"]), row["verifier"]):
                    return fail("Aktuelles Passwort falsch")
                salt = secrets.token_bytes(16)
                db.execute("UPDATE admin SET verifier=?,salt=?", (password(new, salt), salt))
            clear_all_sessions()
            return JSONResponse({})
        if path == "/api/sessions-revoke":
            keep_current = bool(data.get("keep_current", True))
            cur_hash = digest(sid)
            with store.connection(True) as db:
                if keep_current:
                    db.execute("DELETE FROM sessions WHERE sid<>?", (cur_hash,))
                else:
                    db.execute("DELETE FROM sessions")
            return JSONResponse({})
        if path == "/api/client":
            action = data["action"]
            token = secrets.token_urlsafe(32)
            with store.connection(True) as db:
                if action == "create":
                    principal = "http-" + secrets.token_hex(16)
                    if data["role"] not in ROLES:
                        return fail()
                    db.execute(
                        "INSERT INTO clients VALUES(?,?,?,NULL)",
                        (principal, bounded(data["label"].strip(), 80), digest(token)),
                    )
                    db.execute("INSERT INTO grants VALUES(?,?,?)", (principal, data["space"], data["role"]))
                elif action in ("rotate", "revoke"):
                    principal = data["principal"]
                    if action == "rotate":
                        if not db.execute(
                            "UPDATE clients SET digest=? WHERE principal=? AND digest IS NOT NULL",
                            (digest(token), principal),
                        ).rowcount:
                            return fail()
                    else:
                        updated = db.execute("UPDATE clients SET digest=NULL WHERE principal=?", (principal,)).rowcount
                        if not updated:
                            return fail()
                        db.execute("DELETE FROM grants WHERE principal=?", (principal,))
                        db.execute("DELETE FROM oauth_tokens WHERE principal=?", (principal,))
                        token = None
                elif action == "grant_missing":
                    principal = bounded(str(data["principal"]), 128)
                    if not db.execute("""SELECT 1 FROM clients WHERE principal=? AND
                        (digest IS NOT NULL OR EXISTS (SELECT 1 FROM oauth_tokens t
                        WHERE t.principal=clients.principal AND refresh_expires_at>unixepoch()))""",
                        (principal,)).fetchone():
                        return fail("Kein aktiver Client", 404)
                    db.execute("""INSERT INTO grants(principal,space,role)
                        SELECT ?,id,'writer' FROM spaces WHERE enabled=1
                        ON CONFLICT(principal,space) DO NOTHING""", (principal,))
                    token = None
                elif action == "grant":
                    principal = bounded(str(data["principal"]), 128)
                    role = data["role"]
                    space = bounded(str(data["space"]), 128)
                    if role not in ROLES:
                        return fail("Ungültige Rolle")
                    if not db.execute("SELECT 1 FROM clients WHERE principal=?", (principal,)).fetchone():
                        return fail("Client unbekannt", 404)
                    db.execute(
                        "INSERT INTO grants VALUES(?,?,?) ON CONFLICT(principal,space) DO UPDATE SET role=excluded.role",
                        (principal, space, role),
                    )
                    token = None
                elif action == "ungrant":
                    principal = bounded(str(data["principal"]), 128)
                    space = bounded(str(data["space"]), 128)
                    db.execute("DELETE FROM grants WHERE principal=? AND space=?", (principal, space))
                    token = None
                else:
                    return fail()
            return JSONResponse({"token": token})
        if path == "/api/oauth-revoke":
            cid = bounded(str(data.get("client_id", "")), 128)
            with store.connection(True) as db:
                principals = [r[0] for r in db.execute("SELECT DISTINCT principal FROM oauth_tokens WHERE client_id=?", (cid,))]
                db.execute("DELETE FROM oauth_clients WHERE client_id=?", (cid,))
                for p in principals:
                    db.execute("DELETE FROM grants WHERE principal=?", (p,))
            return JSONResponse({})
        if path == "/api/space":
            action = data.get("action", "create")
            if action == "create":
                name = bounded(data["name"].strip(), 80)
                space_id = bounded(str(data.get("id") or name).strip(), 80)
                with store.connection(True) as db:
                    db.execute("INSERT INTO spaces(id,name) VALUES(?,?)", (space_id, name))
            elif action == "rename":
                store.rename_space(bounded(str(data["id"]), 128), bounded(data["name"].strip(), 80))
            elif action == "toggle":
                store.set_space_enabled(bounded(str(data["id"]), 128), bool(data["enabled"]))
            elif action == "folder":
                space_id = bounded(str(data["id"]), 128)
                folder = str(data.get("folder") or "").strip()
                if folder:
                    identifier(folder)
                with store.connection(True) as db:
                    db.execute("UPDATE spaces SET drive_folder=? WHERE id=?", (folder or None, space_id))
            else:
                return fail()
            return JSONResponse({})
        if path == "/api/google":
            state = secrets.token_urlsafe(32)
            config = {
                "client_id": bounded(data["client_id"].strip(), 512),
                "client_secret": bounded(data["client_secret"].strip(), 512),
            }
            pending[sid] = (state, config, now + 600)
            return JSONResponse(
                {
                    "url": "https://accounts.google.com/o/oauth2/v2/auth?"
                    + urlencode(
                        {
                            "client_id": config["client_id"],
                            "state": state,
                            "response_type": "code",
                            "prompt": "consent",
                            "access_type": "offline",
                            "redirect_uri": callback,
                            "scope": SCOPES,
                        }
                    )
                }
            )
        if path == "/google/callback":
            if sync.lock.locked():
                return RedirectResponse("/#google-error")
            state, config, until = pending.pop(sid, ("", {}, 0))
            if until < now or request.query_params.get("state") != state or "code" not in request.query_params:
                return RedirectResponse("/#google-error")
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.post(
                    TOKEN_URL,
                    data={
                        **config,
                        "code": request.query_params["code"],
                        "redirect_uri": callback,
                        "grant_type": "authorization_code",
                    },
                )
                response.raise_for_status()
                config["refresh_token"] = response.json()["refresh_token"]
            if not session_valid(sid, now):
                return fail()
            await backup(True)
            sync.invalidate_tokens()
            setting("inventory", clear=True)
            setting("drive_cursor", clear=True)
            setting("drive_sync", clear=True)
            with store.connection(True) as db:
                db.execute("UPDATE spaces SET drive_folder=NULL WHERE drive_folder IS NOT NULL")
            setting("google", config)
            return RedirectResponse("/#drive")
        if path == "/api/refresh":
            config = setting("google")
            inventory = await google_files(config)
            if config == setting("google") and session_valid(sid, now):
                setting("inventory", inventory)
            return JSONResponse({})
        if path == "/api/backup-file":
            requested = request.query_params.get("name", "").strip()
            bdir = store.path.parent / "backups"
            if requested:
                if not re.fullmatch(r"syn-[0-9]+\.bak", requested):
                    return fail("Ungültiger Sicherungsname", 400)
                target = bdir / requested
                if not target.exists():
                    return fail("Sicherung nicht gefunden", 404)
                return FileResponse(target, filename=target.name)
            files = sorted(bdir.glob("syn-*.bak"))
            if not files:
                return fail("Keine Sicherung vorhanden", 404)
            return FileResponse(files[-1], filename=files[-1].name)
        if path == "/api/backup-verify":
            requested = str(data.get("name", "")).strip()
            bdir = store.path.parent / "backups"
            if requested:
                if not re.fullmatch(r"syn-[0-9]+\.bak", requested):
                    return fail("Ungültiger Sicherungsname")
                target = bdir / requested
            else:
                files = sorted(bdir.glob("syn-*.bak"))
                if not files:
                    return fail("Keine Sicherung vorhanden", 404)
                target = files[-1]
            if not target.exists():
                return fail("Sicherung nicht gefunden", 404)
            info = await asyncio.to_thread(verify_snapshot, store.archive.cipher, target)
            return JSONResponse({"name": target.name, **info})
        if path == "/api/backup-export":
            await backup(True)
            uploaded = await asyncio.to_thread(sync.export_backup_now)
            return JSONResponse({"uploaded": uploaded})
        if path == "/api/retry":
            with store.connection(True) as db:
                db.execute(
                    """UPDATE jobs SET status='ready',attempts=0,due=unixepoch(),error_code=NULL
                    WHERE status='failed' AND op IN ('publish','forget')"""
                )
            return JSONResponse({})
        if path == "/api/backup":
            await backup(True)
            return JSONResponse(backup_info)
        if path == "/api/approval":
            key = (data["principal"], data["request_id"])
            with store.connection(True) as db:
                row = db.execute(
                    "SELECT a.*,i.space FROM approvals a JOIN items i ON i.id=a.item WHERE principal=? AND request_id=?",
                    key,
                ).fetchone()
                if not row:
                    return fail()
                if not data.get("approve"):
                    db.execute("DELETE FROM approvals WHERE principal=? AND request_id=?", key)
                    return JSONResponse({})
            result = change(store, row["principal"], row["space"], row["item"], row["rev"], row["request_id"], approve=True)
            await asyncio.to_thread(sync.cache.trim, 0, True)
            return JSONResponse(result)
        if path == "/api/memory":
            if "mode" in data:
                if data.get("mode") not in ("local", "text"):
                    return fail()
                store.memory.configure(data["mode"] == "local")
            cfg_keys = ("min_similarity", "uncertain_threshold", "idle_unload_sec", "batch_limit")
            if any(k in data for k in cfg_keys):
                store.memory.update_config({k: data[k] for k in cfg_keys if k in data})
            return JSONResponse(store.memory.status())
        if path == "/api/memory-index":
            count = await asyncio.to_thread(store.memory.index, 64)
            return JSONResponse({"indexed": count, **store.memory.status()})
        if path == "/api/memory-unload":
            await asyncio.to_thread(store.memory.unload)
            return JSONResponse(store.memory.status())
        if path == "/api/cache":
            mib = int(data["mib"])
            if not 0 <= mib <= 15360:
                return fail("Cache muss zwischen 0 und 15360 MiB liegen")
            setting("cache_limit", {"mib": mib})
            await asyncio.to_thread(sync.cache.trim)
            return JSONResponse({})
        if path == "/api/cache-clear":
            await asyncio.to_thread(sync.cache.trim, 0, True)
            return JSONResponse({})
        if path == "/api/sync":
            if not setting("google"):
                return fail("Google verbinden")
            await asyncio.to_thread(sync.cycle)
            return JSONResponse({})
        if path == "/api/restore":
            if not setting("drive_sync"):
                return fail("Archiv zuerst konfigurieren")
            return JSONResponse({"restored": await asyncio.to_thread(sync.restore)})
        if path == "/api/drive-config":
            if not setting("google") or not sync.lock.acquire(False):
                return fail("Google verbinden oder laufende Synchronisation abwarten")
            try:
                config = setting("google")
                previous = setting("drive_sync")
                source = data.get("source", "").strip()
                archive = data.get("archive", "").strip()
                space = data["space"]
                backup_to_drive = bool(data.get("backup_to_drive", previous.get("backup_to_drive", False)))
                interval_sec = max(30, min(int(data.get("interval_sec", previous.get("interval_sec", 60))), 3600))

                def validate():
                    with httpx.Client(timeout=20) as client:
                        drive = Drive(config, client, sync.tokens)
                        for folder in filter(None, (source, archive)):
                            meta = drive.metadata(identifier(folder))
                            if meta.get("trashed") or meta["mimeType"] != "application/vnd.google-apps.folder":
                                raise SynError("Ordner erwartet")
                        return archive or drive.create_archive()

                archive = await asyncio.to_thread(validate)
                if source and source == archive:
                    return fail("Quell- und Archivordner müssen verschieden sein")
                if previous.get("archive") and previous.get("archive") != archive:
                    await backup(True)
                with store.connection(True) as db:
                    if not db.execute("SELECT 1 FROM spaces WHERE id=? AND enabled=1", (space,)).fetchone():
                        return fail()
                    if not data.get("keep_other_folders"):
                        db.execute("UPDATE spaces SET drive_folder=NULL WHERE drive_folder IS NOT NULL")
                    db.execute("UPDATE spaces SET drive_folder=? WHERE id=?", (source or None, space))
                setting(
                    "drive_sync",
                    dict(
                        source=source,
                        archive=archive,
                        space=space,
                        backup_to_drive=backup_to_drive,
                        interval_sec=interval_sec,
                    ),
                )
                return JSONResponse({"archive": archive})
            finally:
                sync.lock.release()
        if path == "/api/disconnect":
            if sync.lock.locked():
                return fail("Laufende Synchronisation abwarten")
            await backup(True)
            config = setting("google")
            if config:
                async with httpx.AsyncClient(timeout=15) as client:
                    result = await client.post(
                        "https://oauth2.googleapis.com/revoke",
                        data={"token": config["refresh_token"]},
                    )
                    if result.status_code not in (200, 400):
                        result.raise_for_status()
            sync.invalidate_tokens()
            setting("google", clear=True)
            setting("drive_cursor", clear=True)
            setting("drive_sync", clear=True)
            with store.connection(True) as db:
                db.execute("UPDATE spaces SET drive_folder=NULL WHERE drive_folder IS NOT NULL")
            await asyncio.to_thread(sync.cache.trim, 0, True)
            setting("inventory", clear=True)
            pending.clear()
            return JSONResponse({})
        if path == "/api/costs":
            return JSONResponse(update_costs(store, data))
        if path == "/api/update-config":
            return JSONResponse(configure_update(store, data))
        if path == "/api/update-check":
            return JSONResponse(await asyncio.to_thread(check_for_updates, store))
        if path == "/api/update-prepare":
            return JSONResponse(await asyncio.to_thread(prepare_update_backup, store))
        if path == "/api/activity-prune":
            max_rows = max(200, min(int(data.get("max_rows", 5000)), 100000))
            max_age_days = max(1, min(int(data.get("max_age_days", 90)), 3650))
            setting("activity_retention", {"max_rows": max_rows, "max_age_days": max_age_days})
            await asyncio.to_thread(store.prune_activity, max_rows, max_age_days)
            return JSONResponse({"max_rows": max_rows, "max_age_days": max_age_days})
        return fail("Unbekannte Aktion", 404)

    async def safe(request: Request):
        try:
            return await endpoint(request)
        except SynError as exc:
            if request.url.path == "/google/callback":
                return RedirectResponse("/#google-error")
            return JSONResponse({"error": str(exc)}, status_code=400)
        except (ValueError, TypeError, KeyError, sqlite3.IntegrityError, httpx.HTTPError, InvalidToken):
            if request.url.path == "/google/callback":
                return RedirectResponse("/#google-error")
            return JSONResponse({"error": "Eingaben, Verbindung und eindeutige Namen prüfen"}, status_code=400)

    for path in [
        "/",
        "/app.js",
        "/graph.js",
        "/style.css",
        "/favicon.svg",
        "/healthz",
        "/api/state",
        "/api/items",
        "/api/graph",
        "/api/snippets",
        "/api/drive-folders",
        "/api/backup-file",
        "/google/callback",
    ]:
        app.routes.append(Route(path, safe))
    app.routes.append(Route("/api/{action}", safe, methods=["POST"]))

    for opath, methods in [
        ("/.well-known/oauth-protected-resource", ["GET"]),
        ("/.well-known/oauth-protected-resource/mcp", ["GET"]),
        ("/.well-known/oauth-authorization-server", ["GET"]),
        ("/oauth/register", ["POST"]),
        ("/oauth/authorize", ["GET", "POST"]),
        ("/oauth/token", ["POST"]),
        ("/oauth/revoke", ["POST"]),
    ]:
        app.routes.append(Route(opath, oauth_endpoint, methods=methods))

    async def gateway(scope, receive, send):
        if scope["type"] != "http":
            return await app(scope, receive, send)
        request = Request(scope, receive)
        req_host = request.headers.get("host", "")
        if scope["path"] == "/healthz":
            if req_host != host and not req_host.startswith(("127.0.0.1:", "localhost:")):
                return await JSONResponse({}, 403)(scope, receive, send)
        elif req_host != host:
            return await JSONResponse({}, 403)(scope, receive, send)
        if scope["path"].startswith("/mcp"):
            auth = request.headers.get("authorization", "")
            raw_token = auth[7:].strip() if auth.startswith("Bearer ") else ""
            principal = authenticate_bearer(store, raw_token)
            if not principal:
                return await JSONResponse(
                    {},
                    401,
                    headers={"WWW-Authenticate": f'Bearer resource_metadata="{origin}/.well-known/oauth-protected-resource"'},
                )(scope, receive, send)
            token_ctx = current.set(principal)
            try:
                return await app(scope, receive, send)
            finally:
                current.reset(token_ctx)

        async def headers(message):
            if message["type"] == "http.response.start":
                extra = [
                    (b"cache-control", b"no-store"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
                    (b"content-security-policy", b"default-src 'self'; frame-ancestors 'none'; base-uri 'none'"),
                ]
                if secure:
                    extra.append((b"strict-transport-security", b"max-age=31536000; includeSubDomains"))
                message["headers"].extend(extra)
            await send(message)

        await app(scope, receive, headers)

    return gateway


def main():
    os.umask(0o077)
    directory = Path(os.environ.get("SYN_HOME", "data"))
    if sys.argv[1:2] == ["setup"]:
        secret = setup(directory, sys.argv[2], sys.argv[3])
        print("Dashboard:", sys.argv[3], "\nBenutzername:", sys.argv[2].strip(), "\nPasswort:", secret, flush=True)
    elif sys.argv[1:] == ["serve"]:
        logging.getLogger("httpx").setLevel(logging.WARNING)
        bind_host = os.environ.get("SYN_HOST", "127.0.0.1")
        bind_port = int(os.environ.get("SYN_PORT", "8765"))
        uvicorn.run(application(open_store(directory)), host=bind_host, port=bind_port, access_log=False)
    else:
        sys.exit("setup NAME URL | serve")


if __name__ == "__main__":
    main()
