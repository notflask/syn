"""MCP OAuth 2.1 Authorization Server (RFC 9728, 8414, 7591, PKCE S256)."""
import base64
import hashlib
import hmac
import html
import json
import secrets
import time
from urllib.parse import urlencode, urlsplit

from .core import ROLES, SynError, bounded

ACCESS_TTL = 3600
REFRESH_TTL = 30 * 86400
CODE_TTL = 300
SCOPES = ["syn:read", "syn:write", "syn:owner"]


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def pkce_s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def valid_redirect_uri(uri: str) -> bool:
    if not isinstance(uri, str) or len(uri) > 1000 or "\x00" in uri:
        return False
    parsed = urlsplit(uri)
    if parsed.fragment or not parsed.hostname:
        return False
    if parsed.scheme == "https":
        return True
    if parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost", "::1"):
        return True
    return False


def protected_resource_metadata(origin: str) -> dict:
    return {
        "resource": f"{origin}/mcp",
        "authorization_servers": [origin],
        "bearer_methods_supported": ["header"],
        "scopes_supported": SCOPES,
    }


def authorization_server_metadata(origin: str) -> dict:
    return {
        "issuer": origin,
        "authorization_endpoint": f"{origin}/oauth/authorize",
        "token_endpoint": f"{origin}/oauth/token",
        "registration_endpoint": f"{origin}/oauth/register",
        "revocation_endpoint": f"{origin}/oauth/revoke",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "token_endpoint_auth_methods_supported": ["none", "client_secret_post", "client_secret_basic"],
        "code_challenge_methods_supported": ["S256"],
        "scopes_supported": SCOPES,
    }


def register_client(store, payload: dict) -> dict:
    name = bounded(str(payload.get("client_name") or "MCP-Client").strip(), 80)
    uris = payload.get("redirect_uris")
    if not isinstance(uris, list) or not uris or len(uris) > 10:
        raise SynError("redirect_uris ungültig")
    if not all(valid_redirect_uri(u) for u in uris):
        raise SynError("Nur HTTPS oder localhost als redirect_uri erlaubt")
    auth_method = str(payload.get("token_endpoint_auth_method") or "none")
    if auth_method not in ("none", "client_secret_post", "client_secret_basic"):
        auth_method = "none"
    client_id = "syn-client-" + secrets.token_urlsafe(18)
    client_secret = None
    secret_hash = None
    if auth_method != "none":
        client_secret = secrets.token_urlsafe(32)
        secret_hash = sha256_hex(client_secret)
    now = int(time.time())
    with store.connection(True) as db:
        db.execute(
            "INSERT INTO oauth_clients(client_id,client_secret_hash,client_name,redirect_uris,created_at) VALUES(?,?,?,?,?)",
            (client_id, secret_hash, name, json.dumps(uris), now),
        )
    result = {
        "client_id": client_id,
        "client_name": name,
        "redirect_uris": uris,
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": auth_method,
        "client_id_issued_at": now,
    }
    if client_secret:
        result["client_secret"] = client_secret
        result["client_secret_expires_at"] = 0
    return result


def get_client(store, client_id: str):
    if not client_id:
        return None
    with store.connection() as db:
        row = db.execute("SELECT * FROM oauth_clients WHERE client_id=?", (client_id,)).fetchone()
        if not row:
            return None
        data = dict(row)
        data["redirect_uris"] = json.loads(data["redirect_uris"])
        return data


def create_authorization_code(store, client_id: str, redirect_uri: str, code_challenge: str, scope: str, space: str, role: str) -> str:
    if role not in ROLES:
        raise SynError("Ungültige Rolle")
    if not code_challenge or len(code_challenge) < 43 or len(code_challenge) > 128:
        raise SynError("PKCE code_challenge erforderlich")
    code = secrets.token_urlsafe(32)
    now = int(time.time())
    with store.connection(True) as db:
        db.execute("DELETE FROM oauth_codes WHERE expires_at<=?", (now,))
        if not db.execute("SELECT 1 FROM spaces WHERE id=? AND enabled=1", (space,)).fetchone():
            raise SynError("Bereich ungültig")
        db.execute(
            """INSERT INTO oauth_codes(code_hash,client_id,redirect_uri,code_challenge,code_challenge_method,scope,space,role,expires_at)
               VALUES(?,?,?,?,'S256',?,?,?,?)""",
            (sha256_hex(code), client_id, redirect_uri, code_challenge, scope[:200], space, role, now + CODE_TTL),
        )
    return code


def _verify_client_secret(client: dict, provided_secret: str | None) -> bool:
    expected_hash = client.get("client_secret_hash")
    if not expected_hash:
        return True
    if not provided_secret:
        return False
    return hmac.compare_digest(expected_hash, sha256_hex(provided_secret))


def exchange_code(store, client_id: str, client_secret: str | None, code: str, redirect_uri: str, code_verifier: str) -> dict:
    client = get_client(store, client_id)
    if not client or not _verify_client_secret(client, client_secret):
        raise SynError("Ungültiger OAuth-Client")
    if not code or not code_verifier or len(code_verifier) < 43 or len(code_verifier) > 128:
        raise SynError("Code oder PKCE-Verifier ungültig")
    now = int(time.time())
    code_hash = sha256_hex(code)
    access_token = "syn_oa_" + secrets.token_urlsafe(32)
    refresh_token = "syn_or_" + secrets.token_urlsafe(32)
    principal = "oauth-" + secrets.token_hex(12)
    short = principal[-6:]
    label = f"{client['client_name']} (OAuth {short})"[:80]
    with store.connection(True) as db:
        db.execute("DELETE FROM oauth_codes WHERE expires_at<=?", (now,))
        row = db.execute("SELECT * FROM oauth_codes WHERE code_hash=?", (code_hash,)).fetchone()
        if not row:
            raise SynError("Autorisierungscode ungültig oder abgelaufen")
        db.execute("DELETE FROM oauth_codes WHERE code_hash=?", (code_hash,))
        if row["client_id"] != client_id or row["redirect_uri"] != redirect_uri:
            raise SynError("Client oder redirect_uri stimmt nicht überein")
        if row["code_challenge_method"] != "S256" or not hmac.compare_digest(row["code_challenge"], pkce_s256(code_verifier)):
            raise SynError("PKCE-Prüfung fehlgeschlagen")
        db.execute("INSERT INTO clients(principal,label,digest,last_used) VALUES(?,?,NULL,?)", (principal, label, now))
        db.execute("INSERT INTO grants(principal,space,role) VALUES(?,?,?)", (principal, row["space"], row["role"]))
        db.execute(
            """INSERT INTO oauth_tokens(token_hash,refresh_hash,client_id,principal,scope,expires_at,refresh_expires_at,created_at)
               VALUES(?,?,?,?,?,?,?,?)""",
            (sha256_hex(access_token), sha256_hex(refresh_token), client_id, principal, row["scope"],
             now + ACCESS_TTL, now + REFRESH_TTL, now),
        )
        db.execute("INSERT INTO activity(at,principal,action,item,rev) VALUES(?,?,'oauth_grant',?,1)", (now, principal, row["space"]))
    return {
        "access_token": access_token,
        "token_type": "Bearer",
        "expires_in": ACCESS_TTL,
        "refresh_token": refresh_token,
        "scope": row["scope"] or f"syn:{row['role']}",
    }


def refresh_access_token(store, client_id: str, client_secret: str | None, refresh_token: str) -> dict:
    client = get_client(store, client_id)
    if not client or not _verify_client_secret(client, client_secret):
        raise SynError("Ungültiger OAuth-Client")
    if not refresh_token:
        raise SynError("Refresh-Token fehlt")
    now = int(time.time())
    r_hash = sha256_hex(refresh_token)
    new_access = "syn_oa_" + secrets.token_urlsafe(32)
    new_refresh = "syn_or_" + secrets.token_urlsafe(32)
    with store.connection(True) as db:
        row = db.execute(
            "SELECT * FROM oauth_tokens WHERE refresh_hash=? AND client_id=? AND refresh_expires_at>?",
            (r_hash, client_id, now),
        ).fetchone()
        if not row:
            raise SynError("Refresh-Token ungültig oder abgelaufen")
        if not db.execute("SELECT 1 FROM grants WHERE principal=?", (row["principal"],)).fetchone():
            db.execute("DELETE FROM oauth_tokens WHERE token_hash=?", (row["token_hash"],))
            raise SynError("Zugang wurde gesperrt")
        db.execute("DELETE FROM oauth_tokens WHERE token_hash=?", (row["token_hash"],))
        db.execute(
            """INSERT INTO oauth_tokens(token_hash,refresh_hash,client_id,principal,scope,expires_at,refresh_expires_at,created_at)
               VALUES(?,?,?,?,?,?,?,?)""",
            (sha256_hex(new_access), sha256_hex(new_refresh), client_id, row["principal"], row["scope"],
             now + ACCESS_TTL, now + REFRESH_TTL, now),
        )
    return {
        "access_token": new_access,
        "token_type": "Bearer",
        "expires_in": ACCESS_TTL,
        "refresh_token": new_refresh,
        "scope": row["scope"],
    }


def authenticate_bearer(store, token: str):
    """Return principal for a valid static API key or active OAuth access token."""
    if not token:
        return None
    token_hash = sha256_hex(token)
    now = int(time.time())
    with store.connection(True) as db:
        row = db.execute(
            "UPDATE clients SET last_used=? WHERE digest=? RETURNING principal",
            (now, token_hash),
        ).fetchone()
        if row:
            return row[0]
        oauth = db.execute(
            "SELECT principal FROM oauth_tokens WHERE token_hash=? AND expires_at>?",
            (token_hash, now),
        ).fetchone()
        if oauth:
            db.execute("UPDATE clients SET last_used=? WHERE principal=?", (now, oauth[0]))
            return oauth[0]
    return None


def revoke_token(store, token: str):
    if not token:
        return
    h = sha256_hex(token)
    with store.connection(True) as db:
        row = db.execute(
            "SELECT principal FROM oauth_tokens WHERE token_hash=? OR refresh_hash=?",
            (h, h),
        ).fetchone()
        if row:
            db.execute("DELETE FROM oauth_tokens WHERE token_hash=? OR refresh_hash=?", (h, h))
            if not db.execute("SELECT 1 FROM oauth_tokens WHERE principal=?", (row[0],)).fetchone():
                db.execute("DELETE FROM grants WHERE principal=?", (row[0],))


def render_consent_page(*, client_name: str, redirect_uri: str, spaces: list[dict], csrf: str, params: dict, logged_in: bool, error: str = "") -> str:
    esc = html.escape
    hidden = "".join(
        f'<input type="hidden" name="{esc(k)}" value="{esc(str(v))}">'
        for k, v in params.items()
    )
    space_opts = "".join(
        f'<option value="{esc(s["id"])}">{esc(s["name"])} ({esc(s["id"])})</option>'
        for s in spaces
    )
    err_html = f'<p class="err">{esc(error)}</p>' if error else ""
    auth_fields = "" if logged_in else (
        '<label>Admin-Benutzername<input name="login" required autocomplete="username"></label>'
        '<label>Admin-Passwort<input name="password" type="password" required autocomplete="current-password"></label>'
    )
    return f"""<!doctype html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>SYN · OAuth-Freigabe</title>
<link rel="stylesheet" href="/style.css">
</head><body><main class="oauth-shell"><article class="login">
<strong>SYN</strong>
<h1>MCP-Zugriff freigeben</h1>
<p>Die Anwendung <b>{esc(client_name)}</b> möchte auf dein SYN-Gedächtnis zugreifen.</p>
<code>{esc(redirect_uri)}</code>
{err_html}
<form method="post" action="/oauth/authorize">
<input type="hidden" name="csrf" value="{esc(csrf)}">
{hidden}
{auth_fields}
<label>Wissensbereich<select name="space">{space_opts}</select></label>
<label>Berechtigung<select name="role">
<option value="reader">Lesen (reader)</option>
<option value="writer" selected>Lesen und schreiben (writer)</option>
<option value="owner">Eigentümer mit Löschanfragen (owner)</option>
</select></label>
<div class="btn-row">
<button type="submit" name="decision" value="allow">Zugriff erlauben</button>
<button type="submit" name="decision" value="deny" class="light">Ablehnen</button>
</div></form></article></main></body></html>"""


def redirect_with_params(redirect_uri: str, params: dict) -> str:
    sep = "&" if "?" in redirect_uri else "?"
    return redirect_uri + sep + urlencode(params)
