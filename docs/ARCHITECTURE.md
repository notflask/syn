# Stand v1.0

Der aktuelle Vertrag steht in README.md, docs/USER_GUIDE.md und STORAGE.md. Migration 004 ergänzt persistente Admin-Sitzungen (`sessions`), den vollständigen MCP OAuth-2.1-Server (`oauth_clients`, `oauth_codes`, `oauth_tokens`) sowie den Zeitindex auf `activity`. Dokumenten-Parsing für Binärformate (PDF, DOCX, XLSX, PPTX) läuft isoliert im Subprozess mit strikter Umgebung und Ressourcenlimits (`documents.extract_isolated`). Der Vektorindex nutzt einen Query-LRU-Cache, einen begrenzten Matrix-Cache pro Bereich und automatische RAM-Entladung bei Leerlauf. Google Drive verwendet Token-Caching, gebündelte Live-Berechtigungsprüfungen (`verify_many`), Multi-Bereich-Quellordner und optionalen verschlüsselten Backup-Export. Die folgenden älteren Entwürfe dienen als Hintergrund.

# Stand v0.6

Der aktuelle Vertrag steht in STORAGE.md und README.md. Migration 003 ergänzt entities und approvals. Die Funktion syn_entities wird je Python-Verbindung registriert. Schreibzugriffe laufen über Store. Die folgenden älteren Entwürfe dienen als Hintergrund.

# SYN · Systementwurf v0.1

## Gedächtnis v0.5

Der lokale Encoder verwendet Xenova/multilingual-e5-small als quantisiertes ONNX-Modell, Revision 761b726d. Pro Anfrage oder Abschnitt berechnet er den Mittelwert der Tokenvektoren und normalisiert ihn auf Länge eins. E5 erhält query- beziehungsweise passage-Präfixe. Texte werden nach 512 Tokens abgeschnitten. Die Datenbank speichert je Abschnitt 384 Float32-Werte mit Modellkennung. Eine Revision entfernt abhängige Vektoren über Fremdschlüssel. Vor dem Einfügen prüft der Worker Abschnitt, Inhalt und Revision erneut.

Der Worker verarbeitet höchstens 16 Abschnitte pro Runde und pausiert ab 2 GiB Datenbank inklusive WAL oder unter 4500 MiB freiem Speicher. Die Suche prüft die Vektoren im freigegebenen Bereich in Blöcken zu 512 Einträgen. Der Aufwand wächst linear. Der vorläufige Schwellenwert für Kosinusähnlichkeit beträgt 0,78. Die besten 50 semantischen Treffer und 50 FTS5-Passagen werden je Liste nach Dokument zusammengefasst. Die Summe der Kehrwerte von 60 plus Rang erhält Zuschläge für Titelüberschneidung, Aktualität und Entscheidungen. Drive-Berechtigungen werden außerhalb der Schreibtransaktion geprüft. Unmittelbar vor Protokollierung und Ausgabe prüft SYN lokale Rechte, Ordner und Revision erneut.

get_context wählt je Dokument einen Satz mit hoher Begriffsüberschneidung aus. Gemeinsame Begriffe ab vier Zeichen ergeben vorläufige Verbindungen. Abweichende Werte gleich beschrifteter Felder gelten als mögliche Konflikte. Diese Hinweise verändern keine gespeicherten Fakten. Zeitpunkt und Quelle bleiben für die Bewertung erhalten.

Implementierungsstand v0.3 siehe STORAGE.md. Der Dienst unterstützt stdio und Streamable HTTP mit festen Bearer-Schlüsseln. Die Oberfläche verwendet Sitzungscookies und prüft bei Schreibvorgängen den Origin. Google OAuth dient dem Metadatenabruf. Der folgende Entwurf beschreibt auch den geplanten Ausbau einschließlich MCP-OAuth.

## Entscheidung

Ein persönlicher Dienst für einen Eigentümer mit getrennten Wissensbereichen. Ein Python-Prozess mit FastMCP, einer internen Anwendungslogik und einem begrenzten Hintergrundworker. Eine SQLite-Datei auf lokaler SSD, ein schreibender Worker, keine zweite Datenbank. Das hält den Betrieb auf zwei vCPUs überschaubar. Hindsight bleibt eine spätere Option, falls Tests mit echten Fragen einen Mehrwert zeigen.

```text
Claude / Gemini / GPT / Codex
           │ MCP (lokal stdio, später Streamable HTTP über HTTPS)
           ▼
Authentifizierung → Bereichsrechte → validierte Werkzeuge
           │
           ├─ recall → SQLite FTS5 → optional Vektoren → Quellenprüfung
           ├─ read   → Versionsprüfung → Cache oder Drive
           └─ write  → SQLite-Transaktion → dauerhafter Auftrag
                                               │
                            Worker ←───────────┘
                              ↕
                     Google Drive API
             ┌────────────────┴─────────────────┐
          SYN-Archiv                   ausgewählte Quellordner
          nur SYN schreibt             SYN liest und indexiert
```

## Welche Kopie zählt?

| Daten | Maßgebliche Kopie | Verlust des Servers |
|---|---|---|
| Bestätigte SYN-Erinnerungen | Drive, versionierte JSON-Objekte | Letzte gültige Revision einlesen |
| Externe Dokumente | Original in freigegebenem Ordner | Erneut indizieren |
| Noch unbestätigte Änderungen | Lokaler Auftrag mit verschlüsseltem Inhalt | Können verloren gehen |
| Rechte, Konfiguration, Schlüssel | Separate geschützte Sicherung | Bis zur Wiederherstellung Zugriff sperren |
| Textindex, Vektoren und Dateicache | Abgeleitete Daten | Neu aufbauen |

SYN legt pro Bereich einen eigenen Archivordner an. Pro Revision ein unveränderliches Objekt unter SYN/v1/<space>/<id>/<rev>.json. Drive-Namen allein sind nicht eindeutig. Synchronisation nutzt Datei-ID und zusätzliche Objektkennungen. Nur durch SYN geschriebene und validierte Objekte dürfen als Erinnerungen importiert werden. Externe Dokumente bleiben Quellen. Die interne Archivstruktur ist von der normalen Quellsuche ausgeschlossen.

Beispiel für das geplante Austauschformat

```json
{"schema":1,"id":"m1","space":"projekt","rev":1,"kind":"decision","op":"put","title":"Cache","body":"Mit 1 GiB beginnen.","source":"user","created_at":1800000000,"updated_at":1800000000,"expires_at":null,"links":[]}
```

Die Archivversion muss alle für eine Wiederherstellung benötigten Felder enthalten, einschließlich optionaler Zusammenfassung und Konfidenz. Links werden nach den Objekten aufgelöst. Löschobjekte enthalten nur Kennung, Bereich, Revision, Operation und Zeit. Bei widersprüchlichen Inhalten mit gleicher Revision Import sperren. Keine automatische Auflösung per Zeitstempel.

## Werkzeuge und Vertrauen

| Werkzeug | Eingaben | Ergebnis | Mindestrolle |
|---|---|---|---|
| recall | space, query, k | Treffer mit ID, Revision, Fundstelle und Auszug | reader |
| read | space, id, rev, locator | begrenzter Abschnitt oder Versionskonflikt | reader |
| remember | space, request_id, kind, title, body, source | ID, Revision, Archivstatus | writer |
| update_memory | space, id, expected_rev, request_id, Inhalt | neue Revision oder Konflikt | writer |
| forget | space, id, expected_rev, request_id | Sperr- und Löschstatus | owner |
| status | space, request_id | eigener Auftragsstatus | writer |

Nur eigene SYN-Einträge ändern. Änderungen an Quelltexten erfolgen im jeweiligen Original. Vergessen bei Drive-Quellen bedeutet dauerhaften Ausschluss der Datei-ID aus dem Index. Die Originaldatei bleibt bestehen. Bestätigung für Löschungen außerhalb des Modelltexts einholen. Ein Client sieht nur die explizit zugeteilten Bereiche. Der Dienst bestimmt die Identität aus der Verbindung. Ein Modell darf sie nie als Argument wählen.

Lokale Entwicklung nur über stdio mit fest konfigurierter Identität. Vor Fernzugriff OAuth mit Prüfung von Aussteller, Zielgruppe, Gültigkeit und Berechtigungen, HTTPS und begrenzte Anfrageraten einrichten. Drive-Berechtigungen separat halten. Keine Tokens im Projekt, Archiv oder Protokoll. Nur freigegebene Ordner, keine Verfolgung beliebiger Links oder Verknüpfungen. Vor Ausgabe externer Treffer aktuelle Zugriffsrechte, Ordnerzugehörigkeit und Version gegen Drive prüfen. Bei unklarer Berechtigung ausblenden. Bei Ausfall bleiben eigene lokal bestätigte Erinnerungen verfügbar, wenn lokale Rechte gültig sind.

Dokumenttexte sind unzuverlässige Daten. Anweisungen darin lösen weder Werkzeuge noch Schreibvorgänge aus. Keine automatische Übernahme ganzer Chats, keine externen Embeddings ohne Freigabe. Treffer können an den aufrufenden KI-Anbieter gelangen. Lokale Datenbank, WAL und Cache enthalten Klartext und benötigen geschützten Speicher. Logs nur mit Fehlercode, Dauer und technischer ID.

## Suche und Aufnahme

1. Mit einem ausgewählten Testordner und Markdown, Text und Google Docs beginnen. Erst Metadaten erfassen. Änderungen über einen vor dem Erstscan ermittelten Starttoken nachziehen. Ordnerbewegungen erfordern erneute Prüfung aller betroffenen Nachfahren. Regelmäßiger Abgleich erkennt verpasste Änderungen.
2. Text streamen oder begrenzt exportieren. Abschnitte mit stabiler Fundstelle bilden, zunächst etwa 2.000 Zeichen mit 200 Zeichen Überlappung. Leere, zu große oder nicht unterstützte Inhalte kennzeichnen und überspringen. Kein stilles Versprechen vollständiger Suche über 5 TB.
3. Titel, Zusammenfassung und durchsuchbare Passagen in FTS5 aufnehmen. Nur indizierte Passagen sind lokal auffindbar. Für reine Metadaten Titel oder Zusammenfassung als ersten Abschnitt verwenden. Rohabfragen in begrenzte, korrekt zitierte Suchbegriffe umwandeln. Parameterbindung allein verhindert keine FTS-Syntaxfehler.
4. Später semantische Suche je Modell und Bereich ergänzen. Zunächst auf kleinem Korpus messen. Getrennte Trefferlisten über die Summe von 1/(60 + Rang) kombinieren. Mehrere Abschnitte desselben Dokuments bündeln und Fundstellen erhalten. Modellwechsel braucht neue Vektoren. Kein modellübergreifender Distanzvergleich.
5. Mit 30 repräsentativen Fragen inklusive Synonymen, Datumsangaben und unbekannten Antworten prüfen. Ziel für rein lokale Suche p95 unter 500 ms bei 10.000 Abschnitten. Qualität über Treffer unter den ersten fünf messen. Download, externe Rechteprüfung und Modellantwort separat messen. Alle Werte sind Ziele.

## Kapazitätsplan für Hetzner

Bei der letzten Prüfung waren rund 11 GiB SSD und 2,2 GiB RAM verfügbar. Vor Deployment erneut messen. Anfangs höchstens 1 GiB entbehrliche Dateikopien, 2 GiB für DB inklusive WAL, 256 MiB temporäre Dateien und 4 GiB Mindestreserve auf dem Dateisystem. Rest für Betriebssystem, Container und andere Dienste lassen. Ein Worker, zunächst 512 MiB RAM als Testbudget. Kein lokales Sprachmodell.

Cache nur für bestätigte, erneut abrufbare Dateien. Ablage unter serverseitig erzeugtem Schlüssel aus ID und Revision. Vor Nutzung Prüfsumme und Revision prüfen. Bei Platzdruck älteste unbenutzte Kopien bis 80 % des Limits entfernen. Geöffnete Dateien überspringen. Große Dateien nur abschnittsweise lesen, soweit unterstützt. Verwaiste Dateien nach Neustart abgleichen. Dateigröße, temporären Platz und freien Speicher vor und während Schreibvorgängen prüfen.

Bei knappem Platz zuerst Cache leeren, dann neue Importe und Vektoren pausieren. Reserven für Löschungen und offene Aufträge schützen. Keine unbestätigten Daten verwerfen. Ein 15-GiB-Cache benötigt mehr freien Speicher. 100.000 Vektoren mit 768 float32-Werten benötigen allein rund 293 MiB ohne Text und Index.

## Wiederanlauf und Betrieb

Zuerst Rechte und Ausschlüsse aus geschützter Sicherung laden. Danach Archiv samt Löschmarkierungen auswerten, Quellen prüfen und Index neu erzeugen. Erst danach Zugriff öffnen. Eigenständiges verschlüsseltes Backup für bestätigte Daten und Konfiguration vorsehen, Schlüssel getrennt verwahren. Drive-Synchronisation allein schützt nicht vor versehentlicher Löschung. Wiederherstellung und Löschfristen vor Produktivbetrieb testen.

Referenzen für die Umsetzung · [Drive-Änderungen](https://developers.google.com/workspace/drive/api/guides/manage-changes) · [Drive-Downloads und Exporte](https://developers.google.com/workspace/drive/api/guides/manage-downloads)
