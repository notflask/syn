#!/usr/bin/env bash
set -euo pipefail
umask 077

ROOT="$(cd -- "$(dirname -- "$0")" && pwd)"
cd -- "$ROOT"

BIND_PORT="${SYN_BIND_PORT:-8765}"

printf '\n=== SYN v1.0 Einrichtung ===\n\n'

# 1. Ressourcen- und Systemprüfung
AVAIL_KB=$(df -Pk "$ROOT" | awk 'NR==2 {print $4}')
AVAIL_GIB=$(( AVAIL_KB / 1048576 ))
printf 'Freier Speicher auf %s: %s GiB\n' "$ROOT" "$AVAIL_GIB"
if (( AVAIL_GIB < 5 )); then
  printf 'WARNUNG: Weniger als 5 GiB frei. SYN benötigt mindestens 4 GiB Sicherheitsreserve!\n' >&2
fi

if command -v ss >/dev/null; then
  if ss -tln 2>/dev/null | grep -qE "127\.0\.0\.1:${BIND_PORT}[[:space:]]|:${BIND_PORT}[[:space:]]"; then
    printf 'HINWEIS: Port %s ist bereits belegt (evtl. laufendes SYN oder anderer Dienst).\n' "$BIND_PORT"
    read -r -p "Anderen lokalen Port verwenden oder [${BIND_PORT}] beibehalten: " custom_port
    if [[ -n "${custom_port:-}" ]]; then
      BIND_PORT="$custom_port"
    fi
  fi
fi
export SYN_BIND_PORT="$BIND_PORT"

# 2. Betriebsmodus wählen (Docker bevorzugt, falls verfügbar)
USE_DOCKER=n
if command -v docker >/dev/null && docker compose version >/dev/null 2>&1; then
  read -r -p "Mit Docker Compose (isoliert, unprivilegiert) betreiben? [J/n] " ans
  if [[ "${ans:-J}" != [nN] ]]; then
    USE_DOCKER=j
  fi
fi

mkdir -p data
chmod 700 data

# 3. Bestehende Installation erkennen oder neu initialisieren
REUSE=n
if [[ -f data/archive.key && -f data/syn.db ]]; then
  read -r -p "Vorhandene Installation in data/ weiterverwenden? [j/N] " ans
  if [[ "${ans:-N}" == [jJyY] ]]; then
    REUSE=j
  fi
fi

if [[ "$USE_DOCKER" == "j" ]]; then
  export SYN_UID="$(id -u)"
  export SYN_GID="$(id -g)"
  printf 'Baue SYN Docker-Image …\n'
  docker compose build

  if [[ "$REUSE" != "j" ]]; then
    read -r -p "Dashboard-Benutzername: " login
    read -r -p "Öffentliche HTTPS-Adresse [http://127.0.0.1:${BIND_PORT}]: " origin
    origin="${origin:-http://127.0.0.1:${BIND_PORT}}"
    printf '\nErstelle Admin-Konto und 24-Zeichen-Zufallspasswort (einmalige Anzeige):\n'
    docker compose run --rm --no-deps \
      -e SYN_ARCHIVE_KEY="${SYN_ARCHIVE_KEY:-}" \
      syn setup "$login" "$origin"
    printf '\nWICHTIG: Passwort jetzt im Passwortmanager sichern! Es wird nicht erneut angezeigt.\n\n'
  fi

  chmod 600 data/archive.key 2>/dev/null || true
  docker compose up -d
  printf 'Warte auf Healthcheck (http://127.0.0.1:%s/healthz) …\n' "$BIND_PORT"
  for _ in $(seq 1 30); do
    if command -v curl >/dev/null && curl -fsS --max-time 3 "http://127.0.0.1:${BIND_PORT}/healthz" >/dev/null 2>&1; then
      printf 'SYN läuft gesund im Docker-Container (restart: unless-stopped) auf 127.0.0.1:%s.\n' "$BIND_PORT"
      break
    fi
    sleep 1
  done
else
  if [[ ! -x .venv/bin/python ]]; then
    python3 -m venv .venv
  fi
  .venv/bin/python -m pip install --upgrade pip >/dev/null
  .venv/bin/python -m pip install .

  if [[ "$REUSE" != "j" ]]; then
    read -r -p "Dashboard-Benutzername: " login
    read -r -p "Öffentliche HTTPS-Adresse [http://127.0.0.1:${BIND_PORT}]: " origin
    origin="${origin:-http://127.0.0.1:${BIND_PORT}}"
    printf '\nErstelle Admin-Konto und 24-Zeichen-Zufallspasswort (einmalige Anzeige):\n'
    .venv/bin/python -m syn.dashboard setup "$login" "$origin"
    printf '\nWICHTIG: Passwort jetzt im Passwortmanager sichern! Es wird nicht erneut angezeigt.\n\n'
  fi

  chmod 600 data/archive.key 2>/dev/null || true

  if command -v systemctl >/dev/null && systemctl --user show-environment >/dev/null 2>&1; then
    read -r -p "Als systemd-Benutzerdienst mit automatischem Neustart einrichten? [J/n] " service
    if [[ "${service:-J}" != [nN] ]]; then
      unit="$HOME/.config/systemd/user/syn-dashboard.service"
      mkdir -p -- "$(dirname -- "$unit")"
      cat > "$unit" <<EOF
[Unit]
Description=SYN Personal AI Memory v1.0
After=network-online.target

[Service]
Type=simple
WorkingDirectory=$ROOT
Environment=SYN_HOME=$ROOT/data
Environment=SYN_HOST=127.0.0.1
Environment=SYN_PORT=$BIND_PORT
ExecStart="$ROOT/.venv/bin/python" -m syn.dashboard serve
Restart=always
RestartSec=5
UMask=0077
MemoryMax=768M
NoNewPrivileges=true

[Install]
WantedBy=default.target
EOF
      systemctl --user daemon-reload
      systemctl --user enable syn-dashboard.service
      systemctl --user restart syn-dashboard.service
      printf 'systemd-Dienst aktiviert. Für Betrieb nach Abmeldung ggf. ausführen: sudo loginctl enable-linger %s\n' "$USER"

      read -r -p "Wöchentlichen automatischen Update-Timer (mit Vorab-Backup & Rollback) einrichten? [j/N] " autoupd
      if [[ "${autoupd:-N}" == [jJyY] ]]; then
        chmod +x "$ROOT/scripts/update.sh"
        cat > "$HOME/.config/systemd/user/syn-update.service" <<EOF
[Unit]
Description=SYN Safe Auto-Update
[Service]
Type=oneshot
WorkingDirectory=$ROOT
ExecStart=/usr/bin/env bash "$ROOT/scripts/update.sh"
EOF
        cat > "$HOME/.config/systemd/user/syn-update.timer" <<EOF
[Unit]
Description=Weekly SYN Safe Auto-Update
[Timer]
OnCalendar=Sun *-*-* 04:15:00
RandomizedDelaySec=1800
Persistent=true
[Install]
WantedBy=timers.target
EOF
        systemctl --user daemon-reload
        systemctl --user enable --now syn-update.timer
        printf 'Automatischer Update-Timer (sonntags ~04:15) aktiviert.\n'
      fi
      exit 0
    fi
  fi

  SYN_HOST=127.0.0.1 SYN_PORT="$BIND_PORT" exec .venv/bin/python -m syn.dashboard serve
fi

printf '\nNächste Schritte:\n'
printf '1. Reverse-Proxy (Caddy/Nginx) mit HTTPS auf 127.0.0.1:%s einrichten (Vorlagen in deploy/).\n' "$BIND_PORT"
printf '2. data/archive.key getrennt vom Server sichern.\n'
printf '3. Im Dashboard anmelden, Google Drive verbinden und MCP-Zugänge für KI-Clients anlegen.\n'
