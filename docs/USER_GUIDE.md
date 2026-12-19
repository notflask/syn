# SYN v1.0 · Bedienungsanleitung & Betriebshandbuch

## Übersicht und Darstellung

SYN übernimmt den Hell- oder Dunkelmodus des Geräts automatisch. In der Wissenskarte kennzeichnen Linienmuster die Beziehungen und Graustufen die Aktualität. Die Übersicht zeigt Suchtreffer und Lesezugriffe der letzten 24 Stunden in Stundenblöcken. Eine Suche mit mehreren Treffern kann mehrere Zugriffe erzeugen. Ein Klick auf einen Bereich öffnet die gefilterte Eintragsliste.

## Einträge und KI-Rechte nach Bereich verwalten

1. Unter **KI-Clients & Rollen → Wissensbereiche verwalten** die gewünschten Bereiche aktivieren. Pausierte Bereiche sind für MCP unsichtbar.
2. Unter **Rechte bearbeiten** einzelnen Clients gezielt Rechte geben. **Fehlende aktive Bereiche freigeben** ergänzt Lesen und Schreiben für fehlende Bereiche. Vorhandene Leserechte bleiben unverändert. Der Knopf erscheint nur, wenn aktive Bereiche fehlen. Später erstellte Bereiche separat prüfen.
3. Unter **Gedächtnis & Suche → Ansehen** den Zielbereich wählen und **Verschieben** bestätigen. Danach gelten die Rechte des Zielbereichs. Drive-Quelldateien folgen ihrer Ordnerzuordnung. Offene Archivaufträge zuerst abschließen lassen.
4. Bei unbekanntem Ablageort mit `search_all(query="…")` suchen. Auch `recall` und `get_context` suchen ohne Bereich oder mit `space="*"` in allen aktiven, lesbaren Bereichen. Für eine gezielte Suche eine konkrete ID angeben. Bei `read` die ID aus dem Treffer verwenden.

## Automatische Ablage und neue Bereiche

Bei `remember` und `save_conversation` kann der Client den Bereich weglassen oder `space="auto"` senden. Auch ältere Aufrufe mit `space="project"` nutzen die Zuordnung. SYN gleicht Titel, Projekt- oder Themazeile und die ersten 6000 Textzeichen lokal mit Bereichsnamen und Themenbegriffen ab. Bei Gleichstand oder schwachen Treffern bleibt der Eintrag in Projekt, sofern beschreibbar. Bei nur einem beschreibbaren Bereich verwendet SYN diesen. Die Antwort enthält die tatsächliche Bereichs-ID. Für einen festen Bereich die konkrete ID senden, für Projekt zusätzlich `pin_space=true`. Der Drive-Import folgt weiterhin der Ordnerkonfiguration.

Vor `create_space(name="…")` mit `list_spaces()` prüfen, ob der Bereich gebraucht wird. Erstellen erfordert Schreibrechte. Pro Client sind bis zu zehn Neuanlagen in 24 Stunden vorgesehen. Gleichnamige eigene Bereiche werden wiederverwendet. Es gibt kein MCP-Werkzeug zum Löschen von Bereichen.

Auf der eingerichteten Instanz teilen die sechs konfigurierten Clients neu per KI angelegte Bereiche miteinander, solange sie aktiv sind und Schreibrechte haben. Neue Clients gehören nicht automatisch zu dieser Gruppe. Außerhalb der Gruppe erhält nur der Ersteller Schreibrechte. Manuell im Dashboard angelegte Bereiche werden separat freigegeben.

Diese Anleitung beschreibt Einrichtung, tägliche Nutzung, Google-Drive-Anbindung, KI-Client-Integration, Sicherungen, Updates und Sicherheitsgrenzen von **SYN v1.0**.

---

## 1. Installation auf Linux / Hetzner

SYN läuft ressourcenschonend als Einzelprozess (Standardbudget: max. 768 MiB RAM, 1,5 vCPU, 4 GiB SSD-Sicherheitsreserve) und bindet ausschließlich an `127.0.0.1:8765` (bzw. einen frei wählbaren lokalen Port), sodass bestehende Serverdienste nicht gestört werden.

### 1.1 Einrichtung mit `setup.sh` (Docker Compose oder systemd)

```bash
cd /pfad/zu/SYN
bash setup.sh
```

Der Assistent führt automatisch durch folgende Schritte:
1. Prüfung des freien Speicherplatzes und ob Port `8765` frei ist (bei Belegung kann ein anderer lokaler Port gewählt werden).
2. Wahl zwischen **Docker Compose** (empfohlen: unprivilegierter Container, Read-Only-Dateisystem, `no-new-privileges`, `restart: unless-stopped`) oder nativer **Python-3.11-venv mit systemd-Dienst**.
3. Abfrage von **Dashboard-Benutzername** und **öffentlicher HTTPS-Adresse** (z. B. `https://syn.deine-domain.tld`, lokal `http://127.0.0.1:8765`).
4. Erzeugung eines zufälligen **24-Zeichen-Passworts**, das **einmalig in der Konsole** ausgegeben wird. Sofort im Passwortmanager sichern!
5. Automatischer Healthcheck über `http://127.0.0.1:8765/healthz`.

> **Wichtig:** `data/archive.key` und `data/syn.db` sind streng vertraulich (`chmod 700 data`, `chmod 600 data/archive.key`). Sichere `data/archive.key` getrennt außerhalb des Servers (z. B. im Passwortmanager).

### 1.2 HTTPS-Reverse-Proxy (Caddy oder Nginx)

SYN selbst terminiert kein TLS. Schalte einen Reverse-Proxy (z. B. Caddy oder Nginx) vor `127.0.0.1:8765`:
- Fertige Vorlagen liegen in [`deploy/Caddyfile.example`](../deploy/Caddyfile.example) und [`deploy/nginx-syn.conf.example`](../deploy/nginx-syn.conf.example).
- Wichtig für den Proxy:
  - `Host`-Header unverändert an SYN weiterreichen.
  - Antwort-Pufferung für `/mcp` deaktivieren (Streamable HTTP).
  - OAuth-Callback-Parameter (`/google/callback`, `/oauth/`) aus Access-Logs ausschließen.

---

## 2. Dashboard-Bereiche im Überblick

Nach der Anmeldung im Browser unter deiner SYN-Adresse stehen sechs Bereiche zur Verfügung:

1. **Übersicht (`#home`)**: Systemstatus, Kennzahlen (Einträge, Drive-Dokumente, Zugriffe, Clients), Speicher- und RAM-Balken, Schnellzugriff auf Sync und Backup sowie letzte Aktivitäten.
2. **Wissenskarte (`#graph`)**: Interaktive Force-Directed-Gedächtniskarte („Hindsight Map“) aller Erinnerungen und Dokumente — Knotenfärbung nach Aktualität (Blau → Violett → Rot), Knotengröße nach Verknüpfungen, vier umschaltbare Verbindungstypen (**semantisch** aus E5-Vektoren, **zeitlich**, **Entitäten** `Projekt:`/`Person:`, **Begriffe/Konflikte**), Suche, Zoom/Pan, Pause/Weiter, PNG-Export und Direktansicht per Klick.
2. **Gedächtnis & Suche (`#memory`)**:
   - **Wissensbrowser**: Einträge nach Bereich, Typ (`memory`, `decision`, `conversation`, `document`, `note`) und Suchtext filtern, Volltext & Entitäten ansehen oder direkt löschen.
   - **Löschanfragen**: Von Clients über `forget` angeforderte Löschungen bestätigen oder ablehnen.
   - **Suchverfahren & Feinabstimmung**: Wechsel zwischen reiner Volltextsuche (FTS5) und Hybrid-Suche (FTS5 + lokales ONNX-E5-Modell, 135 MB), Einstellung von `min_similarity`, `uncertain_threshold`, automatischer RAM-Entladung bei Leerlauf (`idle_unload_sec`) und Index-Stapelgröße.
3. **Google Drive (`#drive`)**: OAuth-Verbindung, visueller **Ordnerbrowser**, Quell- und Archivordner-Zuordnung, Sync-Intervall, verschlüsselter Backup-Export nach Drive, verschlüsselter Dateicache (0–15.360 MiB) und Dateibestand.
4. **KI-Clients & Rollen (`#clients`)**: MCP-Endpunkt (`/mcp`), OAuth-2.1-Discovery-URL, Bearer-Zugänge anlegen/rotieren/sperren, **Mehrfach-Bereichsrechte (`reader`, `writer`, `owner`) je Client**, registrierte OAuth-Clients, Wissensbereiche verwalten (erstellen, umbenennen, pausieren, Drive-Ordner zuweisen) sowie der **Einrichtungsassistent** mit fertigen Kopiervorlagen für alle 6 KI-Clients.
5. **System, Backups & Kosten (`#system`)**: Live-Serverressourcen (CPU, Load, RAM, SSD, DB/WAL/Cache/Backups/E5), monatliche Kostenübersicht (lokale Suche = 0,00 €/Monat), verschlüsselte Snapshots (herunterladen, Integrität prüfen, nach Drive exportieren), Update-Konfiguration, aktive Admin-Sitzungen, Verlauf-Aufbewahrung und Passwortwechsel.
6. **Aktivität & Verlauf (`#log`)**: Filterbares Prüfprotokoll der letzten 200 Ereignisse.

---

## 3. Google Drive (5 TB) verbinden und nutzen

1. Öffne im Dashboard **Google Drive** und kopiere die angezeigte **Callback-URL** (`https://deine-domain.tld/google/callback`).
2. In der [Google Cloud Console](https://console.cloud.google.com/):
   - Neues oder bestehendes Projekt wählen.
   - **Google Drive API** aktivieren.
   - **OAuth-Zustimmungsbildschirm** konfigurieren (im Testmodus die eigene Google-E-Mail als Testnutzer eintragen).
   - Unter **Clients / Anmeldedaten** einen **OAuth-Webanwendungs-Client** anlegen und exakt die kopierte Callback-URL als autorisierte Weiterleitungs-URI eintragen.
3. Client-ID und Client-Secret im SYN-Dashboard eintragen und auf **Mit Google anmelden** klicken.
4. Berechtigungen bestätigen (`drive.readonly` für Quellordner, `drive.file` für das verschlüsselte SYN-Archiv).
5. Über **Ordner wählen …** den gewünschten Quellordner (oder mehrere Quellordner unter **KI-Clients & Rollen → Wissensbereiche**) sowie optional einen Archivordner wählen (leer lassen erstellt automatisch `SYN Archive`).
6. Optional **„Verschlüsselte SQLite-Backups automatisch in den Drive-Archivordner exportieren“** aktivieren. Dadurch liegen die letzten 7 verschlüsselten Snapshots zusätzlich außerhalb des Hetzner-Servers.

**Ressourcenschonung bei 5 TB Drive:**
- SYN indiziert ausschließlich die explizit ausgewählten Quellordner (inkl. Unterordner), niemals pauschal alle 5 TB.
- Dateigrenzen: 12 MiB pro Datei, 2 MiB extrahierter Text, 500 PDF-Seiten, 32 MiB entpackte Office-Inhalte.
- Untrusted Binary-Parsing (PDF, DOCX, XLSX, PPTX) läuft in einem prozessisolierten Subprozess ohne Zugriff auf Schlüssel oder Tokens.
- Der lokale Dateicache speichert nur verschlüsselte Kopien bis zum gewählten Limit (Standard 1024 MiB) und hält immer mindestens 4 GiB SSD frei.

---

## 4. KI-Clients anbinden

Erstelle im Dashboard unter **KI-Clients & Rollen** für jeden Client einen eigenen Zugang (oder nutze OAuth 2.1 bei ChatGPT / Claude Connectors). Alle fertigen Konfigurationsvorlagen findest du direkt im Dashboard-Einrichtungsassistenten oder über `syn mcp-config <client> --url https://deine-domain.tld` sowie im Ordner [`integrations/`](../integrations/).

### 4.1 Claude Code (mit automatischem Kontextabruf & Gesprächsspeicherung)
1. Bearer-Schlüssel im Dashboard erzeugen und als Umgebungsvariable `SYN_TOKEN` exportieren.
2. Konfiguration aus `integrations/claude-code-hooks.json` in `~/.claude/settings.json` übernehmen.
3. **Automatische Hooks:**
   - `SessionStart` ruft `syn hook context` auf und injiziert relevante SYN-Erinnerungen sicher als `<syn-memory-context>` (reine Daten, keine Anweisungen).
   - `PreCompact` ruft `syn hook capture` auf, bereinigt Passwörter/Tokens/API-Keys automatisch (`redact_secrets`) und speichert das Gespräch idempotent in SYN.

### 4.2 Claude Desktop & Claude.ai
- **Claude Desktop:** Konfiguration aus `integrations/claude-desktop-config.json` in `claude_desktop_config.json` einfügen (oder Streamable HTTP mit Bearer-Header).
- **Claude.ai Remote Connector:** URL `https://deine-domain.tld/mcp` angeben — Claude nutzt automatisch den eingebauten **SYN OAuth-2.1-Server** (PKCE S256) und leitet zur SYN-Freigabeseite weiter.

### 4.3 ChatGPT (Remote MCP / Custom Connector)
1. In ChatGPT einen neuen MCP-Connector mit der URL `https://deine-domain.tld/mcp` anlegen.
2. ChatGPT erkennt automatisch `/.well-known/oauth-protected-resource`, registriert sich per Dynamic Client Registration (`/oauth/register`) und öffnet die SYN-Freigabeseite (`/oauth/authorize`).
3. Dort Wissensbereich und Rolle (`reader` / `writer` / `owner`) wählen und **Zugriff erlauben** klicken.

### 4.4 Gemini CLI
- Vorlage aus `integrations/gemini-cli-settings.json` in `~/.gemini/settings.json` eintragen.
- Gedächtnisregeln aus `integrations/memory-instructions.md` in `GEMINI.md` übernehmen.

### 4.5 OpenAI Codex CLI
- Vorlage aus `integrations/codex-config.toml` in `~/.codex/config.toml` eintragen und `SYN_TOKEN` als Umgebungsvariable setzen.
- Regeln aus `integrations/memory-instructions.md` in `AGENTS.md` übernehmen.

### 4.6 Antigravity
- Vorlage aus `integrations/antigravity-mcp.json` in `~/.gemini/config/mcp_config.json` übernehmen (Streamable HTTP `url` + `Authorization: Bearer` Header).

---

## 5. Backup, Wiederherstellung & Automatische Updates

### 5.1 Tägliches Backup & Integritätsprüfung
- SYN erzeugt täglich automatisch einen konsistenten, verschlüsselten SQLite-Snapshot unter `data/backups/syn-*.bak` (Aufbewahrung: letzte 7 Dateien).
- Im Dashboard unter **System, Backups & Kosten** lässt sich jede Sicherung mit **Integrität prüfen** verifizieren, herunterladen oder verschlüsselt in das Google-Drive-Archiv exportieren.
- Per CLI prüfen:
  ```bash
  python -m syn.backup --verify data/archive.key data/backups/syn-<zeitstempel>.bak
  ```

### 5.2 Wiederherstellung (bei gestopptem Dienst)
1. SYN stoppen (`docker compose down` oder `systemctl --user stop syn-dashboard.service`).
2. Alte `data/syn.db`, `data/syn.db-wal` und `data/syn.db-shm` wegsichern.
3. Snapshot prüfen und in neuen Zielpfad wiederherstellen:
   ```bash
   python -m syn.backup data/archive.key data/backups/syn-<zeitstempel>.bak data/wiederhergestellt.db
   mv data/wiederhergestellt.db data/syn.db
   ```
4. SYN wieder starten (`docker compose up -d` oder `systemctl --user start syn-dashboard.service`).

### 5.3 Sichere Updates mit Vorab-Backup & Rollback
```bash
bash scripts/update.sh
```
Das Skript erstellt zuerst ein geprüftes verschlüsseltes Vorab-Backup, aktualisiert Container/Paket, prüft `/healthz` und führt bei fehlgeschlagenem Healthcheck automatisch ein Rollback aus. Optional richtet `setup.sh` dafür einen wöchentlichen `systemd`-Timer (`syn-update.timer`) ein.

---

## 6. Ehrliche technische Grenzen & Sicherheitshinweise

- **Automatische Gesprächsspeicherung:** Vollautomatische Erfassung (`SessionStart` / `PreCompact` / `Stop`) ist technisch nur in Clients mit Hook-Unterstützung (z. B. Claude Code, CLI-Wrapper) möglich. In Web-Oberflächen wie ChatGPT Web oder Claude.ai Web gibt es keine externen Lifecycle-Hooks; dort erfolgt der Kontextabruf und das Speichern über MCP-Server-Instruktionen, MCP-Prompts (`start_with_context`, `capture_conversation`) und Systemregeln (`integrations/memory-instructions.md`).
- **Lokale Verschlüsselung:** Google-Zugangsdaten, Archivobjekte, Dateicache und Backups sind mit `data/archive.key` verschlüsselt. Die lokale SQLite-Datenbank (`data/syn.db` inkl. FTS5-Volltextindex) speichert durchsuchbaren Text im Klartext und benötigt geschützten Server-Speicher (`chmod 700 data`).
- **Bildscans & Altformate:** Gescannte PDFs ohne Textschicht benötigen externe OCR; alte Binärformate (`.doc`, `.xls`) vorab in `.docx`/`.xlsx` umwandeln.
- **Löschanfragen & Alt-Backups:** `forget` sperrt Einträge sofort und löscht frühere SYN-Archivdateien auf Drive nach Bestätigung im Dashboard. Bereits zuvor erzeugte ältere `.bak`-Sicherungen können ältere Stände enthalten, bis sie aus der 7-Tage-Rotation fallen.
