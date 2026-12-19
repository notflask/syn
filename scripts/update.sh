#!/usr/bin/env bash
set -euo pipefail
umask 077

ROOT="$(cd -- "$(dirname -- "$0")/.." && pwd)"
cd -- "$ROOT"

BIND_PORT="${SYN_BIND_PORT:-8765}"
HEALTH_URL="http://127.0.0.1:${BIND_PORT}/healthz"

log() { printf '[SYN-Update %s] %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"; }

wait_health() {
  for _ in $(seq 1 30); do
    if command -v curl >/dev/null && curl -fsS --max-time 3 "$HEALTH_URL" >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  return 1
}

log "Prüfe bestehende Daten und erstelle Vorab-Backup …"
if [[ ! -f data/syn.db || ! -f data/archive.key ]]; then
  log "Keine eingerichtete SYN-Installation unter $ROOT/data gefunden."
  exit 1
fi

MODE="venv"
if command -v docker >/dev/null && docker compose version >/dev/null 2>&1 && docker ps --format '{{.Names}}' | grep -qx 'syn-memory'; then
  MODE="docker"
fi

if [[ "$MODE" == "docker" ]]; then
  docker compose exec -T syn python -c "
from pathlib import Path
from syn.dashboard import open_store
from syn.system import prepare_update_backup
info = prepare_update_backup(open_store(Path('/data')))
print('Backup geprüft:', info['backup'])
"
else
  .venv/bin/python -c "
from pathlib import Path
from syn.dashboard import open_store
from syn.system import prepare_update_backup
info = prepare_update_backup(open_store(Path('data')))
print('Backup geprüft:', info['backup'])
"
fi

PREV_COMMIT=""
if [[ -d .git ]] && command -v git >/dev/null; then
  PREV_COMMIT="$(git rev-parse HEAD)"
  if git remote get-url origin >/dev/null 2>&1; then
    log "Lade aktuellen Stand von origin …"
    git fetch --tags origin
    git pull --ff-only origin "$(git rev-parse --abbrev-ref HEAD)"
  else
    log "Kein Git-Remote 'origin' konfiguriert – lokales Rebuild."
  fi
fi

if [[ "$MODE" == "docker" ]]; then
  log "Erstelle und starte aktualisierten Docker-Container …"
  docker compose build --pull
  docker compose up -d
else
  log "Aktualisiere Python-Paket und starte Dienst neu …"
  .venv/bin/python -m pip install --upgrade .
  if command -v systemctl >/dev/null && systemctl --user is-enabled syn-dashboard.service >/dev/null 2>&1; then
    systemctl --user restart syn-dashboard.service
  fi
fi

if wait_health; then
  log "Update erfolgreich. Healthcheck unter $HEALTH_URL bestanden."
  exit 0
fi

log "FEHLER: Healthcheck fehlgeschlagen! Starte automatisches Rollback …"
if [[ -n "$PREV_COMMIT" ]]; then
  git reset --hard "$PREV_COMMIT"
fi
if [[ "$MODE" == "docker" ]]; then
  docker compose build
  docker compose up -d
else
  .venv/bin/python -m pip install .
  if command -v systemctl >/dev/null && systemctl --user is-enabled syn-dashboard.service >/dev/null 2>&1; then
    systemctl --user restart syn-dashboard.service
  fi
fi
log "Rollback ausgeführt. Verschlüsseltes Vorab-Backup liegt in $ROOT/data/backups/."
exit 1
