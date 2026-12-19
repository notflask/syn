"""System resource telemetry, cost overview and safe update management."""
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import time

import httpx

from . import __version__
from .backup import list_backups, snapshot, verify_snapshot

DEFAULT_COSTS = {
    "server_monthly_eur": 0.0,
    "drive_monthly_eur": 0.0,
    "other_monthly_eur": 0.0,
    "currency": "EUR",
    "note": "Lokale E5-Embeddings und FTS5 verursachen 0,00 EUR API-Kosten.",
}

DEFAULT_UPDATE = {
    "mode": "manual",
    "channel": "stable",
    "release_url": "",
    "auto_backup": True,
    "last_check": 0,
    "latest_version": __version__,
    "update_available": False,
    "status": "Aktuell",
}


def _read_setting(store, name, default):
    with store.connection() as db:
        row = db.execute("SELECT value FROM settings WHERE name=?", (name,)).fetchone()
    if not row:
        return dict(default)
    try:
        saved = json.loads(store.archive.cipher.decrypt(row[0]))
        if isinstance(saved, dict):
            return {**default, **saved}
    except Exception:
        pass
    return dict(default)


def _write_setting(store, name, data):
    with store.connection(True) as db:
        db.execute(
            "INSERT OR REPLACE INTO settings VALUES(?,?)",
            (name, store.archive.seal(json.dumps(data, ensure_ascii=False).encode())),
        )


def _dir_size(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for item in path.rglob("*"):
        if item.is_file():
            try:
                total += item.stat().st_size
            except OSError:
                pass
    return total


def _linux_meminfo() -> dict:
    mem = {}
    proc = Path("/proc/meminfo")
    if not proc.exists():
        return mem
    try:
        for line in proc.read_text(encoding="utf-8", errors="ignore").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                mem[parts[0].rstrip(":")] = int(parts[1]) * 1024
    except OSError:
        return {}
    return mem


def _process_rss_bytes() -> int:
    status = Path("/proc/self/status")
    if status.exists():
        try:
            for line in status.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.startswith("VmRSS:"):
                    parts = line.split()
                    if len(parts) >= 2 and parts[1].isdigit():
                        return int(parts[1]) * 1024
        except OSError:
            pass
    try:
        import resource
        usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return usage * (1 if platform.system() == "Darwin" else 1024)
    except Exception:
        return 0


def resource_stats(store) -> dict:
    home = store.path.parent
    disk = shutil.disk_usage(home)
    db_bytes = store.path.stat().st_size if store.path.exists() else 0
    wal_path = store.path.with_name(store.path.name + "-wal")
    wal_bytes = wal_path.stat().st_size if wal_path.exists() else 0
    cache_bytes = _dir_size(home / "drive-cache")
    backup_bytes = _dir_size(home / "backups")
    model_bytes = _dir_size(home / "e5")
    mem = _linux_meminfo()
    ram_total = mem.get("MemTotal", 0)
    ram_avail = mem.get("MemAvailable", 0)
    load_avg = list(os.getloadavg()) if hasattr(os, "getloadavg") else []
    with store.connection() as db:
        counts = dict(
            db.execute(
                """SELECT
                    (SELECT count(*) FROM items WHERE state='live') AS live_items,
                    (SELECT count(*) FROM items WHERE state='deleted') AS deleted_items,
                    (SELECT count(*) FROM chunks) AS chunks,
                    (SELECT count(*) FROM embeddings) AS embeddings,
                    (SELECT count(*) FROM entities) AS entities,
                    (SELECT count(*) FROM activity) AS activity_rows,
                    (SELECT count(*) FROM sessions WHERE expires_at>unixepoch()) AS active_sessions,
                    (SELECT count(*) FROM oauth_tokens WHERE expires_at>unixepoch()) AS active_oauth_tokens"""
            ).fetchone()
        )
    return {
        "version": __version__,
        "platform": platform.system(),
        "python": platform.python_version(),
        "cpu_count": os.cpu_count() or 1,
        "load_avg": [round(x, 2) for x in load_avg],
        "process_rss_bytes": _process_rss_bytes(),
        "ram_total_bytes": ram_total,
        "ram_available_bytes": ram_avail,
        "disk_total_bytes": disk.total,
        "disk_free_bytes": disk.free,
        "disk_used_bytes": disk.used,
        "db_bytes": db_bytes,
        "wal_bytes": wal_bytes,
        "cache_bytes": cache_bytes,
        "backup_bytes": backup_bytes,
        "model_bytes": model_bytes,
        "counts": counts,
        "in_docker": Path("/.dockerenv").exists(),
    }


def get_costs(store) -> dict:
    cfg = _read_setting(store, "cost_config", DEFAULT_COSTS)
    cfg["total_monthly_eur"] = round(
        float(cfg.get("server_monthly_eur", 0))
        + float(cfg.get("drive_monthly_eur", 0))
        + float(cfg.get("other_monthly_eur", 0)),
        2,
    )
    cfg["local_embedding_eur"] = 0.0
    return cfg


def update_costs(store, payload: dict) -> dict:
    cfg = _read_setting(store, "cost_config", DEFAULT_COSTS)
    for key in ("server_monthly_eur", "drive_monthly_eur", "other_monthly_eur"):
        if key in payload:
            val = float(payload[key])
            if not 0.0 <= val <= 100000.0:
                raise ValueError("Kostenbetrag außerhalb des gültigen Bereichs")
            cfg[key] = round(val, 2)
    if "note" in payload and isinstance(payload["note"], str):
        cfg["note"] = payload["note"].strip()[:300]
    _write_setting(store, "cost_config", cfg)
    return get_costs(store)


def get_update_status(store) -> dict:
    cfg = _read_setting(store, "update_config", DEFAULT_UPDATE)
    cfg["current_version"] = __version__
    cfg["backups_count"] = len(list_backups(store))
    return cfg


def configure_update(store, payload: dict) -> dict:
    cfg = _read_setting(store, "update_config", DEFAULT_UPDATE)
    if "mode" in payload:
        if payload["mode"] not in ("manual", "auto"):
            raise ValueError("Ungültiger Update-Modus")
        cfg["mode"] = payload["mode"]
    if "release_url" in payload:
        url = str(payload["release_url"]).strip()
        if url and not url.startswith("https://"):
            raise ValueError("Update-URL muss HTTPS verwenden")
        if len(url) > 500:
            raise ValueError("Update-URL zu lang")
        cfg["release_url"] = url
    if "auto_backup" in payload:
        cfg["auto_backup"] = bool(payload["auto_backup"])
    _write_setting(store, "update_config", cfg)
    return get_update_status(store)


def _version_tuple(v: str) -> tuple[int, ...]:
    nums = []
    for part in str(v).lstrip("vV").split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        nums.append(int(digits) if digits else 0)
    return tuple(nums or [0])


def check_for_updates(store) -> dict:
    cfg = _read_setting(store, "update_config", DEFAULT_UPDATE)
    now = int(time.time())
    cfg["last_check"] = now
    url = cfg.get("release_url", "").strip()
    if url:
        try:
            with httpx.Client(timeout=10) as client:
                resp = client.get(url, headers={"Accept": "application/json", "User-Agent": f"SYN/{__version__}"})
                resp.raise_for_status()
                body = resp.json()
            latest = str(body.get("tag_name") or body.get("version") or __version__).lstrip("vV")
            cfg["latest_version"] = latest
            cfg["update_available"] = _version_tuple(latest) > _version_tuple(__version__)
            cfg["status"] = f"Version {latest} verfügbar" if cfg["update_available"] else "Aktuell"
        except Exception as exc:
            cfg["status"] = f"Prüfung fehlgeschlagen ({type(exc).__name__})"
    else:
        git_dir = Path(__file__).resolve().parents[2] / ".git"
        if git_dir.exists() and shutil.which("git"):
            try:
                proc = subprocess.run(
                    ["git", "rev-parse", "--short", "HEAD"],
                    cwd=git_dir.parent,
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                commit = proc.stdout.strip() or "unbekannt"
                cfg["latest_version"] = __version__
                cfg["update_available"] = False
                cfg["status"] = f"Lokaler Stand {__version__} ({commit}) – Update-URL nicht gesetzt"
            except Exception:
                cfg["status"] = f"Version {__version__} aktiv"
        else:
            cfg["latest_version"] = __version__
            cfg["update_available"] = False
            cfg["status"] = f"Version {__version__} aktiv (keine Update-Quelle konfiguriert)"
    _write_setting(store, "update_config", cfg)
    return get_update_status(store)


def prepare_update_backup(store) -> dict:
    name = snapshot(store, force=True)
    path = store.path.parent / "backups" / name
    info = verify_snapshot(store.archive.cipher, path)
    return {"backup": name, **info}
