"""Consistent encrypted SQLite snapshots. Key stored separately."""
import errno
import os
import shutil
import sqlite3
import tempfile
import time
import uuid
from pathlib import Path

BLOCK = 1024**2
DEFAULT_RETENTION = 7


def backup_dir(store):
    root = store.path.parent / "backups"
    root.mkdir(mode=0o700, exist_ok=True)
    return root


def list_backups(store):
    root = store.path.parent / "backups"
    if not root.exists():
        return []
    result = []
    for path in sorted(root.glob("syn-*.bak")):
        try:
            st = path.stat()
        except OSError:
            continue
        result.append({"name": path.name, "bytes": st.st_size, "mtime": int(st.st_mtime)})
    return result


def snapshot(store, force=False, keep=DEFAULT_RETENTION):
    root = backup_dir(store)
    keep = max(1, min(int(keep), 30))
    old = sorted(root.glob("syn-*.bak"))
    if old and not force and time.time() - old[-1].stat().st_mtime < 86400:
        return None
    db_size = store.path.stat().st_size if store.path.exists() else 0
    if shutil.disk_usage(root).free < 4 * 1024**3 + db_size * 3:
        raise OSError("Backup-Speicherreserve")
    name = f"syn-{time.time_ns()}.bak"
    with tempfile.TemporaryDirectory(dir=root) as temp:
        raw = Path(temp) / "snapshot"
        target = sqlite3.connect(raw)
        try:
            with store.connection() as db:
                db.backup(target, pages=128)
        finally:
            target.close()
        nonce = uuid.uuid4().bytes
        with raw.open("rb") as source, (Path(temp) / name).open("wb") as out:
            index = 0
            while True:
                block = source.read(BLOCK)
                out.write(store.archive.seal(nonce + index.to_bytes(8, "big") + block) + b"\n")
                if not block:
                    break
                index += 1
        os.replace(Path(temp) / name, root / name)
    for path in old[: max(0, len(old) - (keep - 1))]:
        path.unlink(missing_ok=True)
    return name


def _decrypt_and_check(cipher, backup, raw):
    with Path(backup).open("rb") as source, raw.open("wb") as out:
        index = 0
        nonce = b""
        while True:
            line = source.readline(2 * BLOCK)
            if not line:
                raise ValueError("Unvollständiger Snapshot")
            block = cipher.decrypt(line.strip())
            if index == 0:
                if len(block) < 24:
                    raise ValueError("Ungültiger Block")
                nonce = block[:16]
            if block[:24] != nonce + index.to_bytes(8, "big"):
                raise ValueError("Ungültige Blockfolge")
            if len(block) == 24:
                if source.read(1):
                    raise ValueError("Unerwartete Daten")
                break
            out.write(block[24:])
            index += 1
    db = sqlite3.connect(raw)
    try:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Defekter Snapshot")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        items = db.execute("SELECT count(*) FROM items WHERE state='live'").fetchone()[0]
        return {"ok": True, "user_version": version, "live_items": items, "bytes": raw.stat().st_size}
    finally:
        db.close()


def verify_snapshot(cipher, backup):
    backup = Path(backup)
    with tempfile.TemporaryDirectory(dir=backup.parent) as temp:
        return _decrypt_and_check(cipher, backup, Path(temp) / "verify.db")


def _place_exclusive(raw, target):
    if target.exists():
        raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(target))
    try:
        os.link(raw, target)
        return
    except FileExistsError:
        raise
    except (PermissionError, OSError):
        pass
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    fd = os.open(target, flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as dst, raw.open("rb") as src:
            shutil.copyfileobj(src, dst, BLOCK)
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def restore_snapshot(cipher, backup, target):
    target = Path(target)
    if target.exists():
        raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(target))
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        raw = Path(temp) / "restore.db"
        info = _decrypt_and_check(cipher, backup, raw)
        _place_exclusive(raw, target)
        return info


if __name__ == "__main__":
    import argparse
    import json
    from cryptography.fernet import Fernet

    parser = argparse.ArgumentParser(description="SYN verschlüsselte Snapshots prüfen und wiederherstellen")
    parser.add_argument("--verify", action="store_true", help="Nur Integrität prüfen, ohne Zieldatei zu schreiben")
    parser.add_argument("key", type=Path)
    parser.add_argument("backup", type=Path)
    parser.add_argument("target", type=Path, nargs="?")
    args = parser.parse_args()
    cipher = Fernet(args.key.read_bytes().strip())
    if args.verify:
        print(json.dumps(verify_snapshot(cipher, args.backup), ensure_ascii=False))
    else:
        if not args.target:
            parser.error("Zielpfad erforderlich (oder --verify angeben)")
        info = restore_snapshot(cipher, args.backup, args.target)
        print(json.dumps(info, ensure_ascii=False))
