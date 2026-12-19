import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs,urlsplit
import httpx
from starlette.testclient import TestClient
from syn.dashboard import application,setup,open_store

class Dashboard(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home=Path(tmp.name)
        self.origin="http://127.0.0.1:8765"
        self.secret=setup(home,"admin",self.origin)
        self.assertEqual(len(self.secret),24)
        self.store=open_store(home)
        self.client=TestClient(application(self.store),base_url=self.origin)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__,None,None,None)
        self.assertEqual(self.client.get("/api/state").status_code,401)
        self.post("login",login="admin",password=self.secret)

    def post(self,path,**data):
        result=self.client.post("/api/"+path,json=data,headers={"Origin":self.origin})
        self.assertEqual(result.status_code,200,result.text)
        return result.json()

    def state(self):
        return self.client.get("/api/state").json()

    def test_tokens(self):
        self.assertEqual(self.client.post("/api/logout",json={}).status_code,403)
        token=self.post("client",action="create",label="Claude",space="project",role="writer")["token"]
        def rpc(key,tool,args):
            return self.client.post("/mcp",headers={"Authorization":"Bearer "+key,
                "Accept":"application/json, text/event-stream"},json={"jsonrpc":"2.0","id":1,
                "method":"tools/call","params":{"name":tool,"arguments":args}})
        result=rpc(token,"remember",dict(space="project",request_id="r",kind="document",title="Test",body="Berlin",source="Test"))
        self.assertFalse(result.json()["result"]["isError"],result.text)
        principal=self.state()["clients"][0]["principal"]
        new=self.post("client",action="rotate",principal=principal)["token"]
        self.assertEqual(rpc(token,"recall",{}).status_code,401)
        hit=rpc(new,"recall",dict(space="project",query="Berlin")).json()["result"]["structuredContent"]["result"][0]
        self.assertFalse(rpc(new,"read",dict(space="project",id=hit["id"],rev=1,locator=hit["locator"])).json()["result"]["isError"])
        self.assertEqual(self.state()["stats"]["reads"],1)
        self.assertEqual(sum(row["total"] for row in self.state()["usage"]),2)
        self.assertEqual(self.state()["spaces"][0]["total"],1)
        stale=self.client.post("/api/item-delete",json={"id":hit["id"],"rev":0},headers={"Origin":self.origin})
        self.assertGreaterEqual(stale.status_code,400)
        self.assertEqual(self.state()["stats"]["total"],1)
        self.assertEqual(self.state()["events"][0]["actor"],"Claude")
        self.post("client",action="revoke",principal=principal)
        self.assertEqual(rpc(new,"read",{}).status_code,401)
        self.post("password",old=self.secret,new="synthetic-new-password")
        self.assertEqual(self.client.get("/api/state").status_code,401)
        self.post("login",login="admin",password="synthetic-new-password")

    def test_owner_lifecycle(self):
        key=self.post("client",action="create",label="Owner",space="project",role="owner")["token"]
        def call(tool,**args):
            res=self.client.post("/mcp",headers={"Authorization":"Bearer "+key,
                "Accept":"application/json, text/event-stream"},json={"jsonrpc":"2.0","id":1,
                "method":"tools/call","params":{"name":tool,"arguments":dict(space="project",**args)}})
            self.assertFalse(res.json()["result"]["isError"],res.text)
        call("save_conversation",request_id="a",title="Projekt Nord",transcript="Person: Anna Test",source="Test")
        call("find_entity",kind="person",name="Anna Test")
        item=self.store.by_entity(self.state()["clients"][0]["principal"],"project","person","Anna Test")[0]["id"]
        call("update_memory",id=item,request_id="b",expected_rev=1,title="Nord",body="Neu",source="Test")
        call("forget",id=item,request_id="c",expected_rev=2)
        call("status",request_id="c")
        approval=self.state()["approvals"][0]
        self.post("approval",principal=approval["principal"],request_id="c",approve=True)
        self.assertEqual(self.state()["stats"]["total"],0)
        self.post("backup")
        self.assertEqual(self.client.get("/api/backup-file").status_code,200)

    def test_google(self):
        url=self.post("google",client_id="test",client_secret="test")["url"]
        state=parse_qs(urlsplit(url).query)["state"][0]
        def resp(data):
            return httpx.Response(200,json=data,request=httpx.Request("GET","https://example.org"))
        with patch.object(httpx.AsyncClient,"post",side_effect=[resp({"refresh_token":"fake"}),resp({"access_token":"fake"}),resp({})]), patch.object(httpx.AsyncClient,"get",side_effect=[resp({"nextPageToken":"next","files":[{"name":"a"}]}),resp({"files":[{"name":"b"}]})]):
            self.client.get("/google/callback",params={"state":state,"code":"test"})
            self.assertTrue(self.state()["connected"])
            self.post("refresh")
            self.assertEqual(self.state()["drive"]["count"],2)
            self.post("disconnect")
            self.assertFalse(self.state()["connected"])
