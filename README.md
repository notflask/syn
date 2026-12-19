<h2><img src="./assets/syn.svg" alt="" width="40" align="absmiddle" />&nbsp;&nbsp;syn</h2>

**Ein gemeinsames Gedächtnis für deine KI-Assistenten**

Du planst ein Projekt mit ChatGPT und setzt es später mit Codex um. Über syn kann Codex die gespeicherten Entscheidungen nachlesen. Du musst den Chat nicht kopieren.

### So funktioniert’s

- Verbinde deine Assistenten über MCP mit deinem eigenen Server.
- Lege pro Wissensbereich fest, wer lesen und schreiben darf.
- Durchsuche Gespräche und Dokumente oder folge ihren Verbindungen auf der Wissenskarte.

### Installation unter Linux

```bash
git clone https://github.com/notflask/syn.git
cd syn
bash setup.sh
```

Das Skript zeigt dein Passwort einmal an. Für die [Verschlüsselung der Datenbank](docs/STORAGE.md) brauchst du ein verschlüsseltes Dateisystem.

[Anleitung](docs/USER_GUIDE.md) · [KI-Assistenten verbinden](integrations/) · [Architektur](docs/ARCHITECTURE.md) · [Datenmodell](docs/DATABASE.md)
