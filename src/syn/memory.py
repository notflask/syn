"""Local retrieval, bounded vector cache, idle unload and extractive conversation context."""
from collections import OrderedDict
import gc
import hashlib
import heapq
import json
import os
import re
import shutil
import threading
import time
import uuid

import httpx

MODEL = "multilingual-e5-small:761b726d:mean-v1"
BASE = "https://huggingface.co/Xenova/multilingual-e5-small/resolve/761b726dd34fb83930e26aab4e9ac3899aa1fa78/"
FILES = {
    "tokenizer.json": "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39",
    "onnx/model_quantized.onnx": "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193",
}
STOP = set(
    "der die das den dem des und oder ich du er sie es wir ihr für von mit zu zum zur "
    "was wie wo wann wer warum welche welcher welches mein meine meinem meinen dein unser "
    "unsere ist sind war waren bin bist haben hat hatte wird werden kann muss soll darf "
    "in im am an auf aus bei bis nach über unter vor seit vom ins ans aufs fürs "
    "ein eine einer einen einem eines nicht kein keine auch noch schon nur sehr hier dort "
    "the and or is are was were be been have has had can must will of a an to in on at by for from with about".split()
)
DEFAULT_CONFIG = {
    "min_similarity": 0.78,
    "uncertain_threshold": 0.81,
    "idle_unload_sec": 900,
    "batch_limit": 16,
    "vector_cache_max": 32768,
}


def words(text):
    return [w for w in re.findall(r"[^\W_]+", text.casefold()) if w not in STOP]


def _overlap_score(terms, candidate_words):
    if not terms or not candidate_words:
        return 0.0
    cand_set = set(candidate_words)
    score = 0.0
    for t in terms:
        if t in cand_set:
            score += 1.0
        elif len(t) >= 5 and any(t in w or (len(w) >= 5 and w in t) for w in cand_set):
            score += 0.65
    return score


def extract(text, query):
    sentences = [s for s in re.split(r"(?<=[.!?])\s+|\n+", text.strip()) if s]
    if not sentences:
        return ""
    terms = set(words(query))
    best = max(sentences, key=lambda s: (_overlap_score(terms, words(s)), -len(s)))
    return best[:360]


def weights(hit, terms):
    age = max(0, time.time() - hit["updated_at"])
    boost = 0.05 / (1 + age / 2592000)
    title_words = [term for term in words(hit["title"]) if not term.isdigit()]
    denom = max(1, len(terms))
    boost += 0.14 * _overlap_score(terms, title_words) / denom
    boost += 0.24 * _overlap_score(terms, words(hit["body"])) / denom
    return 1 + boost + (0.03 if hit["kind"] == "decision" else 0)


def merge(lexical, semantic, query, uncertain_threshold=0.81):
    scores, candidates, sim_map = {}, {}, {}
    for ranking in (lexical, semantic):
        seen = set()
        for row in ranking:
            key = row["id"]
            if key in seen:
                continue
            seen.add(key)
            scores[key] = scores.get(key, 0.0) + 1.0 / (60 + len(seen))
            if "similarity" in row:
                sim_map[key] = max(sim_map.get(key, 0.0), row["similarity"])
            candidates.setdefault(key, row)
    terms = set(words(query))
    for key, hit in candidates.items():
        base = scores[key]
        if key in sim_map:
            base += max(0.0, sim_map[key] - 0.75) * 0.08
        hit["rank_score"] = base * weights(hit, terms)
        hit["uncertain"] = "similarity" in hit and hit["similarity"] < uncertain_threshold
        hit["summary"] = extract(hit.pop("body"), query)
    return sorted(candidates.values(), key=lambda h: (-h["rank_score"], h["id"]))


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def prepare(directory, download):
    directory.mkdir(exist_ok=True)
    for remote, expected in FILES.items():
        path = directory / remote.split("/")[-1]
        if path.exists() and checksum(path) == expected:
            continue
        if not download:
            raise ValueError("Modell fehlt oder Prüfsumme falsch")
        temp = directory / uuid.uuid4().hex
        try:
            with httpx.stream("GET", BASE + remote, follow_redirects=True, timeout=90) as response:
                response.raise_for_status()
                with temp.open("xb") as stream:
                    for part in response.iter_bytes():
                        stream.write(part)
            if checksum(temp) != expected:
                raise ValueError("Prüfsumme falsch")
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


class Encoder:
    def __init__(self, directory, download):
        import onnxruntime as ort
        from tokenizers import Tokenizer
        prepare(directory, download)
        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=512)
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        opts.enable_cpu_mem_arena = False
        self.session = ort.InferenceSession(
            str(directory / "model_quantized.onnx"),
            opts,
            providers=["CPUExecutionProvider"],
        )

    def encode(self, text):
        import numpy as np
        tokens = self.tokenizer.encode(text)
        fields = {
            "input_ids": tokens.ids,
            "attention_mask": tokens.attention_mask,
            "token_type_ids": tokens.type_ids,
        }
        inputs = {
            field.name: np.array([fields[field.name]], dtype=np.int64)
            for field in self.session.get_inputs()
        }
        hidden = self.session.run(None, inputs)[0][0]
        mask = np.array(tokens.attention_mask, dtype=np.float32)[:, None]
        denom = max(float(mask.sum()), 1.0)
        vector = (hidden * mask).sum(axis=0) / denom
        return (vector / max(float(np.linalg.norm(vector)), 1e-10)).astype("<f4")


class Memory:
    def __init__(self, store):
        self.store = store
        self.encoder = None
        self.lock = threading.Lock()
        self.error = ""
        self.last_used = 0.0
        self._query_cache = OrderedDict()
        self._vector_cache = {}
        self._cache_hits = 0
        self._cache_misses = 0

    def config(self):
        cfg = dict(DEFAULT_CONFIG)
        with self.store.connection() as db:
            row = db.execute("SELECT value FROM settings WHERE name='memory_config'").fetchone()
        if row:
            try:
                saved = json.loads(self.store.archive.cipher.decrypt(row[0]))
                if isinstance(saved, dict):
                    cfg.update({k: saved[k] for k in DEFAULT_CONFIG if k in saved})
            except Exception:
                pass
        return cfg

    def update_config(self, updates):
        cfg = self.config()
        if "min_similarity" in updates:
            val = float(updates["min_similarity"])
            if not 0.5 <= val <= 0.98:
                raise ValueError("min_similarity muss zwischen 0.50 und 0.98 liegen")
            cfg["min_similarity"] = round(val, 3)
        if "uncertain_threshold" in updates:
            val = float(updates["uncertain_threshold"])
            if not 0.5 <= val <= 0.99:
                raise ValueError("uncertain_threshold muss zwischen 0.50 und 0.99 liegen")
            cfg["uncertain_threshold"] = round(val, 3)
        if "idle_unload_sec" in updates:
            val = int(updates["idle_unload_sec"])
            if not 0 <= val <= 86400:
                raise ValueError("idle_unload_sec muss zwischen 0 und 86400 liegen")
            cfg["idle_unload_sec"] = val
        if "batch_limit" in updates:
            val = int(updates["batch_limit"])
            if not 1 <= val <= 64:
                raise ValueError("batch_limit muss zwischen 1 und 64 liegen")
            cfg["batch_limit"] = val
        with self.store.connection(True) as db:
            db.execute(
                "INSERT OR REPLACE INTO settings VALUES('memory_config',?)",
                (self.store.archive.seal(json.dumps(cfg).encode()),),
            )
        return cfg

    def enabled(self):
        with self.store.connection() as db:
            return bool(db.execute("SELECT 1 FROM settings WHERE name='local_e5'").fetchone())

    def configure(self, enabled):
        with self.store.connection(True) as db:
            if enabled:
                db.execute("INSERT OR IGNORE INTO settings VALUES('local_e5',x'01')")
            else:
                db.execute("DELETE FROM settings WHERE name='local_e5'")
        if not enabled:
            self.unload()
        self.error = ""

    def unload(self):
        with self.lock:
            self.encoder = None
            self._query_cache.clear()
            self._vector_cache.clear()
        gc.collect()

    def maybe_unload(self):
        idle = self.config()["idle_unload_sec"]
        if idle <= 0 or self.encoder is None:
            return False
        if time.monotonic() - self.last_used >= idle:
            self.unload()
            return True
        return False

    def status(self):
        with self.store.connection() as db:
            total = db.execute("SELECT count(*) FROM chunks").fetchone()[0]
            done = db.execute("SELECT count(*) FROM embeddings WHERE model=?", (MODEL,)).fetchone()[0]
        return dict(
            enabled=self.enabled(),
            total=total,
            done=done,
            error=self.error,
            loaded=self.encoder is not None,
            config=self.config(),
            query_cache_size=len(self._query_cache),
            vector_cache_spaces=len(self._vector_cache),
            cache_hits=self._cache_hits,
            cache_misses=self._cache_misses,
        )

    def model(self, download=False):
        with self.lock:
            if self.encoder is None:
                self.encoder = Encoder(self.store.path.parent / "e5", download)
            self.last_used = time.monotonic()
            return self.encoder

    def _encode_query(self, query):
        key = "query: " + query
        with self.lock:
            vec = self._query_cache.get(key)
            if vec is not None:
                self._query_cache.move_to_end(key)
                self._cache_hits += 1
                self.last_used = time.monotonic()
                return vec
            self._cache_misses += 1
        vec = self.model().encode(key)
        with self.lock:
            self._query_cache[key] = vec
            if len(self._query_cache) > 256:
                self._query_cache.popitem(last=False)
        return vec

    def index(self, limit=None):
        if not self.enabled():
            return 0
        cfg = self.config()
        if limit is None:
            limit = cfg["batch_limit"]
        try:
            path = self.store.path
            size = sum(p.stat().st_size for p in (path, path.with_name(path.name + "-wal")) if p.exists())
            if size >= 2 * 1024**3 or shutil.disk_usage(path.parent).free < 4500 * 1024**2:
                self.error = "Speicherreserve erreicht"
                return 0
            encoder = self.model(True)
            with self.store.connection() as db:
                rows = db.execute(
                    """SELECT c.*,i.title FROM chunks c JOIN items i ON i.id=c.item
                    WHERE i.state='live' AND (expires_at IS NULL OR expires_at>unixepoch())
                    AND NOT EXISTS(SELECT 1 FROM embeddings e WHERE e.chunk=c.id AND model=?)
                    ORDER BY c.id DESC LIMIT ?""",
                    (MODEL, limit),
                ).fetchall()
            for row in rows:
                if not self.enabled():
                    break
                vector = encoder.encode("passage: " + row["title"] + "\n" + row["body"])
                with self.store.connection(True) as db:
                    db.execute("INSERT OR IGNORE INTO models VALUES (?,384)", (MODEL,))
                    db.execute(
                        """INSERT OR IGNORE INTO embeddings SELECT id,?,384,?
                        FROM chunks WHERE id=? AND item=? AND rev=? AND body=?""",
                        (MODEL, vector.tobytes(), row["id"], row["item"], row["rev"], row["body"]),
                    )
            if rows:
                with self.lock:
                    self._vector_cache.clear()
            self.error = ""
            return len(rows)
        except Exception as exc:
            self.error = type(exc).__name__
            return 0

    def _space_vectors(self, db, principal, space, include_drive, max_cached):
        import numpy as np
        # Fast O(1) indexed invalidation stamp; readable/authorization is enforced by SQL below & Store.record().
        dv = db.execute("PRAGMA data_version").fetchone()[0]
        emb_meta = db.execute(
            "SELECT count(*), coalesce(max(chunk),0) FROM embeddings WHERE model=?",
            (MODEL,),
        ).fetchone()
        if emb_meta[0] == 0:
            return None
        item_meta = db.execute(
            """SELECT count(*), coalesce(max(updated_at),0), coalesce(sum(rev),0)
               FROM items WHERE space=? AND state='live' AND (expires_at IS NULL OR expires_at>unixepoch())""",
            (space,),
        ).fetchone()
        if item_meta[0] == 0:
            return None
        if not db.execute(
            "SELECT 1 FROM grants g JOIN spaces s ON s.id=g.space WHERE g.principal=? AND g.space=? AND s.enabled=1",
            (principal, space),
        ).fetchone():
            return None
        cache_key = (space, include_drive)
        sig = (dv, emb_meta[0], emb_meta[1], item_meta[0], item_meta[1], item_meta[2])
        with self.lock:
            cached = self._vector_cache.get(cache_key)
            if cached and cached[0] == sig:
                return cached[1]
        if emb_meta[0] > max_cached:
            space_count = db.execute(
                """SELECT count(*) FROM embeddings e
                   JOIN chunks c ON c.id=e.chunk
                   JOIN items i ON i.id=c.item AND i.rev=c.rev
                   WHERE e.model=? AND i.space=? AND i.state='live'
                   AND (i.expires_at IS NULL OR i.expires_at>unixepoch())
                   AND (i.origin='syn' OR ?)""",
                (MODEL, space, include_drive),
            ).fetchone()[0]
            if space_count == 0:
                return None
            if space_count > max_cached:
                return False
        rows = db.execute(
            """SELECT e.chunk,c.item,e.vector FROM embeddings e
               JOIN chunks c ON c.id=e.chunk
               JOIN readable r ON r.id=c.item AND r.rev=c.rev
               WHERE e.model=? AND r.principal=? AND r.space=? AND (r.origin='syn' OR ?)""",
            (MODEL, principal, space, include_drive),
        ).fetchall()
        if not rows:
            return None
        chunks = [r[0] for r in rows]
        items = [r[1] for r in rows]
        matrix = np.frombuffer(b"".join(r[2] for r in rows), dtype="<f4").reshape(-1, 384).copy()
        bundle = (chunks, items, matrix)
        with self.lock:
            if len(self._vector_cache) >= 8:
                self._vector_cache.clear()
            self._vector_cache[cache_key] = (sig, bundle)
        return bundle

    def nearest(self, principal, space, query, limit):
        if not self.enabled() or (
            self.encoder is None and not (self.store.path.parent / "e5/model_quantized.onnx").exists()
        ):
            return []
        cfg = self.config()
        min_sim = cfg["min_similarity"]
        try:
            import numpy as np
            vector = self._encode_query(query)
        except Exception as exc:
            self.error = type(exc).__name__
            return []
        best = {}
        include_drive = bool(self.store.drive_verify or self.store.drive_verify_batch)
        with self.store.connection() as db:
            bundle = self._space_vectors(db, principal, space, include_drive, cfg["vector_cache_max"])
            if bundle is None:
                return []
            if bundle is not False:
                chunk_ids, item_ids, matrix = bundle
                sims = matrix @ vector
                indices = np.flatnonzero(sims >= min_sim)
                cap = max(limit * 8, 256)
                if len(indices) > cap:
                    sub = sims[indices]
                    top_local = np.argpartition(sub, -cap)[-cap:]
                    indices = indices[top_local]
                for idx in indices:
                    sim = float(sims[idx])
                    item = item_ids[idx]
                    if sim > best.get(item, (0.0,))[0]:
                        best[item] = (sim, chunk_ids[idx])
            else:
                cursor = db.execute(
                    """SELECT e.chunk,c.item,e.vector FROM embeddings e
                       JOIN chunks c ON c.id=e.chunk JOIN readable r ON r.id=c.item AND r.rev=c.rev
                       WHERE model=? AND r.principal=? AND r.space=? AND (r.origin='syn' OR ?)""",
                    (MODEL, principal, space, include_drive),
                )
                while batch := cursor.fetchmany(512):
                    matrix = np.frombuffer(b"".join(row[2] for row in batch), dtype="<f4").reshape(-1, 384)
                    for row, similarity in zip(batch, matrix @ vector):
                        if similarity >= min_sim and similarity > best.get(row[1], (0.0,))[0]:
                            best[row[1]] = (float(similarity), row[0])
            hits = []
            for item, (similarity, chunk) in heapq.nlargest(limit, best.items(), key=lambda x: x[1]):
                row = db.execute(
                    """SELECT r.id,r.rev,r.title,r.source,r.drive_id,r.drive_version,
                    r.kind,r.updated_at,c.locator,c.body FROM readable r JOIN chunks c ON r.id=c.item
                    WHERE r.principal=? AND r.space=? AND c.id=? AND c.item=?""",
                    (principal, space, chunk, item),
                ).fetchone()
                if row:
                    hits.append(dict(row, similarity=similarity, excerpt=extract(row["body"], query)))
            return hits
