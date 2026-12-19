import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from cryptography.fernet import Fernet
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from syn.core import ArchiveEnvelope, Store, SynError, SQL


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "syn.db"
        self.key = Fernet.generate_key()
        self.archive = ArchiveEnvelope(self.key)
        self.store = Store(self.path, self.archive)
        self.store.create_space("project", "Projekt")
        self.store.grant("a", "project", "writer")
        self.store.grant("b", "project", "reader")

    def save(self, body="Preis für den Server"):
        return self.store.remember("a","project","req","decision","Kosten",body,"Testquelle")

    def test_persistence_and_envelope(self):
        result = self.save()
        self.assertEqual(result["archive_status"], "pending")
        self.assertEqual(self.save(),result)
        with self.assertRaises(SynError):
            self.save("anderer Inhalt")
        restarted = Store(self.path,self.archive)
        hits = restarted.recall("b","project","Kosten")
        self.assertEqual(len(hits),1)
        hit = hits[0]
        self.assertEqual(restarted.read("b","project",hit["id"],hit["rev"],hit["locator"])["body"],"Preis für den Server")
        with restarted.connection() as db:
            payload = db.execute("SELECT payload FROM jobs").fetchone()[0]
            self.assertNotIn(b"Preis",payload)
            self.assertIn(b"Preis",Fernet(self.key).decrypt(payload))
            self.assertEqual(db.execute("SELECT count(*) FROM jobs").fetchone()[0],1)

    def test_access_and_revocation(self):
        result = self.save()
        for principal in ("b","c"):
            with self.assertRaises(SynError):
                self.store.remember(principal,"project","x","note","Titel","Text","Quelle")
        with self.assertRaises(SynError):
            self.store.recall("c","project","Kosten")
        with self.assertRaises(SynError):
            self.store.read("c","project",result["id"],1,"chars:0-20")
        with self.store.connection(True) as db:
            db.execute("DELETE FROM grants WHERE principal='b'")
        with self.assertRaises(SynError):
            self.store.recall("b","project","Kosten")

    def test_unicode_and_query_syntax(self):
        self.save("Änderung für München")
        self.assertTrue(self.store.recall("b","project",'") OR Änderung * ('))
        self.assertEqual(self.store.recall("b","project",'***'), [])
        self.assertTrue(self.store.recall("b","project","Munchen"))
        with self.assertRaises(SynError):
            self.store.recall("b","project","x",51)

    def test_atomic_failure(self):
        with self.store.connection(True) as db:
            db.execute("CREATE TRIGGER fail_job BEFORE INSERT ON jobs BEGIN SELECT RAISE(ABORT,'test'); END")
        with self.assertRaises(Exception):
            self.save()
        with self.store.connection() as db:
            for table in ("items","chunks","search","jobs","requests"):
                self.assertEqual(db.execute("SELECT count(*) FROM "+table).fetchone()[0],0)

    def test_sql_copies(self):
        for name in ("001_initial.sql","002_dashboard.sql","003_memory.sql","004_v1.sql","recall.sql"):
            original = Path(__file__).resolve().parents[1]/"db"/name
            self.assertEqual(original.read_bytes(),(SQL/name).read_bytes())

    def test_stdio_three_clients(self):
        async def call(principal, tool, args):
            env = dict(os.environ,SYN_PRINCIPAL=principal,SYN_ARCHIVE_KEY=self.key.decode(),
                       PYTHONPATH=str(Path(__file__).resolve().parents[1]/"src"))
            params = StdioServerParameters(command=sys.executable,
                args=["-m","syn.cli","--db",str(self.path),"serve"],env=env)
            async with stdio_client(params) as (read,write):
                async with ClientSession(read,write) as session:
                    await session.initialize()
                    tools = await session.list_tools()
                    self.assertEqual({t.name for t in tools.tools},{"create_space","search_all","list_spaces","remember","recall","read","get_context","status","update_memory","forget","save_conversation","find_entity"})
                    return await session.call_tool(tool,args)

        async def scenario():
            saved = await call("a","remember",dict(space="project",request_id="mcp1",
                kind="decision",title="Beschluss",body="Gemeinsames Gedächtnis",source="Test"))
            self.assertFalse(saved.isError)
            hits = await call("b","recall",dict(space="project",query="Gedächtnis"))
            self.assertFalse(hits.isError)
            data = hits.structuredContent
            hit = data["result"][0]
            self.assertEqual(hit["source"],"Test")
            passage = await call("b","read",dict(space="project",id=hit["id"],rev=hit["rev"],locator=hit["locator"]))
            self.assertFalse(passage.isError)
            self.assertIn("Gemeinsames Gedächtnis",str(passage.content))
            denied = await call("c","recall",dict(space="project",query="Gedächtnis"))
            self.assertTrue(denied.isError)
            self.assertNotIn("Beschluss",str(denied.content))
        async def bounded_scenario():
            await asyncio.wait_for(scenario(), timeout=45)
        asyncio.run(bounded_scenario())
