"""Run with python tests/evaluate.py from an installed SYN checkout."""
import tempfile
import time
from pathlib import Path
from statistics import median
from cryptography.fernet import Fernet
from syn.core import Store, ArchiveEnvelope
from syn.memory import Encoder

CASES = [
("Parkplatz hinter dem Bahnhof","Wo kann ich mein Auto abstellen?"),
("Die Rechnung für Hosting kostet 17 Euro","Was zahlen wir für den Server?"),
("Der Zahnarzttermin ist am 15. März","Wann muss ich zur Zahnkontrolle?"),
("Das WLAN heißt Garten","Wie heißt das drahtlose Netzwerk?"),
("Die Reise nach Madrid startet im Juni","Wann fliegen wir nach Spanien?"),
("Das Fitnessstudio öffnet um sechs Uhr","Ab wann kann ich trainieren?"),
("Die neue Bankkarte kommt per Post","Lieferung der Kreditkarte"),
("Mietvertrag endet am 31. Juli","Bis wann läuft die Wohnungsmiete?"),
("Datensicherung jeden Sonntag","Wann läuft das Backup?"),
("Fußballtraining dienstags","Wann übt die Mannschaft?"),
("Frau Berger leitet das Team","Wer ist die Chefin?"),
("Die Kaffeemaschine braucht neue Filter","Zubehör für Kaffee"),
("Kundenmeeting am 12. April","Besprechung mit dem Auftraggeber"),
("Der Fahrradschlüssel hängt an der Wand","Wo ist der Schlüssel fürs Rad?"),
("Der Hund braucht Futter","Was muss ich für meinen Vierbeiner kaufen?"),
("Projekt Atlas startet 2027","Atlas 2027"),
("Ersatzakku XQ-903","XQ-903"),
("Projekt Nord verwendet SQLite","Nord SQLite"),
("Kontakt: Max Muster","Max Muster"),
("Zug nach Hamburg um 09:13","Hamburg 09:13"),
("Projekt Grün Budget 4500 Euro","Budget Grün"),
("SYN Cache: 1 GB","Cache SYN"),
("Python Version 3.11","Python 3.11"),
("DNS Eintrag für example.org","DNS example.org"),
("Das Gerät hat Nummer 712249","Gerät 712249"),
("Hotelreservierung für den 2. Dezember","Hotelreservierung Dezember"),
("Besuch am 14. August","Besuch August"),
("","Molekularstruktur von Uranhexafluorid"),
("","Welcher Jazzmusiker spielt Saxofon?"),
("","Vulkanaktivität auf dem Mars"),
]

with tempfile.TemporaryDirectory() as root:
    store=Store(Path(root)/"bench.db",ArchiveEnvelope(Fernet.generate_key()))
    store.create_space("s","Test")
    store.grant("a","s","owner")
    for n,(body,_) in enumerate(CASES):
        if body:
            store.remember("a","s",str(n),"note",str(n),body,"synthetic")
    memory=store.memory
    memory.configure(True)
    memory.encoder=Encoder(Path("data/e5"),False)
    assert memory.index(100)==27, memory.error
    elapsed=[]
    for semantic in (False,True):
        memory.configure(semantic)
        if semantic:
            memory.encoder=Encoder(Path("data/e5"),False)
        top=found=unknown=0
        for n,(body,query) in enumerate(CASES):
            start=time.perf_counter()
            hits=store.recall("a","s",query,5)
            elapsed.append((time.perf_counter()-start)*1000)
            ids=[h["title"] for h in hits]
            if body:
                top+=ids[:1]==[str(n)]
                found+=str(n) in ids
            else:
                unknown+=not any(not h["uncertain"] for h in hits)
        print("hybrid",semantic,"top1",top,"top5",found,"no confident hit",unknown,"median ms",round(median(elapsed),2))
        elapsed.clear()
    with store.connection(True) as db:
        db.execute("""WITH RECURSIVE seq(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM seq WHERE n<9973)
            INSERT INTO items(id,space,kind,origin,rev,state,title,created_at,updated_at)
            SELECT 'load-'||n,'s','note','syn',1,'live','Archiv '||n,1,1 FROM seq""")
        db.execute("INSERT INTO chunks(item,rev,seq,body) SELECT id,1,0,'Archiv '||id FROM items WHERE id LIKE 'load-%'")
        db.execute("""INSERT INTO embeddings SELECT c.id,e.model,e.dims,e.vector FROM chunks c
            CROSS JOIN (SELECT * FROM embeddings LIMIT 1) e WHERE c.item LIKE 'load-%'""")
    for _,query in CASES:
        start=time.perf_counter()
        store.recall("a","s",query,5)
        elapsed.append((time.perf_counter()-start)*1000)
    print("10k synthetic vectors p95 ms",round(sorted(elapsed)[28],2))
