import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from cryptography.fernet import Fernet
from syn.core import Store, ArchiveEnvelope, SynError
from syn.drive import Sync, setting

class FakeDrive:
    def __init__(self):
        self.meta={"id":"file1","name":"test.md","version":"1","mimeType":"text/markdown","parents":["folder"]}
        self.text=b"Berlin shared"
        self.present=True
        self.archive={}
        self.downloads=0
    def files(self, query):
        return [self.meta] if self.present else []
    def content(self, meta):
        self.downloads+=1
        return self.text
    def metadata(self, file_id):
        return self.meta
    def publish(self,name,payload,folder):
        self.archive[name]=payload

class DriveTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store=Store(Path(tmp.name)/"test.db",ArchiveEnvelope(Fernet.generate_key()))
        self.store.create_space("project","Project")
        self.store.grant("a","project","writer")
        with self.store.connection(True) as db:
            db.execute("UPDATE spaces SET drive_folder='folder'")
        self.sync=Sync(self.store)
        self.drive=FakeDrive()
        self.options={"archive":"archive","source":"folder","space":"project"}

    def test_publish_index_and_removal(self):
        result=self.store.remember("a","project","r","note","title","body","test")
        self.sync.publish(self.drive,"archive")
        self.assertEqual(len(self.drive.archive),1)
        self.assertEqual(self.store.remember("a","project","r","note","title","body","test")["archive_status"],"confirmed")
        self.sync.publish(self.drive,"archive")
        self.sync.index(self.drive,self.options)
        self.assertEqual(self.store.recall("a","project","Berlin"),[])
        self.store.drive_verify=lambda row,folder: self.drive.present and folder=="folder"
        hit=self.store.recall("a","project","Berlin")[0]
        self.assertEqual(self.store.read("a","project",hit["id"],1,hit["locator"])["body"],"Berlin shared")
        self.sync.index(self.drive,self.options)
        self.assertEqual(self.drive.downloads,1)
        self.drive.present=False
        self.assertEqual(self.store.recall("a","project","Berlin"),[])
        self.sync.index(self.drive,self.options)
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT state FROM items WHERE origin='drive'").fetchone()[0],"blocked")

    def test_cache(self):
        with patch("syn.drive.shutil.disk_usage") as disk:
            disk.return_value.free=10*1024**3
            self.sync.cache.get(self.drive,self.drive.meta)
            self.sync.cache.get(self.drive,self.drive.meta)
            self.assertEqual(self.drive.downloads,1)
            self.assertEqual(self.sync.cache.stats()["files"],1)
            setting(self.store,"cache_limit",{"mib":0})
            self.sync.cache.trim()
            self.assertEqual(self.sync.cache.stats()["files"],0)
            self.sync.cache.get(self.drive,self.drive.meta)
            self.assertEqual(self.drive.downloads,2)
            self.assertEqual(self.sync.cache.stats()["files"],0)

    def test_restore(self):
        result=self.store.remember("a","project","r","note","title","restored text","test")
        self.sync.publish(self.drive,"archive")
        target=Store(self.store.path.parent/"target.db",self.store.archive)
        target.create_space("project","Project")
        target.grant("a","project","reader")
        setting(target,"google",{"test":True})
        setting(target,"drive_sync",self.options)
        archive=self.drive.archive
        self.drive.files=lambda query:[{"name":name} for name in archive]
        self.drive.content=lambda meta:archive[meta["name"]]
        with patch("syn.drive.Drive",return_value=self.drive):
            sync=Sync(target)
            self.assertEqual(sync.restore(),1)
            self.assertEqual(sync.restore(),0)
        hit=target.recall("a","project","restored")[0]
        self.assertEqual(hit["id"],result["id"])
