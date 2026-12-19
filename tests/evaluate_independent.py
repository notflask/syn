"""Independent 25-query German/English corpus benchmark (separate from evaluate.py)."""
from pathlib import Path
from statistics import median
import tempfile
import time

from cryptography.fernet import Fernet

from syn.core import ArchiveEnvelope, Store
from syn.memory import Encoder

INDEPENDENT_CASES = [
    ("Unser Nginx Proxy leitet syn.beispiel.de über Port 443 mit TLS 1.3 weiter.", "Wie ist HTTPS vor SYN konfiguriert?"),
    ("Die monatliche Backup-Prüfung findet am ersten Werktag statt.", "Wann testen wir die Wiederherstellung?"),
    ("Kontakt: Lukas Weber betreut die Buchhaltung und Steuerunterlagen.", "Wer kümmert sich um die Steuern?"),
    ("Der Stromanbieter wechselt am 1. Oktober zu Naturstrom.", "Ab wann gilt der neue Ökostromtarif?"),
    ("Das NAS im Keller hat die interne IP 192.168.178.42.", "Welche lokale Adresse hat der Netzwerkspeicher?"),
    ("Projekt Helios nutzt PostgreSQL 16 als Hauptdatenbank.", "Welche Datenbank läuft bei Helios?"),
    ("Flug LH402 nach New York geht um 13:45 ab Frankfurt.", "Wann startet die Maschine in die USA?"),
    ("Die Garantie für den Monitor endet im November 2028.", "Wie lange ist der Bildschirm noch abgedeckt?"),
    ("Für neue Mitarbeiter gilt eine Probezeit von sechs Monaten.", "Wie lang ist die Einarbeitungsphase im Vertrag?"),
    ("Das Vereinsheim wird mittwochs ab 18 Uhr für Jugendtraining genutzt.", "Wann trainiert die Jugend im Clubhaus?"),
    ("Der Kinderarzt befindet sich in der Schillerstraße 14.", "Wo ist die Praxis für die Kinder?"),
    ("Rezept für Pizzateig: 500 Gramm Mehl Typ 00 und 325 Milliliter Wasser.", "Wie viel Wasser kommt in den Teig für Pizza?"),
    ("API Rate Limit beträgt 120 Anfragen pro Minute je Schlüssel.", "Wie viele Requests pro Minute sind erlaubt?"),
    ("Der Winterreifenwechsel ist für Ende Oktober eingeplant.", "Wann kommen die kalten Reifen aufs Auto?"),
    ("Projekt Aurora verwendet Caddy statt Apache als Webserver.", "Welcher Webserver läuft bei Aurora?"),
    ("Notfallkontakt im Urlaub ist Tante Monika in Augsburg.", "Wen rufen wir im Notfall während der Reise an?"),
    ("Die Kündigungsfrist für das Fitness-Abo beträgt vier Wochen.", "Mit welcher Frist kann das Sportstudio gekündigt werden?"),
    ("Docker-Container laufen unprivilegiert mit maximal 768 MiB Arbeitsspeicher.", "Welches RAM-Limit gilt für Container?"),
    ("Seriennummer der Kamera: SN-8841-K9.", "SN-8841-K9"),
    ("Der Schlüssel für das Gartenhaus liegt in der blauen Blechdose.", "Wo finde ich den Gartenschuppen-Schlüssel?"),
    ("", "Wie hoch ist die Oberflächentemperatur auf dem Neptunmond Triton?"),
    ("", "Welche Akkorde spielt man im zweiten Satz der Mondscheinsonate?"),
    ("", "Wer gewann die Schachweltmeisterschaft im Jahr 1921?"),
    ("", "Welche chemische Formel hat Koffein in wässriger Lösung?"),
    ("", "Wie viele Einwohner hatte das antike Karthago vor den Punischen Kriegen?"),
]


def main():
    model_dir = Path("data/e5")
    if not (model_dir / "model_quantized.onnx").exists():
        print("E5-Modell fehlt unter data/e5")
        return
    with tempfile.TemporaryDirectory() as root:
        store = Store(Path(root) / "indep.db", ArchiveEnvelope(Fernet.generate_key()))
        store.create_space("s", "Unabhängig")
        store.grant("a", "s", "owner")
        for idx, (body, _) in enumerate(INDEPENDENT_CASES):
            if body:
                store.remember("a", "s", f"i-{idx}", "note", f"Doc {idx}", body, "independent")
        store.memory.configure(True)
        store.memory.encoder = Encoder(model_dir, False)
        assert store.memory.index(100) == 20, store.memory.error

        for semantic in (False, True):
            store.memory.configure(semantic)
            if semantic:
                store.memory.encoder = Encoder(model_dir, False)
            top1 = top5 = rejected = 0
            cold_ms = []
            warm_ms = []
            for idx, (body, query) in enumerate(INDEPENDENT_CASES):
                t0 = time.perf_counter()
                hits = store.recall("a", "s", query, 5)
                cold_ms.append((time.perf_counter() - t0) * 1000)
                t1 = time.perf_counter()
                store.recall("a", "s", query, 5)
                warm_ms.append((time.perf_counter() - t1) * 1000)
                titles = [h["title"] for h in hits]
                if body:
                    top1 += titles[:1] == [f"Doc {idx}"]
                    top5 += f"Doc {idx}" in titles
                else:
                    rejected += not any(not h["uncertain"] for h in hits)
            print(
                f"independent hybrid={semantic} top1={top1}/20 top5={top5}/20 "
                f"unknown_rejected={rejected}/5 cold_median_ms={median(cold_ms):.2f} warm_median_ms={median(warm_ms):.2f}"
            )


if __name__ == "__main__":
    main()
