"""Drive archive, multi-space folder indexing, folder browser, backup export and bounded cache."""
import hashlib
import json
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

import httpx

from .core import SynError
from .documents import EXPORT, FOLDER, descendants, extract_isolated, inside
from .revisions import apply_record

DRIVE = "https://www.googleapis.com/drive/v3/"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
TOKEN = "https://oauth2.googleapis.com/token"
SCOPES = "https://www.googleapis.com/auth/drive.readonly https://www.googleapis.com/auth/drive.file"
MAX_FILE = 12 * 1024 * 1024
MAX_BACKUP_UPLOAD = 256 * 1024 * 1024
MIB = 1024 * 1024
FIELDS = "id,name,version,mimeType,parents,trashed,size"


def setting(store, name, value=None, clear=False):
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


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,200}", value):
        raise SynError("Ungültige Drive-ID")
    return value


class TokenCache:
    """Thread-safe in-memory OAuth access token cache."""

    def __init__(self):
        self._lock = threading.Lock()
        self._sig = ""
        self._token = ""
        self._expires_at = 0.0

    def invalidate(self):
        with self._lock:
            self._sig = ""
            self._token = ""
            self._expires_at = 0.0

    def get(self, config, client):
        sig = hashlib.sha256(
            f"{config.get('client_id','')}:{config.get('refresh_token','')}".encode()
        ).hexdigest()
        now = time.monotonic()
        with self._lock:
            if self._sig == sig and self._token and now < self._expires_at:
                return self._token
        response = client.post(
            TOKEN,
            data={k: config[k] for k in ("client_id", "client_secret", "refresh_token")}
            | {"grant_type": "refresh_token"},
        )
        response.raise_for_status()
        body = response.json()
        token = body["access_token"]
        ttl = max(60, min(int(body.get("expires_in", 3600)) - 60, 3500))
        with self._lock:
            self._sig = sig
            self._token = token
            self._expires_at = time.monotonic() + ttl
        return token


class Drive:
    def __init__(self, config, client, token_cache=None):
        self.config = config
        self.client = client
        self._token_cache = token_cache
        if token_cache is not None:
            token = token_cache.get(config, client)
        else:
            response = client.post(
                TOKEN,
                data={k: config[k] for k in ("client_id", "client_secret", "refresh_token")}
                | {"grant_type": "refresh_token"},
            )
            response.raise_for_status()
            token = response.json()["access_token"]
        self.headers = {"Authorization": "Bearer " + token}

    def _request(self, method, url, **kwargs):
        headers = dict(self.headers)
        if "headers" in kwargs:
            headers.update(kwargs.pop("headers"))
        last_exc = None
        for attempt in range(3):
            try:
                response = self.client.request(method, url, headers=headers, **kwargs)
                if response.status_code == 401 and self._token_cache is not None and attempt == 0:
                    self._token_cache.invalidate()
                    token = self._token_cache.get(self.config, self.client)
                    self.headers = {"Authorization": "Bearer " + token}
                    headers["Authorization"] = self.headers["Authorization"]
                    continue
                if response.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                    time.sleep(0.5 * (2**attempt))
                    continue
                response.raise_for_status()
                return response
            except httpx.TransportError as exc:
                last_exc = exc
                if attempt < 2:
                    time.sleep(0.5 * (2**attempt))
                    continue
                raise
        if last_exc:
            raise last_exc
        raise SynError("Drive-Anfrage fehlgeschlagen")

    def metadata(self, file_id):
        response = self._request("GET", DRIVE + "files/" + identifier(file_id), params={"fields": FIELDS})
        return response.json()

    def files(self, query):
        params = {"q": query, "fields": "nextPageToken,incompleteSearch,files(" + FIELDS + ")", "pageSize": 1000}
        while True:
            response = self._request("GET", DRIVE + "files", params=params)
            page = response.json()
            if page.get("incompleteSearch"):
                raise SynError("Unvollständige Drive-Liste")
            yield from page.get("files", [])
            if not page.get("nextPageToken"):
                break
            params["pageToken"] = page["nextPageToken"]

    def list_folders(self, parent_id="root"):
        pid = "root" if parent_id in ("", "root", None) else identifier(parent_id)
        query = f"trashed=false and mimeType='{FOLDER}' and '{pid}' in parents"
        params = {
            "q": query,
            "fields": "files(id,name,parents,modifiedTime)",
            "pageSize": 200,
            "orderBy": "name",
            "spaces": "drive",
        }
        response = self._request("GET", DRIVE + "files", params=params)
        folders = response.json().get("files", [])
        current = {"id": "root", "name": "Meine Ablage", "parents": []}
        if pid != "root":
            meta = self.metadata(pid)
            current = {"id": meta["id"], "name": meta.get("name", pid), "parents": meta.get("parents", [])}
        return {"current": current, "folders": folders}

    def content(self, meta):
        file_id = identifier(meta["id"])
        if meta.get("mimeType") in EXPORT:
            url, params = DRIVE + "files/" + file_id + "/export", {"mimeType": EXPORT[meta["mimeType"]][0]}
        else:
            url, params = DRIVE + "files/" + file_id, {"alt": "media"}
        content = bytearray()
        with self.client.stream("GET", url, params=params, headers=self.headers) as response:
            response.raise_for_status()
            for chunk in response.iter_bytes():
                content.extend(chunk)
                if len(content) > MAX_FILE:
                    raise SynError("Datei zu groß")
        return bytes(content)

    def publish(self, name, payload, folder):
        matches = list(self.files(f"trashed=false and '{identifier(folder)}' in parents and name='{name}'"))
        if matches:
            if len(matches) != 1 or self.content(matches[0]) != payload:
                raise SynError("Archivkonflikt")
            return
        boundary = uuid.uuid4().hex
        meta = json.dumps({"name": name, "parents": [folder], "mimeType": "application/octet-stream"}).encode()
        body = (
            f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode()
            + meta
            + f"\r\n--{boundary}\r\nContent-Type: application/octet-stream\r\n\r\n".encode()
            + payload
            + f"\r\n--{boundary}--\r\n".encode()
        )
        self._request(
            "POST",
            UPLOAD,
            params={"uploadType": "multipart", "fields": "id"},
            content=body,
            headers={"Content-Type": f"multipart/related; boundary={boundary}"},
        )

    def upload_backup(self, name, data, folder):
        if len(data) > MAX_BACKUP_UPLOAD:
            raise SynError("Backup überschreitet Upload-Limit")
        if not re.fullmatch(r"syn-[0-9]+\.bak", name):
            raise SynError("Ungültiger Backup-Dateiname")
        matches = list(self.files(f"trashed=false and '{identifier(folder)}' in parents and name='{name}'"))
        if matches:
            return matches[0]["id"]
        boundary = uuid.uuid4().hex
        meta = json.dumps({"name": name, "parents": [folder], "mimeType": "application/octet-stream"}).encode()
        body = (
            f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode()
            + meta
            + f"\r\n--{boundary}\r\nContent-Type: application/octet-stream\r\n\r\n".encode()
            + data
            + f"\r\n--{boundary}--\r\n".encode()
        )
        res = self._request(
            "POST",
            UPLOAD,
            params={"uploadType": "multipart", "fields": "id"},
            content=body,
            headers={"Content-Type": f"multipart/related; boundary={boundary}"},
        )
        return res.json()["id"]

    def prune_remote_backups(self, folder, keep=7):
        keep = max(1, min(int(keep), 30))
        files = [
            f
            for f in self.files(f"trashed=false and '{identifier(folder)}' in parents")
            if re.fullmatch(r"syn-[0-9]+\.bak", f.get("name", ""))
        ]
        files.sort(key=lambda f: f["name"])
        for old in files[: max(0, len(files) - keep)]:
            self._request("PATCH", DRIVE + "files/" + identifier(old["id"]), json={"trashed": True})

    def create_archive(self):
        response = self._request(
            "POST",
            DRIVE + "files",
            json={"name": "SYN Archive", "mimeType": FOLDER},
            params={"fields": "id"},
        )
        return response.json()["id"]


class FileCache:
    def __init__(self, store):
        self.store = store
        self.root = store.path.parent / "drive-cache"
        self.root.mkdir(exist_ok=True)
        self.lock = threading.RLock()
        for path in self.root.glob("*.tmp"):
            path.unlink(missing_ok=True)

    def path_for(self, file_id, version):
        key = hashlib.sha256((file_id + ":" + str(version)).encode()).hexdigest()
        return self.root / (key + ".cache")

    def touch(self, file_id, version):
        with self.lock:
            path = self.path_for(file_id, version)
            if path.exists():
                path.touch()

    def stats(self):
        with self.lock:
            files = list(self.root.glob("*.cache"))
            return {
                "bytes": sum(f.stat().st_size for f in files),
                "files": len(files),
                "limit": setting(self.store, "cache_limit").get("mib", 1024),
                "free": shutil.disk_usage(self.root).free,
            }

    def trim(self, incoming=0, clear=False):
        with self.lock:
            cap = 0 if clear else self.stats()["limit"] * MIB
            files = sorted(self.root.glob("*.cache"), key=lambda f: f.stat().st_mtime)
            total = sum(f.stat().st_size for f in files)
            for path in files:
                if total + incoming <= cap and shutil.disk_usage(self.root).free >= 4 * 1024 * MIB + incoming:
                    break
                total -= path.stat().st_size
                path.unlink()
            return total + incoming <= cap and shutil.disk_usage(self.root).free >= 4 * 1024 * MIB + incoming

    def get(self, drive, meta):
        path = self.path_for(meta["id"], meta["version"])
        with self.lock:
            if path.exists():
                try:
                    data = self.store.archive.cipher.decrypt(path.read_bytes())
                    path.touch()
                    return data
                except Exception:
                    path.unlink()
            data = drive.content(meta)
            encrypted = self.store.archive.seal(data)
            if self.trim(len(encrypted)):
                tmp = path.with_suffix(".tmp")
                try:
                    tmp.write_bytes(encrypted)
                    tmp.replace(path)
                finally:
                    tmp.unlink(missing_ok=True)
            return data


class _CachedParentsDrive:
    """Thin wrapper caching parent folder metadata within one verification batch."""

    def __init__(self, drive):
        self._drive = drive
        self._meta_cache = {}

    def metadata(self, file_id):
        if file_id not in self._meta_cache:
            self._meta_cache[file_id] = self._drive.metadata(file_id)
        return self._meta_cache[file_id]


class Sync:
    def __init__(self, store):
        self.store = store
        self.cache = FileCache(store)
        self.lock = threading.Lock()
        self.tokens = TokenCache()

    def config(self):
        return setting(self.store, "google")

    def invalidate_tokens(self):
        self.tokens.invalidate()

    def list_folders(self, parent_id="root"):
        config = self.config()
        if not config:
            raise SynError("Google nicht verbunden")
        with httpx.Client(timeout=15) as client:
            drive = Drive(config, client, self.tokens)
            return drive.list_folders(parent_id)

    def verify(self, row, folder):
        return row["drive_id"] in self.verify_many([row], folder)

    def verify_many(self, rows, folder):
        config = self.config()
        if not config or not folder or not rows:
            return set()
        archive = setting(self.store, "drive_sync").get("archive")
        valid_ids = set()
        try:
            with httpx.Client(timeout=10) as client:
                drive = Drive(config, client, self.tokens)
                cached = _CachedParentsDrive(drive)
                for row in rows:
                    try:
                        meta = drive.metadata(row["drive_id"])
                        if meta.get("version") == row["drive_version"] and inside(cached, meta, folder, archive):
                            valid_ids.add(row["drive_id"])
                            self.cache.touch(row["drive_id"], row["drive_version"])
                    except (httpx.HTTPError, KeyError, SynError):
                        continue
        except (httpx.HTTPError, KeyError, SynError):
            return set()
        return valid_ids

    def _configured_space_folders(self, options):
        with self.store.connection() as db:
            rows = db.execute(
                "SELECT id,drive_folder FROM spaces WHERE enabled=1 AND drive_folder IS NOT NULL AND drive_folder!=''"
            ).fetchall()
        mapping = {r["id"]: r["drive_folder"] for r in rows}
        if not mapping and options.get("source") and options.get("space"):
            mapping[options["space"]] = options["source"]
        return mapping

    def cycle(self):
        if not self.lock.acquire(False):
            return
        try:
            config = self.config()
            options = setting(self.store, "drive_sync")
            if not config or not options:
                return
            with httpx.Client(timeout=20) as client:
                drive = Drive(config, client, self.tokens)
                failed = self.publish(drive, options["archive"])
                skipped = self.sync_sources(drive, options)
                if options.get("backup_to_drive"):
                    self._export_latest_backup(drive, options["archive"])
                if failed:
                    raise SynError("Archivauftrag fehlgeschlagen")
            setting(self.store, "sync_status", {"at": int(time.time()), "status": "ok", "skipped": skipped or 0})
        except Exception as exc:
            setting(
                self.store,
                "sync_status",
                {"at": int(time.time()), "status": "error", "error": type(exc).__name__},
            )
        finally:
            self.lock.release()

    def _export_latest_backup(self, drive, archive_folder):
        backups = sorted((self.store.path.parent / "backups").glob("syn-*.bak"))
        if not backups:
            return None
        latest = backups[-1]
        marker = setting(self.store, "drive_backup_export")
        if marker.get("last_uploaded") == latest.name:
            return latest.name
        drive.upload_backup(latest.name, latest.read_bytes(), archive_folder)
        drive.prune_remote_backups(archive_folder, keep=7)
        setting(self.store, "drive_backup_export", {"last_uploaded": latest.name, "at": int(time.time())})
        return latest.name

    def export_backup_now(self):
        if not self.lock.acquire(False):
            raise SynError("Synchronisation läuft")
        try:
            config = self.config()
            options = setting(self.store, "drive_sync")
            if not config or not options.get("archive"):
                raise SynError("Google-Archiv zuerst konfigurieren")
            with httpx.Client(timeout=60) as client:
                drive = Drive(config, client, self.tokens)
                return self._export_latest_backup(drive, options["archive"])
        finally:
            self.lock.release()

    def sync_sources(self, drive, options):
        mapping = self._configured_space_folders(options)
        if not mapping:
            return 0
        marker = setting(self.store, "drive_cursor")
        token = marker.get("token")
        cursor_key = {"archive": options.get("archive"), "mapping": mapping}
        if token and marker.get("key") == cursor_key and time.time() - marker.get("full", 0) < 86400:
            result = drive.client.get(
                DRIVE + "changes",
                headers=drive.headers,
                params={"pageToken": token, "spaces": "drive", "fields": "changes(fileId),nextPageToken,newStartPageToken"},
            )
            if result.status_code not in (400, 410):
                result.raise_for_status()
                page = result.json()
                if not page.get("changes") and not page.get("nextPageToken") and page.get("newStartPageToken"):
                    marker["token"] = page["newStartPageToken"]
                    setting(self.store, "drive_cursor", marker)
                    return marker.get("skipped", 0)
        response = drive.client.get(DRIVE + "changes/startPageToken", headers=drive.headers)
        response.raise_for_status()
        token = response.json()["startPageToken"]
        skipped = 0
        for space, folder in mapping.items():
            skipped += self.index(drive, {"source": folder, "archive": options["archive"], "space": space}) or 0
        setting(self.store, "drive_cursor", dict(key=cursor_key, token=token, full=int(time.time()), skipped=skipped))
        return skipped

    def publish(self, drive, folder):
        failed = False
        for _ in range(25):
            lease = str(uuid.uuid4())
            with self.store.connection(True) as db:
                job = db.execute(
                    """UPDATE jobs SET status='leased',lease_id=?,lease_until=unixepoch()+600,
                    attempts=attempts+1 WHERE id=(SELECT id FROM jobs WHERE op IN ('publish','forget')
                    AND ((status='ready' AND due<=unixepoch()) OR (status='leased' AND lease_until<=unixepoch()))
                    ORDER BY due LIMIT 1) RETURNING *""",
                    (lease,),
                ).fetchone()
            if job is None:
                break
            name = f"syn-{identifier(job['item'])}-{job['rev']}.bin"
            try:
                drive.publish(name, job["payload"], folder)
                if job["op"] == "forget":
                    self.purge(drive, folder, job)
            except Exception as exc:
                failed = True
                with self.store.connection(True) as db:
                    db.execute(
                        """UPDATE jobs SET status=CASE WHEN attempts>=8 THEN 'failed' ELSE 'ready' END,
                        lease_until=NULL,lease_id=NULL,due=unixepoch()+?,error_code=? WHERE lease_id=?""",
                        (min(3600, 30 * 2 ** min(job["attempts"], 7)), type(exc).__name__, lease),
                    )
                continue
            with self.store.connection(True) as db:
                db.execute(
                    """UPDATE jobs SET status='done',payload=NULL,error_code=NULL,
                    lease_until=NULL,lease_id=NULL WHERE lease_id=? AND lease_until>unixepoch()""",
                    (lease,),
                )
        return failed

    def purge(self, drive, folder, job):
        # Only remove authenticated older SYN revisions. User source files stay intact.
        for meta in drive.files(f"trashed=false and '{identifier(folder)}' in parents"):
            match = re.fullmatch(r"syn-([a-zA-Z0-9_-]+)-(\d+)\.bin", meta["name"])
            if not match or match[1] != job["item"] or int(match[2]) >= job["rev"]:
                continue
            data = json.loads(self.store.archive.cipher.decrypt(drive.content(meta)))
            if data["id"] == job["item"] and data["rev"] == int(match[2]):
                result = drive.client.patch(
                    DRIVE + "files/" + identifier(meta["id"]),
                    headers=drive.headers,
                    json={"trashed": True},
                )
                result.raise_for_status()

    def restore(self):
        if not self.lock.acquire(False):
            raise SynError("Synchronisation läuft")
        try:
            options = setting(self.store, "drive_sync")
            with httpx.Client(timeout=20) as client:
                drive = Drive(self.config(), client, self.tokens)
                return self.import_records(drive, options["archive"])
        finally:
            self.lock.release()

    def import_records(self, drive, folder):
        latest = {}
        for meta in drive.files(f"trashed=false and '{identifier(folder)}' in parents"):
            match = re.fullmatch(r"syn-([a-zA-Z0-9_-]+)-(\d+)\.bin", meta["name"])
            if not match:
                continue
            item, rev = match[1], int(match[2])
            if item not in latest or rev > latest[item][0]:
                latest[item] = (rev, [meta])
            elif rev == latest[item][0]:
                latest[item][1].append(meta)
        count = 0
        for item, (rev, files) in latest.items():
            payload = drive.content(files[0])
            if any(drive.content(other) != payload for other in files[1:]):
                raise SynError("Archivkonflikt")
            record = json.loads(self.store.archive.cipher.decrypt(payload))
            if record["schema"] != 1 or record["op"] not in ("put", "forget") or record["id"] != item or record["rev"] != rev:
                raise SynError("Ungültiges Archivobjekt")
            with self.store.connection(True) as db:
                row = db.execute("SELECT * FROM items WHERE id=?", (item,)).fetchone()
                if row and row["rev"] < rev and db.execute(
                    "SELECT 1 FROM jobs WHERE item=? AND status IN ('ready','leased','failed')", (item,)
                ).fetchone():
                    raise SynError("Lokale Änderung ausstehend")
                if not apply_record(db, record, row):
                    continue
                op = "forget" if record["op"] == "forget" else "publish"
                db.execute(
                    "INSERT INTO jobs(id,item,rev,op,status,due) VALUES (?,?,?,?,'done',unixepoch())",
                    (str(uuid.uuid4()), item, rev, op),
                )
                count += 1
        return count

    def index(self, drive, options):
        folder = options.get("source")
        if not folder:
            return 0
        space = options["space"]
        seen = set()
        skipped = 0
        for meta in descendants(drive, identifier(folder), options["archive"]):
            if int(meta.get("size") or 0) > MAX_FILE:
                skipped += 1
                continue
            if not meta.get("version"):
                skipped += 1
                continue
            file_id = meta["id"]
            seen.add(file_id)
            with self.store.connection() as db:
                row = db.execute("SELECT * FROM items WHERE drive_id=?", (file_id,)).fetchone()
            if row and (
                row["space"] != space
                or row["state"] == "deleted"
                or (row["state"] == "live" and row["drive_version"] == meta["version"])
            ):
                continue
            if self.store.path.stat().st_size >= 2 * 1024 * MIB or shutil.disk_usage(self.store.path.parent).free < 4 * 1024 * MIB:
                raise SynError("Index-Speichergrenze")
            try:
                raw = self.cache.get(drive, meta)
                text = extract_isolated(meta, raw)
                if not text:
                    raise ValueError("Keine Textschicht")
            except httpx.HTTPError:
                raise
            except Exception:
                skipped += 1
                seen.discard(file_id)
                continue
            current = drive.metadata(file_id)
            if current.get("trashed") or current.get("version") != meta["version"] or not inside(drive, current, folder, options["archive"]):
                continue
            with self.store.connection(True) as db:
                now = int(time.time())
                title = meta["name"]
                if row:
                    item, rev = row["id"], row["rev"] + 1
                    db.execute(
                        "UPDATE items SET rev=?,state='live',title=?,drive_version=?,updated_at=?,source=? WHERE id=?",
                        (rev, title, meta["version"], now, "https://drive.google.com/open?id=" + file_id, item),
                    )
                else:
                    item, rev = str(uuid.uuid4()), 1
                    db.execute(
                        """INSERT INTO items(id,space,kind,origin,drive_id,drive_version,rev,state,title,source,created_at,updated_at)
                        VALUES (?,?,'document','drive',?,?,1,'live',?,?,?,?)""",
                        (item, space, file_id, meta["version"], title, "https://drive.google.com/open?id=" + file_id, now, now),
                    )
                for seq, start in enumerate(range(0, len(text), 1800)):
                    part = text[start : start + 2000]
                    if part.strip():
                        db.execute(
                            "INSERT INTO chunks(item,rev,seq,locator,body) VALUES(?,?,?,?,?)",
                            (item, rev, seq, f"chars:{start}-{start + len(part)}", part),
                        )
                    if start + 2000 >= len(text):
                        break
        with self.store.connection(True) as db:
            for row in db.execute(
                "SELECT id,drive_id FROM items WHERE space=? AND origin='drive' AND state='live'", (space,)
            ).fetchall():
                if row["drive_id"] not in seen:
                    db.execute(
                        "UPDATE items SET rev=rev+1,state='blocked',title='',source='',updated_at=unixepoch() WHERE id=?",
                        (row["id"],),
                    )
        return skipped
