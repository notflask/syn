import tempfile
import unittest
from pathlib import Path
from cryptography.fernet import Fernet
from syn.core import Store, ArchiveEnvelope, SynError
from syn.memory import Encoder

MODEL_DIR = Path(__file__).resolve().parents[1]/"data"/"e5"


class MemoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(Path(tmp.name)/"syn.db",ArchiveEnvelope(Fernet.generate_key()))
        for space in ("project","private"):
            self.store.create_space(space,space)
            self.store.grant("a",space,"writer")
        self.store.grant("b","project","reader")

    def add(self,title,text,space="project"):
        return self.store.remember("a",space,title,"note",title,text,"test")

    def test_summary_related_and_duplicate_chunks(self):
        self.add("SYN Gebühren","Details. Hosting kostet Geld. " * 120)
        self.add("SYN Betrieb","Hosting auf Hetzner.")
        self.add("Geheim","Hosting Intern.","private")
        result = self.store.context("b","project","Hosting")
        self.assertEqual(len(result["memories"]),2)
        self.assertIn("hosting",result["related"][0]["terms"])
        self.assertTrue(all("Hosting" in item["summary"] for item in result["memories"]))
        with self.assertRaises(SynError):
            self.store.context("b","private","Hosting")

    def test_conflict_hint(self):
        self.add("Mai","SYN Cache: 1 GB")
        self.add("Juni","SYN Cache: 2 GB")
        self.add("Intern","SYN Cache: 3 GB","private")
        result = self.store.context("b","project","Cache")
        self.assertEqual(len(result["possible_conflicts"]),1)
        self.assertEqual(result["possible_conflicts"][0]["field"],"syn cache")

    @unittest.skipUnless((MODEL_DIR/"model_quantized.onnx").exists(),"local E5 required")
    def test_semantics_and_isolation(self):
        self.add("Anreise","Der Parkplatz liegt hinter dem Bahnhof.")
        self.add("Essen","Die Banane ist gelb.")
        self.add("Parkplatz","Das Auto steht in der Tiefgarage.","private")
        query = "Wo kann ich mein Auto abstellen?"
        self.assertEqual(self.store.recall("b","project",query),[])
        memory = self.store.memory
        memory.configure(True)
        memory.encoder = Encoder(MODEL_DIR,False)
        self.assertEqual(memory.index(),3,memory.error)
        self.assertEqual(memory.index(),0)
        hits = self.store.recall("b","project",query)
        self.assertTrue(hits)
        self.assertEqual(hits[0]["title"],"Anreise")
        self.assertNotIn("Parkplatz",[h["title"] for h in hits])
        memory.configure(False)
        self.assertEqual(self.store.recall("b","project",query),[])
