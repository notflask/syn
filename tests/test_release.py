from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cryptography.fernet import Fernet, InvalidToken
from syn.backup import snapshot, restore_snapshot
from syn.core import Store, ArchiveEnvelope, SynError
from syn.documents import extract, inside, descendants, FOLDER
from syn.drive import Sync
from syn.revisions import change, status


class Release(unittest.TestCase):
    def test_existing_database(self):
        import sqlite3
        from syn.core import SQL
        db=sqlite3.connect(self.root/"legacy")
        for name in ("001_initial.sql","002_dashboard.sql"):
            db.executescript((SQL/name).read_text())
        db.executescript("""INSERT INTO spaces(id,name) VALUES ('s','s');
            INSERT INTO grants VALUES('a','s','reader');
            INSERT INTO items(id,space,kind,origin,rev,state,title,created_at,updated_at)
            VALUES('old','s','note','syn',1,'live','Projekt Nord',1,1);
            INSERT INTO chunks(item,rev,seq,body) VALUES('old',1,0,'Person: Eva Klein');""")
        db.close()
        migrated=Store(self.root/"legacy",self.archive)
        self.assertEqual(migrated.by_entity("a","s","person","Eva Klein")[0]["id"],"old")

    def test_lease_recovery(self):
        from unittest.mock import Mock
        remote=Mock()
        with self.store.connection(True) as db:
            db.execute("UPDATE jobs SET status='leased',lease_id='expired',lease_until=1")
        remote.publish.side_effect=TimeoutError()
        sync=Sync(self.store)
        self.assertTrue(sync.publish(remote,"folder"))
        with self.store.connection(True) as db:
            db.execute("UPDATE jobs SET due=0")
        remote.publish.side_effect=None
        self.assertFalse(sync.publish(remote,"folder"))
        self.assertEqual(status(self.store,"owner","s","a")["status"],"done")
        self.assertEqual(remote.publish.call_args_list[0],remote.publish.call_args_list[1])

    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.archive=ArchiveEnvelope(Fernet.generate_key())
        self.store=self.open("test")
        self.item=self.store.remember("owner","s","a","note","Projekt Alpha","Person: Max Muster\nCache: 1 GB","Test")["id"]

    def open(self,name):
        store=Store(self.root/name,self.archive)
        store.create_space("s","Projekt")
        store.grant("owner","s","owner")
        store.grant("writer","s","writer")
        return store

    def test_revision_and_restore(self):
        data={"title":"Projekt Beta","source":"Test","body":"Cache: 2 GB"}
        self.assertEqual(len(self.store.by_entity("owner","s","person","Max Muster")),1)
        for _ in range(2):
            self.assertEqual(change(self.store,"writer","s",self.item,1,"b",data)["rev"],2)
        with self.assertRaises(SynError):
            change(self.store,"writer","s",self.item,1,"c",data)
        self.assertFalse(self.store.by_entity("owner","s","project","Alpha"))
        self.assertEqual(len(self.store.by_entity("owner","s","project","Beta")),1)
        with self.assertRaises(SynError):
            change(self.store,"writer","s",self.item,2,"d")
        archive={}
        class Remote:
            def files(self,q):
                return [{"name":key} for key in archive]
            def content(self,meta):
                return archive[meta["name"]]
            def publish(self,name,payload,folder):
                archive[name]=payload
        drive=Remote()
        sync=Sync(self.store)
        sync.publish(drive,"folder")
        target=self.open("restored")
        self.assertEqual(Sync(target).import_records(drive,"folder"),1)
        self.assertEqual(target.recall("owner","s","Beta")[0]["rev"],2)
        change(self.store,"owner","s",self.item,2,"d")
        self.assertEqual(status(self.store,"owner","s","d")["status"],"approval_required")
        self.assertTrue(self.store.recall("owner","s","Beta"))
        change(self.store,"owner","s",self.item,2,"d",approve=True)
        self.assertFalse(self.store.recall("owner","s","Beta"))
        with self.store.connection() as db:
            archive[f"syn-{self.item}-3.bin"]=db.execute("SELECT payload FROM jobs WHERE rev=3").fetchone()[0]
        self.assertEqual(Sync(target).import_records(drive,"folder"),1)
        self.assertFalse(target.recall("owner","s","Beta"))
        self.assertEqual(Sync(target).import_records(drive,"folder"),0)

    def test_backup(self):
        for _ in range(8):
            snapshot(self.store,True)
        files=sorted((self.root/"backups").glob("*.bak"))
        self.assertEqual(len(files),7)
        target=self.root/"copy"
        restore_snapshot(self.archive.cipher,files[-1],target)
        self.assertEqual(Store(target,self.archive).recall("writer","s","Alpha")[0]["id"],self.item)
        with self.assertRaises(FileExistsError):
            restore_snapshot(self.archive.cipher,files[-1],target)
        files[-1].write_bytes(files[-1].read_bytes()[:-50])
        with self.assertRaises(InvalidToken):
            restore_snapshot(self.archive.cipher,files[-1],self.root/"bad")

    def test_office(self):
        from docx import Document
        from openpyxl import Workbook
        from pptx import Presentation
        from reportlab.pdfgen.canvas import Canvas
        for ext in ("pdf","docx","xlsx","pptx"):
            data=BytesIO()
            if ext=="pdf":
                pdf=Canvas(data)
                pdf.drawString(10,100,"SYNtest")
                pdf.save()
            elif ext=="docx":
                doc=Document()
                doc.add_paragraph("SYNtest")
                doc.save(data)
            elif ext=="xlsx":
                book=Workbook()
                book.active["A1"]="SYNtest"
                book.save(data)
            else:
                deck=Presentation()
                deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text="SYNtest"
                deck.save(data)
            self.assertIn("SYNtest",extract({"mimeType":"test","name":"x."+ext},data.getvalue()))

    def test_subfolders(self):
        child=dict(id="child",mimeType=FOLDER,parents=["root"])
        file=dict(id="x",name="x.pdf",mimeType="application/pdf",parents=["child"])
        class Tree:
            def files(self,q):
                return [child,dict(id="archive",mimeType=FOLDER)] if "'root'" in q else [file]
            def metadata(self,key):
                return child
        self.assertEqual(list(descendants(Tree(),"root","archive")),[file])
        self.assertTrue(inside(Tree(),file,"root","archive"))
        child["trashed"]=True
        self.assertFalse(inside(Tree(),file,"root","archive"))

    def test_units_and_negation(self):
        from syn.knowledge import conflicts
        def compare(a,b):
            return conflicts([dict(id=i,summary=t,entities=[]) for i,t in enumerate([a,b])])
        self.assertFalse(compare("Cache: 1 GiB","Der Cache beträgt 1024 MiB"))
        self.assertTrue(compare("Backup ist aktiv","Backup: deaktiviert"))
        self.assertTrue(compare("Hosting kostet 8 Euro","Hosting: 10 EUR"))
