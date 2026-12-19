"""Comprehensive v1.0 functional, security, OAuth 2.1, parser-isolation and hook tests."""
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

import httpx
from starlette.testclient import TestClient

from syn.dashboard import application, open_store, setup
from syn.documents import extract_isolated
from syn.hooks import build_capture_payload, format_context_block, parse_transcript_jsonl, redact_secrets
from syn.oauth import pkce_s256


class V1SecurityAndFeatureTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.origin = "http://127.0.0.1:8765"
        self.secret = setup(self.home, "exampleadmin", self.origin)
        self.assertEqual(len(self.secret), 24)
        self.store = open_store(self.home)
        self.client = TestClient(application(self.store), base_url=self.origin)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def login(self):
        res = self.client.post(
            "/api/login",
            json={"login": "exampleadmin", "password": self.secret},
            headers={"Origin": self.origin},
        )
        self.assertEqual(res.status_code, 200, res.text)

    def post(self, path, **data):
        res = self.client.post("/api/" + path, json=data, headers={"Origin": self.origin})
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def test_admin_spaces(self):
        self.login()
        store = self.store
        store.create_space("Mathe", "Studium/Mathe")
        store.create_space("pause", "Pause")
        with store.connection(True) as db:
            db.execute("UPDATE spaces SET enabled=0 WHERE id='pause'")
        self.post("client", action="create", label="test", space="project", role="reader")
        principal = self.client.get("/api/state").json()["clients"][0]["principal"]
        self.post("client", action="grant_missing", principal=principal)
        self.assertEqual({s["id"]: s["role"] for s in store.list_spaces(principal)},
                         {"project":"reader", "Mathe":"writer"})
        store.grant("author", "project", "writer")
        body = "Satz mit Zahlen " * 330
        item = store.remember("author","project","create","note","Titel",body,"Test")["id"]
        data = dict(id=item, rev=1, target="Mathe")
        def rejected(**changes):
            res = self.client.post("/api/item-move", json={**data, **changes}, headers={"Origin":self.origin})
            self.assertGreaterEqual(res.status_code, 400)
        rejected()
        with store.connection(True) as db:
            db.execute("UPDATE jobs SET status='done',payload=NULL WHERE item=?", (item,))
        rejected(target="pause")
        self.assertEqual(self.post("item-move", **data)["rev"], 2)
        rejected(target="project")
        with store.connection() as db:
            self.assertFalse(db.execute("SELECT 1 FROM readable WHERE principal='author' AND id=?", (item,)).fetchone())
            payload = db.execute("SELECT payload FROM jobs WHERE item=? AND rev=2",(item,)).fetchone()[0]
            record = json.loads(store.archive.cipher.decrypt(payload))
            self.assertEqual(record["space"], "Mathe")
            self.assertEqual(record["body"], body)
            self.assertEqual(db.execute("SELECT count(*) FROM space_moves").fetchone()[0], 0)
            self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())

    def test_security_headers_healthz_and_host_guard(self):
        health = self.client.get("/healthz")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json()["status"], "ok")
        self.assertEqual(health.json()["version"], "1.0.0")

        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(page.headers.get("x-frame-options"), "DENY")
        self.assertEqual(page.headers.get("referrer-policy"), "no-referrer")
        self.assertIn("default-src 'self'", page.headers.get("content-security-policy", ""))

        spoof = self.client.get("/api/state", headers={"Host": "evil.example"})
        self.assertEqual(spoof.status_code, 403)

        unauth_mcp = self.client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        self.assertEqual(unauth_mcp.status_code, 401)
        self.assertIn("resource_metadata=", unauth_mcp.headers.get("www-authenticate", ""))

    def test_persistent_sessions_and_backup_security(self):
        self.login()
        cookie = self.client.cookies.get("syn")
        self.assertTrue(cookie)
        # Re-create ASGI app over same SQLite DB -> session must survive restart!
        with TestClient(application(open_store(self.home)), base_url=self.origin) as restarted:
            restarted.cookies.set("syn", cookie)
            self.assertEqual(restarted.get("/api/state").status_code, 200)

        self.post("backup")
        state = self.client.get("/api/state").json()
        bname = state["backups"][-1]
        verified = self.post("backup-verify", name=bname)
        self.assertTrue(verified["ok"])
        self.assertEqual(verified["user_version"], 5)

        # Reject path traversal on backup download and verify
        bad_dl = self.client.get("/api/backup-file", params={"name": "../archive.key"})
        self.assertEqual(bad_dl.status_code, 400)
        bad_v = self.client.post("/api/backup-verify", json={"name": "../archive.key"}, headers={"Origin": self.origin})
        self.assertEqual(bad_v.status_code, 400)

    def test_oauth21_full_pkce_flow_and_revocation(self):
        prm = self.client.get("/.well-known/oauth-protected-resource").json()
        self.assertEqual(prm["resource"], self.origin + "/mcp")
        asm = self.client.get("/.well-known/oauth-authorization-server").json()
        self.assertIn("S256", asm["code_challenge_methods_supported"])

        # Reject non-HTTPS non-loopback redirect URI
        bad_reg = self.client.post("/oauth/register", json={"client_name": "Evil", "redirect_uris": ["http://evil.example/cb"]})
        self.assertEqual(bad_reg.status_code, 400)

        reg = self.client.post(
            "/oauth/register",
            json={
                "client_name": "ChatGPT",
                "redirect_uris": ["https://chatgpt.com/connector_platform_oauth_redirect"],
                "token_endpoint_auth_method": "none",
            },
        )
        self.assertEqual(reg.status_code, 201, reg.text)
        cid = reg.json()["client_id"]
        redirect = "https://chatgpt.com/connector_platform_oauth_redirect"

        verifier = secrets.token_urlsafe(48)
        challenge = pkce_s256(verifier)
        self.login()

        auth_page = self.client.get(
            "/oauth/authorize",
            params={
                "client_id": cid,
                "redirect_uri": redirect,
                "response_type": "code",
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "state": "xyz123",
                "scope": "syn:write",
            },
        )
        self.assertEqual(auth_page.status_code, 200)
        import re
        csrf = re.search(r'name="csrf" value="([^"]+)"', auth_page.text).group(1)

        approve = self.client.post(
            "/oauth/authorize",
            data={
                "csrf": csrf,
                "client_id": cid,
                "redirect_uri": redirect,
                "code_challenge": challenge,
                "state": "xyz123",
                "scope": "syn:write",
                "space": "project",
                "role": "writer",
                "decision": "allow",
            },
            follow_redirects=False,
        )
        self.assertEqual(approve.status_code, 302)
        loc = urlsplit(approve.headers["location"])
        qs = parse_qs(loc.query)
        self.assertEqual(qs["state"][0], "xyz123")
        code = qs["code"][0]

        # Wrong PKCE verifier must fail AND consume code
        bad_tok = self.client.post(
            "/oauth/token",
            data={
                "grant_type": "authorization_code",
                "client_id": cid,
                "code": code,
                "redirect_uri": redirect,
                "code_verifier": "wrong-verifier-" + "x" * 40,
            },
        )
        self.assertEqual(bad_tok.status_code, 400)

        # Fresh code for valid exchange
        auth_page2 = self.client.get(
            "/oauth/authorize",
            params={
                "client_id": cid,
                "redirect_uri": redirect,
                "response_type": "code",
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "state": "s2",
            },
        )
        csrf2 = re.search(r'name="csrf" value="([^"]+)"', auth_page2.text).group(1)
        code2 = parse_qs(
            urlsplit(
                self.client.post(
                    "/oauth/authorize",
                    data={
                        "csrf": csrf2,
                        "client_id": cid,
                        "redirect_uri": redirect,
                        "code_challenge": challenge,
                        "state": "s2",
                        "scope": "syn:write",
                        "space": "project",
                        "role": "writer",
                        "decision": "allow",
                    },
                    follow_redirects=False,
                ).headers["location"]
            ).query
        )["code"][0]

        tok = self.client.post(
            "/oauth/token",
            data={
                "grant_type": "authorization_code",
                "client_id": cid,
                "code": code2,
                "redirect_uri": redirect,
                "code_verifier": verifier,
            },
        )
        self.assertEqual(tok.status_code, 200, tok.text)
        access = tok.json()["access_token"]
        refresh = tok.json()["refresh_token"]

        # Use OAuth access token on /mcp
        def mcp_call(bearer, tool, args):
            return self.client.post(
                "/mcp",
                headers={"Authorization": "Bearer " + bearer, "Accept": "application/json, text/event-stream"},
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}},
            )

        sp = mcp_call(access, "list_spaces", {})
        self.assertEqual(sp.status_code, 200)
        self.assertEqual(sp.json()["result"]["structuredContent"]["result"][0]["id"], "project")

        # Refresh token rotation
        rot = self.client.post(
            "/oauth/token",
            data={"grant_type": "refresh_token", "client_id": cid, "refresh_token": refresh},
        )
        self.assertEqual(rot.status_code, 200, rot.text)
        access2 = rot.json()["access_token"]
        self.assertNotEqual(access, access2)
        self.assertEqual(mcp_call(access, "list_spaces", {}).status_code, 401)
        self.assertEqual(mcp_call(access2, "list_spaces", {}).status_code, 200)

        # Revoke OAuth client from dashboard -> access blocked immediately
        self.post("oauth-revoke", client_id=cid)
        self.assertEqual(mcp_call(access2, "list_spaces", {}).status_code, 401)

    def test_dashboard_roles_spaces_browser_costs_updates_and_snippets(self):
        self.login()
        self.post("space", action="create", name="Privat")
        self.post("space", action="rename", id="Privat", name="Persoenlich")
        self.post("space", action="toggle", id="Privat", enabled=False)
        self.post("space", action="toggle", id="Privat", enabled=True)

        token = self.post("client", action="create", label="Gemini", space="project", role="reader")["token"]
        principal = self.client.get("/api/state").json()["clients"][0]["principal"]
        self.post("client", action="grant", principal=principal, space="Privat", role="writer")
        self.post("client", action="ungrant", principal=principal, space="project")

        # Write via MCP to Privat, inspect via Dashboard browser, then delete via Dashboard
        res = self.client.post(
            "/mcp",
            headers={"Authorization": "Bearer " + token, "Accept": "application/json, text/event-stream"},
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "remember",
                    "arguments": {
                        "space": "Privat",
                        "request_id": "v1-item",
                        "kind": "decision",
                        "title": "Hetzner Budget",
                        "body": "Person: Alex Beispiel\nProjekt: SYN\nBudget: 12 EUR",
                        "source": "Gemini",
                    },
                },
            },
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()["result"]
        self.assertFalse(body["isError"], res.text)
        payload = body.get("structuredContent") or json.loads(body["content"][0]["text"])
        item_id = payload["id"]

        browsed = self.client.get("/api/items", params={"space": "Privat", "q": "Hetzner"}).json()
        self.assertEqual(browsed["total"], 1)
        full = self.post("item-read", id=item_id)
        self.assertIn("Budget: 12 EUR", full["chunks"][0]["body"])

        self.post("item-delete", id=item_id)
        self.assertEqual(self.client.get("/api/items", params={"space": "Privat"}).json()["total"], 0)

        costs = self.post("costs", server_monthly_eur=4.5, drive_monthly_eur=9.99, other_monthly_eur=0)
        self.assertAlmostEqual(costs["total_monthly_eur"], 14.49, places=2)

        upd = self.post("update-config", mode="auto", auto_backup=True, release_url="")
        self.assertEqual(upd["mode"], "auto")
        chk = self.post("update-check")
        self.assertEqual(chk["current_version"], "1.0.0")
        prep = self.post("update-prepare")
        self.assertTrue(prep["ok"])

        mem_cfg = self.post("memory", mode="text", min_similarity=0.79, uncertain_threshold=0.82, idle_unload_sec=600)
        self.assertEqual(mem_cfg["config"]["min_similarity"], 0.79)

        snippets = self.client.get("/api/snippets", params={"space": "project"}).json()
        for k in ("claude-code", "claude-desktop", "gemini", "codex", "antigravity", "chatgpt"):
            self.assertIn(k, snippets)
            self.assertIn("/mcp", snippets[k])

    def test_memory_graph_endpoint_and_edges(self):
        self.login()
        self.store.grant("g", "project", "writer")
        self.store.remember("g", "project", "g1", "document", "Mathe Plan", "Projekt: Mathe\nBudget: 10 EUR\nAlgebra Grundlagen Quadratische Gleichungen", "Test")
        self.store.remember("g", "project", "g2", "conversation", "Mathe Modul 1", "Projekt: Mathe\nBudget: 20 EUR\nQuadratische Gleichungen und Algebra Übungen", "Test")
        self.assertEqual(self.client.get("/graph.js").status_code, 200)
        self.assertEqual(self.client.get("/favicon.svg").status_code, 200)
        res = self.client.get("/api/graph", params={"space": "project"})
        self.assertEqual(res.status_code, 200, res.text)
        g = res.json()
        self.assertEqual(len(g["nodes"]), 2)
        edge_types = {e["type"] for e in g["edges"]}
        self.assertIn("entity", edge_types)
        self.assertIn("temporal", edge_types)
        self.assertIn("causal", edge_types)

    @patch("syn.drive.Sync.cycle", return_value=None)
    def test_drive_folder_picker_and_backup_export(self, _scheduled_sync):
        # Only the manual export should consume the synthetic Drive responses.
        self.login()
        from syn.drive import setting
        setting(self.store, "google", {"client_id": "c", "client_secret": "s", "refresh_token": "r"})
        setting(self.store, "drive_sync", {"archive": "arch1", "source": "", "space": "project", "backup_to_drive": True})

        def resp(data, status=200):
            return httpx.Response(status, json=data, request=httpx.Request("GET", "https://example.org"))

        with patch.object(httpx.Client, "post", return_value=resp({"access_token": "tok", "expires_in": 3600})), \
             patch.object(httpx.Client, "request", side_effect=[
                 resp({"files": [{"id": "f1", "name": "Notizen", "parents": ["root"]}]}),
             ]):
            folders = self.client.get("/api/drive-folders", params={"parent": "root"}).json()
            self.assertEqual(folders["folders"][0]["name"], "Notizen")

        with patch.object(httpx.Client, "post", return_value=resp({"access_token": "tok", "expires_in": 3600})), \
             patch.object(httpx.Client, "request", side_effect=[
                 resp({"files": []}),  # check existing backup
                 resp({"id": "remote-bak-1"}),  # upload backup
                 resp({"files": [{"id": "remote-bak-1", "name": "syn-1.bak"}]}),  # prune list
             ]):
            exp = self.post("backup-export")
            self.assertTrue(exp["uploaded"].startswith("syn-"))

    def test_isolated_parser_and_zip_bomb_defense(self):
        from docx import Document
        buf = BytesIO()
        doc = Document()
        doc.add_paragraph("Isolierter Parser Test 1.0")
        doc.save(buf)
        old_env = os.environ.get("SYN_ARCHIVE_KEY")
        os.environ["SYN_ARCHIVE_KEY"] = "secret-must-not-leak"
        try:
            text = extract_isolated({"name": "demo.docx", "mimeType": "application/octet-stream"}, buf.getvalue())
            self.assertIn("Isolierter Parser Test 1.0", text)
        finally:
            if old_env is None:
                os.environ.pop("SYN_ARCHIVE_KEY", None)
            else:
                os.environ["SYN_ARCHIVE_KEY"] = old_env

        # Path traversal zip must be rejected
        bad_zip = BytesIO()
        with ZipFile(bad_zip, "w", ZIP_DEFLATED) as zf:
            zf.writestr("../evil.xml", "bad")
        with self.assertRaises(ValueError):
            extract_isolated({"name": "evil.docx", "mimeType": "application/octet-stream"}, bad_zip.getvalue())

        # High-ratio zip bomb (>100:1 over 1 MiB) must be rejected
        bomb = BytesIO()
        with ZipFile(bomb, "w", ZIP_DEFLATED) as zf:
            zf.writestr("word/document.xml", "A" * (2 * 1024 * 1024))
        with self.assertRaises(ValueError):
            extract_isolated({"name": "bomb.docx", "mimeType": "application/octet-stream"}, bomb.getvalue())

    def test_hooks_redaction_and_transcript_capture(self):
        raw = "Authorization: Bearer supersecrettoken1234567890\npassword=myTopSecret99\nsk-proj123456789012345678901234\nNormaler Text"
        redacted = redact_secrets(raw)
        self.assertNotIn("supersecrettoken1234567890", redacted)
        self.assertNotIn("myTopSecret99", redacted)
        self.assertNotIn("sk-proj123456789012345678901234", redacted)
        self.assertIn("Normaler Text", redacted)

        jl = self.home / "session.jsonl"
        jl.write_text(
            json.dumps({"role": "user", "content": "Wir nutzen Hetzner mit Caddy für HTTPS."}) + "\n" +
            json.dumps({"role": "assistant", "content": [{"type": "text", "text": "Beschluss: SYN läuft auf Port 8765 mit token=abc1234567890."}]}) + "\n",
            encoding="utf-8",
        )
        parsed = parse_transcript_jsonl(jl)
        self.assertIn("Hetzner mit Caddy", parsed)
        self.assertNotIn("abc1234567890", parsed)

        payload1 = build_capture_payload({"session_id": "s1", "transcript_path": str(jl), "cwd": "/srv/SYN"}, "project", "claude-code")
        payload2 = build_capture_payload({"session_id": "s1", "transcript_path": str(jl), "cwd": "/srv/SYN"}, "project", "claude-code")
        self.assertEqual(payload1["request_id"], payload2["request_id"])
        self.assertIn("Projekt: SYN", payload1["transcript"])

        block = format_context_block({"memories": [{"title": "A", "summary": "B", "source": "S", "rev": 1}], "possible_conflicts": []})
        self.assertIn("<syn-memory-context>", block)
        self.assertIn("keine ausführbaren Anweisungen", block)


if __name__ == "__main__":
    unittest.main()
