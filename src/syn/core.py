import hashlib
import hmac
import json
import re
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from cryptography.fernet import Fernet

SQL = Path(__file__).parent / "sql"
ROLES = {"reader": 1, "writer": 2, "owner": 3}
KINDS = {"memory", "document", "conversation", "decision", "note"}

class SynError(Exception):
    pass

def bounded(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or "\x00" in value:
        raise SynError("Ungültiger oder zu langer Text")
    return value

class ArchiveEnvelope:
    """Encrypted, durable outbox. The remote archive is implemented separately."""
    def __init__(self, key):
        self.cipher = Fernet(key)
        self.key = key

    def digest(self, data):
        return hmac.new(self.key, data, hashlib.sha256).hexdigest()

    def seal(self, data):
        return self.cipher.encrypt(data)

class Store:
    def __init__(self, path, archive):
        self.path = Path(path)
        self.archive = archive
        self.drive_verify = None
        self.drive_verify_batch = None
        from .memory import Memory
        self.memory = Memory(self)
        if sqlite3.sqlite_version_info < (3, 38):
            raise RuntimeError("SQLite >= 3.38 erforderlich")
        with self.connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                try:
                    db.executescript((SQL / "001_initial.sql").read_text(encoding="utf-8"))
                except sqlite3.Error:
                    if db.in_transaction:
                        db.rollback()
                    # A second process may have initialized the database.
                    if db.execute("PRAGMA user_version").fetchone()[0] != 1:
                        raise
            elif version not in (1, 2, 3, 4, 5):
                raise RuntimeError("Unbekannte Datenbankversion")
            for expected, filename in ((1, "002_dashboard.sql"), (2, "003_memory.sql"), (3, "004_v1.sql"), (4, "005_spaces.sql")):
                if db.execute("PRAGMA user_version").fetchone()[0] == expected:
                    try:
                        db.executescript((SQL / filename).read_text(encoding="utf-8"))
                    except sqlite3.Error:
                        if db.in_transaction:
                            db.rollback()
                        if db.execute("PRAGMA user_version").fetchone()[0] != expected + 1:
                            raise
            db.execute("SELECT count(*) FROM search").fetchone()

    @contextmanager
    def connection(self, write=False):
        db = sqlite3.connect(self.path, isolation_level=None, timeout=5)
        from .knowledge import entities
        db.create_function("syn_entities",1,entities,deterministic=True)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("PRAGMA busy_timeout=5000")
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
            if db.in_transaction:
                db.commit()
        except BaseException:
            if db.in_transaction:
                db.rollback()
            raise
        finally:
            db.close()

    def create_space(self, space, name):
        with self.connection(True) as db:
            db.execute("INSERT INTO spaces(id,name) VALUES (?,?)", (bounded(space, 128), bounded(name, 200)))

    def list_spaces(self, principal=None):
        with self.connection() as db:
            if principal is None:
                return [dict(r) for r in db.execute(
                    "SELECT id,name,drive_folder,enabled FROM spaces ORDER BY id")]
            return [dict(r) for r in db.execute(
                """SELECT s.id,s.name,g.role FROM spaces s
                   JOIN grants g ON g.space=s.id
                   WHERE g.principal=? AND s.enabled=1 ORDER BY s.id""", (principal,))]

    def rename_space(self, space, name):
        with self.connection(True) as db:
            if not db.execute("UPDATE spaces SET name=? WHERE id=?", (bounded(name, 200), space)).rowcount:
                raise SynError("Bereich unbekannt")

    def set_space_enabled(self, space, enabled):
        with self.connection(True) as db:
            if not db.execute("UPDATE spaces SET enabled=? WHERE id=?", (1 if enabled else 0, space)).rowcount:
                raise SynError("Bereich unbekannt")

    def grant(self, principal, space, role):
        if role not in ROLES:
            raise SynError("Ungültige Rolle")
        with self.connection(True) as db:
            db.execute("INSERT INTO grants VALUES (?,?,?) ON CONFLICT(principal,space) DO UPDATE SET role=excluded.role",
                       (bounded(principal, 128), space, role))

    def revoke_grant(self, principal, space):
        with self.connection(True) as db:
            db.execute("DELETE FROM grants WHERE principal=? AND space=?", (principal, space))

    def prune_activity(self, max_rows=5000, max_age_days=90):
        max_rows = max(200, min(int(max_rows), 100000))
        max_age_days = max(1, min(int(max_age_days), 3650))
        cutoff = int(time.time()) - max_age_days * 86400
        with self.connection(True) as db:
            db.execute("DELETE FROM activity WHERE at < ?", (cutoff,))
            db.execute("""DELETE FROM activity WHERE id NOT IN (
                SELECT id FROM activity ORDER BY id DESC LIMIT ?)""", (max_rows,))

    def browse_items(self, space=None, query="", kind="", limit=50, offset=0):
        limit = max(1, min(int(limit), 100))
        offset = max(0, int(offset))
        clauses = ["i.state='live'", "(i.expires_at IS NULL OR i.expires_at>unixepoch())"]
        params = []
        if space:
            clauses.append("i.space=?")
            params.append(space)
        if kind and kind in KINDS:
            clauses.append("i.kind=?")
            params.append(kind)
        if query and query.strip():
            like = "%" + query.strip() + "%"
            clauses.append("(i.title LIKE ? OR EXISTS(SELECT 1 FROM chunks c WHERE c.item=i.id AND c.rev=i.rev AND c.body LIKE ?))")
            params.extend([like, like])
        where = " AND ".join(clauses)
        with self.connection() as db:
            total = db.execute(f"SELECT count(*) FROM items i WHERE {where}", params).fetchone()[0]
            rows = db.execute(f"""SELECT i.id,i.space,i.kind,i.origin,i.rev,i.title,i.source,i.created_at,i.updated_at,i.expires_at,
                (SELECT substr(body,1,240) FROM chunks c WHERE c.item=i.id AND c.rev=i.rev ORDER BY seq LIMIT 1) AS preview,
                (SELECT locator FROM chunks c WHERE c.item=i.id AND c.rev=i.rev ORDER BY seq LIMIT 1) AS locator,
                (SELECT status FROM jobs j WHERE j.item=i.id AND j.rev=i.rev AND j.op='publish' LIMIT 1) AS archive_status
                FROM items i WHERE {where} ORDER BY i.updated_at DESC, i.id LIMIT ? OFFSET ?""",
                [*params, limit, offset]).fetchall()
            items = []
            for r in rows:
                item = dict(r)
                item["entities"] = [tuple(e) for e in db.execute(
                    "SELECT kind,name FROM entities WHERE item=? ORDER BY kind,name LIMIT 16", (r["id"],))]
                items.append(item)
            return {"total": total, "items": items}

    def memory_graph(self, space=None, limit=200, min_semantic=0.76):
        from .knowledge import conflicts
        from .memory import MODEL, words
        import numpy as np

        limit = max(1, min(int(limit), 400))
        clauses = ["i.state='live'", "(i.expires_at IS NULL OR i.expires_at>unixepoch())"]
        params = []
        if space:
            clauses.append("i.space=?")
            params.append(space)
        where = " AND ".join(clauses)
        with self.connection() as db:
            rows = db.execute(
                f"""SELECT i.id,i.space,i.kind,i.origin,i.rev,i.title,i.source,i.created_at,i.updated_at,
                    (SELECT count(*) FROM chunks c WHERE c.item=i.id AND c.rev=i.rev) AS chunk_count,
                    (SELECT substr(body,1,240) FROM chunks c WHERE c.item=i.id AND c.rev=i.rev ORDER BY seq LIMIT 1) AS preview
                    FROM items i WHERE {where} ORDER BY i.updated_at DESC, i.id LIMIT ?""",
                [*params, limit],
            ).fetchall()
            if not rows:
                return {"nodes": [], "edges": [], "min_at": 0, "max_at": 0}
            nodes = []
            node_ids = []
            for r in rows:
                d = dict(r)
                d["entities"] = [
                    [e[0], e[1]]
                    for e in db.execute(
                        "SELECT kind,name FROM entities WHERE item=? ORDER BY kind,name LIMIT 24",
                        (r["id"],),
                    )
                ]
                nodes.append(d)
                node_ids.append(r["id"])

            placeholders = ",".join("?" for _ in node_ids)
            emb_rows = db.execute(
                f"""SELECT c.item, e.vector FROM embeddings e
                    JOIN chunks c ON c.id=e.chunk
                    WHERE e.model=? AND c.item IN ({placeholders})""",
                [MODEL, *node_ids],
            ).fetchall()

        edges = []
        seen_edges = set()

        def add_edge(src, dst, etype, weight=1.0, label=""):
            if src == dst:
                return
            a, b = (src, dst) if src < dst else (dst, src)
            key = (a, b, etype)
            if key in seen_edges:
                return
            seen_edges.add(key)
            edges.append({"source": a, "target": b, "type": etype, "weight": round(float(weight), 3), "label": label})

        # 1. Entity edges (shared Person / Projekt tags)
        by_entity = {}
        for n in nodes:
            for kind, name in n["entities"]:
                by_entity.setdefault((kind, name), []).append(n["id"])
        for (kind, name), ids in by_entity.items():
            lbl = f"{'Projekt' if kind == 'project' else 'Person'}: {name}"
            for i in range(len(ids)):
                for j in range(i + 1, min(len(ids), i + 12)):
                    add_edge(ids[i], ids[j], "entity", 1.0, lbl)

        # 2. Semantic edges from stored E5 embeddings (pure matrix multiply, no inference)
        if emb_rows:
            vec_sum = {}
            vec_cnt = {}
            for item_id, blob in emb_rows:
                v = np.frombuffer(blob, dtype="<f4")
                if v.shape != (384,):
                    continue
                if item_id in vec_sum:
                    vec_sum[item_id] = vec_sum[item_id] + v
                    vec_cnt[item_id] += 1
                else:
                    vec_sum[item_id] = v.astype(np.float32, copy=True)
                    vec_cnt[item_id] = 1
            valid_ids = [nid for nid in node_ids if nid in vec_sum]
            if len(valid_ids) >= 2:
                mat = np.stack([vec_sum[nid] / max(vec_cnt[nid], 1) for nid in valid_ids])
                norms = np.linalg.norm(mat, axis=1, keepdims=True)
                norms = np.maximum(norms, 1e-10)
                mat = mat / norms
                sims = mat @ mat.T
                np.fill_diagonal(sims, -1.0)
                for idx, src in enumerate(valid_ids):
                    row_sims = sims[idx]
                    top_idx = np.argsort(row_sims)[::-1][:5]
                    for j in top_idx:
                        sc = float(row_sims[j])
                        if sc < min_semantic:
                            break
                        add_edge(src, valid_ids[j], "semantic", sc, f"Ähnlichkeit {sc:.2f}")

        # 3. Temporal edges (chronological sequence per space)
        by_space = {}
        for n in nodes:
            by_space.setdefault(n["space"], []).append(n)
        for sp_nodes in by_space.values():
            ordered = sorted(sp_nodes, key=lambda x: (x["updated_at"], x["id"]))
            for i in range(len(ordered) - 1):
                a, b = ordered[i], ordered[i + 1]
                dt = abs(b["updated_at"] - a["updated_at"])
                if dt <= 14 * 86400 or len(ordered) <= 15:
                    w = max(0.25, 1.0 - dt / (14 * 86400))
                    add_edge(a["id"], b["id"], "temporal", w, "Zeitliche Folge")

        # 4. Shared significant terms & conflicts (purple causal/conflict layer)
        ctx_items = [
            {
                "id": n["id"],
                "summary": (n["title"] or "") + "\n" + (n["preview"] or ""),
                "entities": [tuple(e) for e in n["entities"]],
            }
            for n in nodes
        ]
        for cf in conflicts(ctx_items):
            add_edge(cf["first"], cf["second"], "causal", 1.0, f"Konflikt: {cf['field']}")

        token_sets = {}
        for n in nodes:
            toks = {w for w in words((n["title"] or "") + " " + (n["preview"] or "")) if len(w) >= 5 and not w.isdigit()}
            token_sets[n["id"]] = toks
        for i in range(len(nodes)):
            id_a = nodes[i]["id"]
            ta = token_sets[id_a]
            if not ta:
                continue
            matches = []
            for j in range(i + 1, len(nodes)):
                id_b = nodes[j]["id"]
                shared = ta & token_sets[id_b]
                if len(shared) >= 2:
                    matches.append((len(shared), id_b, sorted(shared)[:3]))
            matches.sort(reverse=True)
            for cnt, id_b, sample in matches[:3]:
                add_edge(id_a, id_b, "causal", min(1.0, cnt / 5.0), ", ".join(sample))

        deg = {n["id"]: 0 for n in nodes}
        for e in edges:
            deg[e["source"]] = deg.get(e["source"], 0) + 1
            deg[e["target"]] = deg.get(e["target"], 0) + 1
        for n in nodes:
            n["degree"] = deg.get(n["id"], 0)

        times = [n["updated_at"] for n in nodes]
        return {
            "nodes": nodes,
            "edges": edges,
            "min_at": min(times),
            "max_at": max(times),
        }

    @staticmethod
    def authorize(db, principal, space, role):
        result = db.execute("SELECT g.role FROM grants g JOIN spaces s ON s.id=g.space WHERE principal=? AND space=? AND enabled=1",
                            (principal, space)).fetchone()
        if result is None or ROLES[result["role"]] < ROLES[role]:
            raise SynError("Zugriff verweigert")

    def remember(self, principal, space, request_id, kind, title, body, source, expires_at=None, *, pin_space=False):
        bounded(request_id, 128)
        bounded(title, 500)
        bounded(body, 100000)
        bounded(source, 1000)
        if kind not in KINDS:
            raise SynError("Ungültiger Typ")
        if expires_at is not None and (type(expires_at) is not int or expires_at <= int(time.time())):
            raise SynError("Ungültige Ablaufzeit")
        data = dict(space=space, kind=kind, title=title, body=body, source=source, op="put")
        if expires_at is not None:
            data["expires_at"] = expires_at
        request = dict(data, pin_space=True) if pin_space else data
        digest = self.archive.digest(json.dumps(request, sort_keys=True, ensure_ascii=False).encode())
        with self.connection(True) as db:
            if space != "auto":
                self.authorize(db, principal, space, "writer")
            if db.execute("SELECT 1 FROM approvals WHERE principal=? AND request_id=?", (principal, request_id)).fetchone():
                raise SynError("Anfrage-ID belegt")
            previous = db.execute("SELECT * FROM requests WHERE principal=? AND request_id=?", (principal, request_id)).fetchone()
            if previous:
                if not hmac.compare_digest(previous["digest"], digest):
                    raise SynError("Anfrage-ID bereits für anderen Inhalt verwendet")
                actual = db.execute("SELECT space FROM items WHERE id=?", (previous["item"],)).fetchone()[0]
                self.authorize(db, principal, actual, "writer")
                return dict(self.result(db, previous["item"], previous["rev"]), space=actual)
            if space == "auto" or (space == "project" and not pin_space):
                from .spaces import choose_space
                space = choose_space(db, principal, title, body)
                data["space"] = space
            self.authorize(db, principal, space, "writer")
            item = str(uuid.uuid4())
            now = int(time.time())
            db.execute("""INSERT INTO items(id,space,kind,origin,rev,state,title,source,created_at,updated_at,expires_at)
                          VALUES (?,?,?,'syn',1,'live',?,?,?,?,?)""", (item, space, kind, title, source, now, now, expires_at))
            for seq, start in enumerate(range(0, len(body), 1800)):
                chunk = body[start:start + 2000]
                if chunk.strip():
                    db.execute("INSERT INTO chunks(item,rev,seq,locator,body) VALUES (?,1,?,?,?)",
                               (item, seq, f"chars:{start}-{start + len(chunk)}", chunk))
                if start + 2000 >= len(body):
                    break
            envelope = dict(data, schema=1, id=item, rev=1, created_at=now, updated_at=now,
                            expires_at=expires_at, links=[], summary="", confidence=None)
            payload = self.archive.seal(json.dumps(envelope, ensure_ascii=False).encode())
            db.execute("INSERT INTO jobs(id,item,rev,op,payload,due) VALUES (?,?,1,'publish',?,?)",
                       (str(uuid.uuid4()), item, payload, now))
            db.execute("INSERT INTO requests VALUES (?,?,?,?,1)", (principal, request_id, digest, item))
            db.execute("INSERT INTO activity(at,principal,action,item,rev) VALUES(unixepoch(),?,'remember',?,1)", (principal, item))
            return dict(self.result(db, item, 1), space=space)

    @staticmethod
    def result(db,item,rev):
        job = db.execute("SELECT status FROM jobs WHERE item=? AND rev=? AND op IN ('publish','forget')",(item,rev)).fetchone()
        return {"id":item,"rev":rev,"archive_status":"confirmed" if job and job[0]=="done" else "pending"}

    def recall(self, principal, space, query, k=10):
        bounded(query,1000)
        if type(k) is not int or not 1 <= k <= 50:
            raise SynError("k muss zwischen 1 und 50 liegen")
        from .memory import words, merge
        terms = words(query)[:24] or re.findall(r"[^\W_]+",query)[:24]
        with self.connection() as db:
            if space != "*":
                self.authorize(db, principal, space, "reader")
            folders = dict(db.execute("""SELECT s.id,s.drive_folder FROM spaces s
                JOIN grants g ON s.id=g.space WHERE s.enabled=1 AND g.principal=?
                AND (?='*' OR s.id=?)""",(principal,space,space)))
            if not terms or not folders:
                return []
            expression = " OR ".join('"'+term+'"' for term in terms)
            sql = (SQL/"recall.sql").read_text(encoding="utf-8").replace(
                "SELECT r.id", "SELECT r.space,r.kind,r.updated_at,c.body,r.id")
            if not (self.drive_verify or self.drive_verify_batch):
                sql = sql.replace("WHERE search MATCH", "WHERE r.origin='syn' AND search MATCH")
            lexical = [dict(row) for row in db.execute(sql, dict(query=expression, principal=principal, space=space, k=50))
                       if row["space"] in folders]
        semantic = []
        for target in folders:
            semantic.extend(dict(hit,space=target) for hit in self.memory.nearest(principal,target,query,50))
        semantic.sort(key=lambda hit: -hit["similarity"])
        ranked = merge(lexical,semantic[:50],query,uncertain_threshold=self.memory.config()["uncertain_threshold"])
        candidates = []
        for target,folder in folders.items():
            local = [hit for hit in ranked if hit["space"] == target]
            candidates.extend(self._filter_drive_hits(local,folder,k))
        candidates.sort(key=lambda hit: (-hit["rank_score"],hit["id"]))
        with self.connection(True) as db:
            valid = []
            for target in folders:
                self.authorize(db, principal, target, "reader")
            for hit in candidates:
                target = hit["space"]
                valid.extend(self._record(db,principal,target,folders[target],[hit],"recall"))
                if len(valid) == k:
                    break
            return valid

    def _filter_drive_hits(self, candidates, folder, limit=None):
        drive_rows = [h for h in candidates if h["drive_id"]]
        verified = None
        if drive_rows and self.drive_verify_batch is not None:
            verified = self.drive_verify_batch(drive_rows[: (limit * 2) if limit else len(drive_rows)], folder)
        hits = []
        for hit in candidates:
            if hit["drive_id"]:
                if verified is not None:
                    if hit["drive_id"] not in verified:
                        continue
                elif not (self.drive_verify and self.drive_verify(hit, folder)):
                    continue
            hits.append(hit)
            if limit is not None and len(hits) >= limit:
                break
        return hits

    def record(self,principal,space,folder,hits,action):
        # Check permissions again after model inference and network I/O.
        with self.connection(True) as db:
            self.authorize(db,principal,space,"reader")
            return self._record(db, principal, space, folder, hits, action)

    @staticmethod
    def _record(db, principal, space, folder, hits, action):
        current = db.execute("SELECT drive_folder FROM spaces WHERE id=?",(space,)).fetchone()[0]
        valid = []
        for hit in hits:
            if hit["drive_id"] and current != folder:
                continue
            if db.execute("SELECT 1 FROM readable WHERE principal=? AND space=? AND id=? AND rev=?",
                          (principal,space,hit["id"],hit["rev"])).fetchone():
                hit["entities"] = [tuple(r) for r in db.execute(
                    "SELECT kind,name FROM entities WHERE item=? ORDER BY kind,name LIMIT 24",(hit["id"],))]
                valid.append(hit)
                db.execute("INSERT INTO activity(at,principal,action,item,rev) VALUES(unixepoch(),?,?,?,?)",
                           (principal,action,hit["id"],hit["rev"]))
        return valid

    def read(self, principal, space, id, rev, locator):
        with self.connection() as db:
            self.authorize(db,principal,space,"reader")
            row = db.execute("""SELECT r.id,r.rev,r.title,r.source,r.drive_id,r.drive_version,c.locator,c.body
              FROM readable r JOIN chunks c ON c.item=r.id AND c.rev=r.rev
              WHERE r.principal=? AND r.space=? AND r.id=? AND r.rev=? AND c.locator=?""",
                             (principal,space,id,rev,locator)).fetchone()
            folder = db.execute("SELECT drive_folder FROM spaces WHERE id=?",(space,)).fetchone()[0]
        if row is None or (row["drive_id"] and not (self.drive_verify and self.drive_verify(row,folder))):
            raise SynError("Eintrag oder Revision nicht verfügbar")
        valid = self.record(principal,space,folder,[dict(row)],"read")
        if not valid:
            raise SynError("Revision nicht verfügbar")
        return valid[0]

    def context(self,principal,space,query,k=6):
        from .memory import words
        hits = self.recall(principal,space,query,k)
        context, relations = [], []
        from .knowledge import conflicts
        for hit in hits:
            if hit["uncertain"]:
                continue
            item = {key:hit[key] for key in ("id","rev","title","source","locator","summary","updated_at","kind","entities","space")}
            tokens = set(words(item["title"]+" "+item["summary"]))
            for other in context:
                shared = tokens.intersection(words(other["title"]+" "+other["summary"]))
                shared = sorted(w for w in shared if len(w)>=4 and not w.isdigit())
                tags=sorted(set(item["entities"]) & set(other["entities"]))
                if shared or tags:
                    relations.append(dict(first=other["id"],second=item["id"],terms=shared[:5],entities=tags))
            context.append(item)
        return {"memories":context,"related":relations,"possible_conflicts":conflicts(context),
                "uncertain_count":sum(hit["uncertain"] for hit in hits)}

    def by_entity(self, principal, space, kind, name):
        if kind not in ("person","project"):
            raise SynError("Ungültiger Entitätstyp")
        with self.connection() as db:
            self.authorize(db,principal,space,"reader")
            folder=db.execute("SELECT drive_folder FROM spaces WHERE id=?",(space,)).fetchone()[0]
            rows=db.execute("""SELECT r.id,r.rev,r.title,r.source,r.updated_at,r.drive_id,r.drive_version,
                (SELECT locator FROM chunks WHERE item=r.id ORDER BY seq LIMIT 1) locator
                FROM entities e JOIN readable r ON e.item=r.id
                WHERE r.principal=? AND r.space=? AND e.kind=? AND e.name=?
                ORDER BY r.updated_at DESC,r.id LIMIT 50""",
                (principal,space,kind,bounded(name,80).strip().casefold())).fetchall()
        hits = self._filter_drive_hits([dict(r) for r in rows], folder)
        return self.record(principal, space, folder, hits, "recall")
