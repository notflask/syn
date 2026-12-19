# Schema 5 · Wissensbereiche

Migration 005 ergänzt `space_moves`. Bei einem Bereichswechsel autorisiert eine Zeile innerhalb der Schreibtransaktion genau eine Zielrevision eines SYN-Eintrags. Danach entfernt die Anwendung die Zeile wieder. Der Revisionstrigger sperrt direkte Bereichswechsel ohne diesen Schritt. `move_item` prüft die erwartete Revision, den aktiven Zielbereich und offene Aufträge. Manuelle Links und offene Löschanfragen verhindern den Wechsel. Die ID und die Inhaltszeitstempel bleiben erhalten. Die neue Revision erzeugt Textindex und Entitäten neu. Der Worker ergänzt die Embeddings. Die Archivwarteschlange und das Ereignis `move` werden in derselben Transaktion geschrieben.

Für eine Wiederherstellung aus dem Drive-Archiv müssen die Zielbereiche mit identischen IDs vorhanden sein. Ein vollständiges SQLite-Backup enthält auch Bereiche und Rechte.

# Stand v1.0

Migration 004 (`db/004_v1.sql`, `src/syn/sql/004_v1.sql`) erweitert Schema v3 auf `user_version=4`:
- `sessions`: gehashte Admin-Sitzungs-IDs (`sha256(sid)`), Ablaufzeit und letzte Aktivität; überleben Neustarts und werden bei Passwortwechsel vollständig gelöscht.
- `oauth_clients`, `oauth_codes`, `oauth_tokens`: MCP OAuth-2.1-Server (Dynamic Client Registration, einmalige PKCE-`S256`-Codes mit kurzer Lebensdauer, gehashte Access- und rotierende Refresh-Tokens mit Fremdschlüssel-Kaskade auf `clients`).
- `activity_at`: absteigender Zeitindex auf `activity(at DESC)` für schnelle Verlauf-Bereinigung (`Store.prune_activity`).

# Stand v0.6

Der aktuelle Vertrag steht in STORAGE.md und README.md. Migration 003 ergänzt entities und approvals. Die Funktion syn_entities wird je Python-Verbindung registriert. Schreibzugriffe laufen über Store. Die folgenden älteren Entwürfe dienen als Hintergrund.

# SYN · Datenbankvertrag v2

Migration 002 ergänzt admin für die Einzelanmeldung, clients für MCP-Schlüsseldigests, settings für verschlüsselte Google-Konfiguration und Inventar sowie activity für erfolgreiche Speicherungen, Suchtreffer je Eintrag und Lesezugriffe. Der Python-Kern aktualisiert Version 1 beim Start auf 2. Bestehende Einträge bleiben erhalten.

Phase 3/4 implementiert die Transaktion für eigene Erinnerungen sowie die Suche und den Abschnittsabruf. Weitere Zustandswechsel und Worker-Abläufe sind als Vertrag für die nächste Implementierung beschrieben.

Die Migration db/001_initial.sql benötigt SQLite ab 3.38 mit FTS5. Pro Verbindung foreign_keys aktivieren und prüfen. Für die spätere lokale Datei WAL, synchronous=FULL und busy_timeout=5000 konfigurieren. Nur bei user_version=0 auf leerer Datenbank migrieren. Bei Fehler explizites Rollback, bei unbekannter Version Start abbrechen. Keine laufende SQLite-Datei in Drive synchronisieren. Für Snapshots die SQLite-Backup-API verwenden.

## Tabellen

| Tabelle | Bedeutung und Invarianten |
|---|---|
| spaces, grants | Ein Wissensbereich mit optionalem Quellordner und genau einer Rolle je Identität und Bereich. Standard ohne Zugriff. |
| items | Aktuelle lokale Projektion. UUID als Text, Zeiten in UTC-Sekunden. Eigene Revisionen und externe Drive-Versionen getrennt behandeln. |
| chunks, search | Textabschnitte und FTS5-Kopie mit identischer numerischer Zeilen-ID. Fundstelle etwa Überschrift oder Seite. |
| models, embeddings | Modellkennung inklusive Version, Dimension und Vektor als little-endian float32. Noch keine Vektorsuchmaschine. |
| links | Gerichtete Beziehung innerhalb eines Bereichs. Nur ausgeben, wenn beide Enden lesbar sind. Bei Änderungen neu ableiten. |
| cache | Metadaten entbehrlicher Kopien. Das Entfernen der Zeile löscht keine Datei. |
| jobs | Dauerhafte Aufgaben mit Versuchszähler, Fälligkeit, exklusiver Bearbeitungsfrist und optional verschlüsseltem Auftrag. |
| requests | Wiederholungsschutz je Identität und Anfrage-ID. Digest als HMAC über kanonischen Auftrag einschließlich Bereich und Operation. |
| checkpoints | Pro Drive-Änderungsstrom genau ein bestätigter Seitenstand. |
| readable | Sicht für lesbare, aktive und nicht abgelaufene Einträge. Kein Ersatz für Zugriffskontrolle im Dienst. |

## Transaktionen

**Eigene Erinnerungen.** BEGIN IMMEDIATE, Rolle und Bereich prüfen, Anfrage-ID nachschlagen. Gleiche Anfrage liefert dieselbe ID und Revision ohne neuen Auftrag. Abweichender Digest ergibt Konflikt. Neue Erinnerung mit rev=1 und state=live einfügen, Abschnitte erzeugen, Anfrage und publish-Auftrag samt vollständigem verschlüsseltem Archivobjekt in derselben Transaktion sichern. Erst nach Commit lokal gespeichert melden. Archivstatus bis zur bestätigten Übertragung als ausstehend anzeigen. live bedeutet lokal lesbar. Keine Netzaufrufe innerhalb einer Schreibtransaktion.

**Änderung.** Rolle und Herkunft prüfen. UPDATE mit WHERE id=? AND space=? AND rev=? AND state='live' AND origin='syn'. Genau eine geänderte Zeile verlangen. Jede Änderung erhöht rev um eins und entfernt alte Abschnitte, Vektoren, Cacheverweise und Beziehungen über Trigger. Neue Abschnitte und benötigte Beziehungen vor Commit wieder aufbauen. Bei Fehler alles zurückrollen. Keine INSERT OR REPLACE-Operation auf items. Ausschließlich der Dienst hat direkten Datenbankzugriff.

**Drive-Quelle.** Zuerst pending, bei Rechteverlust blocked. Bei neuer Version Zustand und rev gemeinsam ändern, index-Auftrag für diese Revision speichern. Nach Extraktion und erneuter Versionsprüfung in einer Transaktion zu live wechseln, rev erneut erhöhen und Abschnitte mit der neuen Revision schreiben. Veraltete Extraktionen verwerfen. Einträge mit deleted nie erneut importieren. Seitenstand gemeinsam mit zugehörigen lokalen Änderungen und Aufträgen bestätigen. Bei ungültigem Token vollständiger Abgleich. Quelle anhand der eindeutigen drive_id genau einem Bereich zuordnen.

**Worker.** Fälligen Auftrag oder abgelaufene Bearbeitungsfrist in kurzer Schreibtransaktion übernehmen. Zufällige lease_id, lease_until und attempts setzen. Nach Netzaufruf Abschluss nur mit derselben lease_id und gültiger Frist. Bei Timeout vor erneutem Upload nach Objektkennung und Inhaltsdigest suchen. Gleicher Inhalt zählt als Erfolg, Abweichung als Konflikt. Ein Worker verarbeitet Archivoperationen je Eintrag in Revisionsfolge. Bei vorübergehenden Fehlern mit wachsendem Abstand und Zufallsanteil wiederholen. Nach acht Versuchen failed melden und Payload für gezielte Wiederaufnahme behalten. Bei Erfolg Payload entfernen. Keine Garantie exakt einmaliger Ausführung über Netzwerkgrenzen.

**Vergessen.** Zugriff sofort sperren, rev erhöhen, state=deleted setzen, Titel, Zusammenfassung, Quelle und Konfidenz leeren. Offene Nutzdatenaufträge entwerten und Payload löschen. In derselben Transaktion forget und purge einreihen. Löschmarkierung vor Bereinigung alter SYN-Objekte bestätigen und verspätete Uploads abgleichen. Ausschlüsse externer Dateien separat sichern. Zugriff auf Cachedateien stets über die aktuelle Projektion prüfen. Ablaufzeit blendet Treffer aus, ein periodischer Auftrag übernimmt die Bereinigung. Restrisiken durch WAL, Dateireste, Papierkorb und Sicherungen getrennt behandeln. Sofortige physische Löschung ist nicht garantiert.

## Grenzen der geprüften Schicht

SQLite erzwingt Struktur, Referenzen, Revisionsfolge und Trigger. Der Dienst muss Rollen, Mindestqualität von IDs, Archivformat, Verschlüsselung, Dateibereinigung, Kontrollfluss der Aufträge und Drive-Rechte gewährleisten. Die Suchabfrage db/recall.sql erwartet vom Dienst validierte Parameter principal, space, query und k. Sie liefert Abschnitte. Zusammenführung, weitere Berechtigungsprüfung und Begrenzung der Antwort erfolgen danach. Für sichere exakte Suche nach Sonderzeichen und Kennungen zusätzliche Tests vorsehen.
