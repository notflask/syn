import asyncio
import tempfile
import unittest
from pathlib import Path
from cryptography.fernet import Fernet
from syn.core import Store, ArchiveEnvelope, SynError
from syn.drive import setting
from syn.revisions import status
from syn.spaces import create_for_client
from syn.server import make_server


class SpaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = s = Store(Path(tmp.name)/"syn.db", ArchiveEnvelope(Fernet.generate_key()))
        for space in ("project","Trading","Mathe","Studium","Ich"):
            s.create_space(space,space)
            s.grant("a",space,"writer")
        for user in ("b","c","d"):
            s.grant(user,"project","reader" if user=="b" else "writer")
        with s.connection(True) as db:
            for user in ("a","b","c","d"):
                db.execute("INSERT INTO clients VALUES(?,?,?,NULL)",(user,user,user))
        setting(s,"ai_space_members",["a","b","c"])

    def save(self,title,space="auto",body="Suchwort",**kwargs):
        return self.store.remember("a",space,title,"note",title,body,"test",**kwargs)

    def test_routing(self):
        for title,expected in [("GEX-Dashboard","Trading"),("Mathe · Ableitung","Mathe"),
                               ("Studium · Mathe","Mathe"), ("Klausur an der Uni","Studium"),("Meine Familie","Ich"),
                               ("Ich baue eine App","project")]:
            saved=self.save(title,"project")
            self.assertEqual(saved["space"],expected)
            self.assertEqual(status(self.store,"a","auto",title)["item"],saved["id"])
        self.assertEqual(self.save("Protokoll",body="Projekt: Trading")["space"],"Trading")
        self.assertEqual(self.save("Trading Code","project",pin_space=True)["space"],"project")
        self.assertEqual(self.save("Mathe und Trading","Ich")["space"],"Ich")
        saved=self.save("Fotografie")
        create_for_client(self.store,"a","Fotografie")
        self.assertEqual(self.save("Fotografie"),saved)
        self.assertEqual(self.save("Fotografie · Kamera")["space"],"Fotografie")
        self.store.set_space_enabled("Trading",False)
        self.assertEqual(self.save("Trading Strategie")["space"],"project")

    def test_global(self):
        self.save("Mathe")
        self.save("Trading")
        self.save("Andere")
        s=self.store
        self.assertEqual({h["space"] for h in s.recall("a","*","Suchwort")},{"project","Mathe","Trading"})
        self.assertEqual({h["space"] for h in s.recall("b","*","Suchwort")},{"project"})
        s.set_space_enabled("Mathe",False)
        self.assertEqual({h["space"] for h in s.context("a","*","Suchwort")["memories"]},{"project","Trading"})
        self.assertEqual(len(s.recall("a","*","Suchwort",1)),1)
        with self.assertRaises(SynError):
            s.recall("a","*","Suchwort",51)

    def test_recheck_after_inference(self):
        from unittest.mock import patch
        self.save("Trading")
        def revoke(*args):
            with self.store.connection(True) as db:
                db.execute("DELETE FROM grants WHERE principal='a' AND space='Trading'")
            return []
        with patch.object(self.store.memory, "nearest", side_effect=revoke):
            with self.assertRaises(SynError):
                self.store.recall("a","*","Suchwort")

    def test_creation(self):
        s=self.store
        for name in ("auto","*","   ","../tmp"):
            with self.assertRaises(SynError):
                create_for_client(s,"a",name)
        with self.assertRaises(SynError):
            create_for_client(s,"b","Schule")
        self.assertEqual(create_for_client(s,"a","Schule")["writers"],2)
        self.assertFalse(create_for_client(s,"a","schule")["created"])
        self.assertIn("Schule",[x["id"] for x in s.list_spaces("c")])
        for p in ("d","b"):
            self.assertNotIn("Schule",[x["id"] for x in s.list_spaces(p)])
        with self.assertRaises(SynError):
            create_for_client(s,"d","Schule")
        self.assertEqual(create_for_client(s,"d","Kochen")["writers"],1)

    def test_tools(self):
        async def run():
            app=make_server(self.store,"a")
            await app.call_tool("create_space",{"name":"Reisen"})
            await app.call_tool("save_conversation",dict(request_id="r",title="Reisen",transcript="Fahrkarte",source="Test"))
            result=await app.call_tool("search_all",dict(query="Fahrkarte"))
            self.assertIn("Reisen",str(result))
            self.assertIn("Reisen",str(await app.call_tool("get_context",dict(query="Fahrkarte"))))
        asyncio.run(run())
