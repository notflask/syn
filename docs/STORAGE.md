# Verschlüsselter Betrieb unter Linux

Die Anwendung verschlüsselt Archivobjekte, Backups, Cache-Inhalte und hinterlegte Google-Zugangsdaten. SQLite, Volltextindex, WAL und Arbeitskopien benötigen zusätzlich ein verschlüsseltes Dateisystem. Die Standardinstallation richtet dieses nicht automatisch ein.

## Beispiel mit gocryptfs und systemd

Voraussetzungen sind ein kompatibles Linux-System mit FUSE, gocryptfs, OpenSSL, Docker Compose und administrativem Zugriff. Das Beispiel verwendet einen neuen leeren Speicher. Bei bestehenden Installationen zuerst das Archivschlüsselmaterial unabhängig sichern und ein Backup testweise wiederherstellen. Keine neuen Schlüssel über vorhandene Dateien schreiben.

1. Als root die neuen Ordner anlegen und einen zufälligen Schlüssel erstellen. Bei vorhandenen Pfaden abbrechen.

```bash
set -eu
umask 077
mkdir /etc/syn-storage /var/lib/syn-private
mkdir /var/lib/syn-private/{cipher,open}
openssl rand -hex 48 > /etc/syn-storage/volume.key
gocryptfs -q -init -passfile /etc/syn-storage/volume.key /var/lib/syn-private/cipher >/dev/null
install -m 644 deploy/syn-storage.service.example /etc/systemd/system/syn-storage.service
systemctl daemon-reload
systemctl enable --now syn-storage.service
mountpoint -q /var/lib/syn-private/open
```

2. Der übergeordnete Ordner bleibt für root reserviert. Unter dem eingehängten Pfad einen Unterordner `data` mit Modus 700 und UID/GID des SYN-Dienstes anlegen. Nur dieses Unterverzeichnis darf als Bind-Mount in den Container. In der Compose-Umgebung `SYN_DATA_PATH=/var/lib/syn-private/open/data` setzen. Der Pfad darf auf dem ungemounteten Dateisystem nicht existieren. Compose erstellt ihn nicht automatisch. Vor dem Start mit `docker compose config -q` prüfen.
3. Bei einer Migration den Dienst stoppen, das bisherige Datenverzeichnis vollständig mit Eigentümern und Rechten kopieren und beide Verzeichnisse vergleichen. Für die Skripte muss das lokale `data` auf denselben Pfad zeigen. Für Neuinstallationen zuerst das Setup auf einem verschlüsselten Dateisystem ausführen. Die Standard-Skripte setzen einen lokalen Datenordner voraus.
4. Nach dem Start Mount, Containerzustand, Zugriffsrechte, SQLite-Integrität und Wiederherstellung testen. Erst dann alte Klartextkopien entfernen. Vor dem Aushängen immer zuerst SYN stoppen.

## Grenzen

Der Host entschlüsselt beim Booten automatisch. Wer root oder Docker kontrolliert, kann auf laufende Daten zugreifen. Auch ein vollständiges Serverabbild kann den Schlüssel enthalten. Den Volumenschlüssel einschließlich gocryptfs.conf und den separaten Archivschlüssel unabhängig vom Server sichern. Backups der ursprünglichen Umgebung, Swap, externe Protokolle, KI-Clients und Quelldateien in Drive liegen außerhalb dieses Schutzbereichs. Der Container hat kein zusätzliches Swap-Budget. Prüfe die Verschlüsselung des Host-Swaps separat.

Siehe [gocryptfs-Handbuch](https://github.com/rfjakob/gocryptfs/blob/master/Documentation/MANPAGE.md).
