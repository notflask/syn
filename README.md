# SYN v1.0 · Ein selbst gehostetes Gedächtnis für mehrere KI-Assistenten

Version 1.0 · Dashboard, Streamable HTTP & stdio MCP, MCP OAuth 2.1, verschlüsseltes Google-Drive-Archiv, isolierte Dokumentenextraktion, Hybrid-Suche (FTS5 + lokales E5), Backup/Restore und Client-Hooks für Claude, Gemini, ChatGPT, Codex und Antigravity.

## Kernfunktionen

- **Einheitliches Gedächtnis über alle KI-Clients**: 12 MCP-Werkzeuge (`create_space`, `search_all`, `list_spaces`, `remember`, `recall`, `read`, `get_context`, `update_memory`, `forget`, `status`, `save_conversation`, `find_entity`), 2 MCP-Prompts (`start_with_context`, `capture_conversation`) und 2 schreibgeschützte MCP-Ressourcen (`syn://spaces`, `syn://recent/{space}`).
- **Authentifizierung & Rechte**: Eigene Bearer-Schlüssel pro Client + vollständiger **MCP OAuth-2.1-Server** (RFC 9728, RFC 8414, RFC 7591 Dynamic Client Registration, PKCE `S256`, Refresh-Rotation, Admin-Freigabeseite) mit feingranularen Mehrfach-Bereichsrechten (`reader`, `writer`, `owner`).
- **Optimierte Hybrid-Suche & Ressourcenschutz**: SQLite FTS5 + lokales quantisiertes ONNX-Modell `multilingual-e5-small` (SHA-256-geprüft), Query-Embedding-LRU-Cache, begrenzter Vektor-Matrix-Cache und automatische RAM-Entladung bei Inaktivität.
- **Google-Drive-Integration (5 TB ressourcenschonend)**: OAuth-Token-Cache mit Retries, gebündelte Live-Rechteprüfung (`verify_many`), visueller Ordnerbrowser im Dashboard, Multi-Bereich-Quellordner, prozessisolierter Dokumenten-Parser (Text, Markdown, CSV, JSON, PDF, DOCX, XLSX, PPTX, Google Docs/Sheets/Slides), verschlüsselter LRU-Dateicache (0–15.360 MiB, 4 GiB SSD-Reserve) und optionaler verschlüsselter Backup-Export nach Drive.
- **Professionelles Dashboard**: Vollständige Verwaltung aller Einstellungen, Wissensbrowser, Ordnerauswahl, Rollenverwaltung, Ressourcen- & Kostenübersicht, Backup-Verifizierung, Update-Steuerung, Client-Einrichtungsassistent und Aktivitätsprotokoll unter strikter CSP (`default-src 'self'`).
- **Automatische Erfassung & Kontextabruf**: `syn hook context` und `syn hook capture` mit automatischer Secret-Redaktion (`redact_secrets`) für Claude Code und CLI-Hooks sowie Vorlagen für alle sechs KI-Clients in [`integrations/`](integrations/).
- **Container, Setup, Backup & Updates**: Unprivilegiertes `Dockerfile` + `docker-compose.yml` (Loopback-Bindung, Read-Only-FS, RAM/CPU-Limits, Healthcheck), interaktives `setup.sh` (Benutzername-Abfrage + einmaliges 24-Zeichen-Zufallspasswort), verschlüsselte SQLite-Snapshots (`syn.backup`) und `scripts/update.sh` mit Vorab-Backup und automatischem Rollback.

## Schnellstart (Linux / Hetzner)

```bash
bash setup.sh
```

`setup.sh` unterstützt sowohl **Docker Compose** (empfohlen) als auch **Python 3.11 venv + systemd**, schützt bestehende Dienste über Loopback-Portprüfung, fragt Benutzername und HTTPS-Adresse ab und zeigt das zufällige 24-Zeichen-Passwort einmalig in der Konsole an.

Reverse-Proxy-Vorlagen für HTTPS liegen in [`deploy/Caddyfile.example`](deploy/Caddyfile.example) und [`deploy/nginx-syn.conf.example`](deploy/nginx-syn.conf.example).

## Weiterführende Dokumentation

- [Bedienungsanleitung & Betriebshandbuch](docs/USER_GUIDE.md)
- [Architektur und Betriebsgrenzen](docs/ARCHITECTURE.md)
- [Datenmodell und Zustandswechsel](docs/DATABASE.md)
- [Client-Vorlagen und Auto-Hooks](integrations/)
- [Verschlüsselter Betrieb und Grenzen](docs/STORAGE.md)

## Lokal prüfen & testen

```bash
node --check src/syn/web/app.js
node --test tests/schema.test.mjs
uv run --extra test python -m unittest discover -s tests -p "test_*.py" -v
uv run --extra test python tests/evaluate.py
uv run --extra test python tests/evaluate_independent.py
```

Alle lokalen Schema-, Kern-, Drive-, Speicher-, Sicherheits-, OAuth-2.1-, Parser-Isolations- und Hook-Tests laufen mit synthetischen Daten ohne Netzwerk oder Live-Zugangsdaten.
