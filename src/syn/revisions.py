import hmac
import json
import time
import uuid
from .core import SynError, bounded


def chunks(db,item,rev,body):
    for seq,start in enumerate(range(0,len(body),1800)):
        part=body[start:start+2000]
        if part.strip():
            db.execute("INSERT INTO chunks(item,rev,seq,locator,body) VALUES(?,?,?,?,?)",
                       (item,rev,seq,f"chars:{start}-{start+len(part)}",part))
        if start+2000>=len(body):
            break


def status(store,principal,space,request_id):
    with store.connection() as db:
        if space in ("auto", "project"):
            resolved = db.execute("""SELECT i.space FROM requests r JOIN items i ON i.id=r.item
                WHERE r.principal=? AND r.request_id=?""",(principal,request_id)).fetchone()
            if resolved:
                space = resolved[0]
            elif space == "auto":
                raise SynError("Anfrage unbekannt")
        store.authorize(db,principal,space,"writer")
        row=db.execute("""SELECT i.space,r.item,r.rev,j.status,j.error_code FROM requests r
            JOIN items i ON i.id=r.item JOIN jobs j ON j.item=r.item AND j.rev=r.rev
            WHERE i.space=? AND r.principal=? AND r.request_id=? AND j.op IN ('publish','forget')""",
            (space,principal,request_id)).fetchone()
        if row:
            return dict(row)
        if db.execute("""SELECT 1 FROM approvals a JOIN items i ON i.id=a.item
            WHERE i.space=? AND principal=? AND request_id=?""",(space,principal,request_id)).fetchone():
            return {"status":"approval_required"}
        raise SynError("Anfrage unbekannt")


def change(store,principal,space,item,expected_rev,request_id,content=None,*,approve=False):
    bounded(request_id,128)
    op="forget" if content is None else "publish"
    if content is not None:
        for field,limit in (("body",100000),("title",500),("source",1000)):
            bounded(content[field],limit)
    digest=store.archive.digest(json.dumps([op,space,item,expected_rev,content],sort_keys=True).encode())
    with store.connection(True) as db:
        store.authorize(db,principal,space,"owner" if op=="forget" else "writer")
        old=db.execute("SELECT * FROM requests WHERE principal=? AND request_id=?",(principal,request_id)).fetchone()
        if old:
            if not hmac.compare_digest(old["digest"],digest):
                raise SynError("Anfrage-ID belegt")
            return store.result(db,item,old["rev"])
        row=db.execute("SELECT * FROM items WHERE space=? AND id=? AND rev=? AND state='live'",
                       (space,item,expected_rev)).fetchone()
        if not row or (content and row["origin"]!="syn"):
            raise SynError("Revision oder Quelle ungültig")
        pending=db.execute("SELECT * FROM approvals WHERE principal=? AND request_id=?",(principal,request_id)).fetchone()
        if pending and (pending["item"]!=item or pending["rev"]!=expected_rev or content):
            raise SynError("Anfrage-ID belegt")
        now=max(int(time.time()),row["updated_at"])
        if op=="forget" and not approve:
            db.execute("INSERT OR IGNORE INTO approvals VALUES(?,?,?,?,?)",(principal,request_id,item,expected_rev,now))
            return {"status":"approval_required"}
        if approve and not pending:
            raise SynError("Bestätigung fehlt")
        rev=expected_rev+1
        data=dict(schema=1,id=item,space=space,rev=rev,kind=row["kind"],origin=row["origin"],
                  drive_id=row["drive_id"],drive_version=row["drive_version"],created_at=row["created_at"],
                  updated_at=now,expires_at=row["expires_at"],op="put" if content else "forget")
        if content:
            data.update(content)
        apply_record(db,data,row)
        db.execute("""UPDATE jobs SET status='obsolete',payload=NULL,lease_id=NULL,lease_until=NULL
                    WHERE item=? AND status IN ('ready','failed','leased')""",(item,))
        payload=store.archive.seal(json.dumps(data,ensure_ascii=False).encode())
        db.execute("INSERT INTO jobs(id,item,rev,op,payload,due) VALUES(?,?,?,?,?,?)",
                   (str(uuid.uuid4()),item,rev,op,payload,now))
        db.execute("INSERT INTO requests VALUES(?,?,?,?,?)",(principal,request_id,digest,item,rev))
        db.execute("INSERT INTO activity(at,principal,action,item,rev) VALUES(?,?,?,?,?)",
                   (now,principal,"update" if content else "forget",item,rev))
        return store.result(db,item,rev)


def apply_record(db,data,row):
    item,rev=data["id"],data["rev"]
    deleted=data["op"]=="forget"
    state="deleted" if deleted else "live"
    title,source=("","") if deleted else (data["title"],data["source"])
    if row:
        if row["origin"]!=data.get("origin","syn"):
            raise SynError("Archivkonflikt")
        if row["state"]=="deleted" or row["rev"]>=rev:
            return False
        moving = row["space"] != data["space"]
        if moving:
            if row["origin"] != "syn" or db.execute(
                "SELECT 1 FROM links WHERE src=? OR dst=?", (item, item)
            ).fetchone():
                raise SynError("Bereichswechsel für diese Quelle oder Verknüpfung nicht möglich")
            db.execute("INSERT INTO space_moves VALUES(?,?,?)", (item, rev, data["space"]))
        # The schema enforces monotonic single revision steps, including offline gaps.
        for n in range(row["rev"]+1,rev):
            db.execute("UPDATE items SET rev=?,state='blocked' WHERE id=?",(n,item))
        db.execute("""UPDATE items SET space=?,rev=?,state=?,title=?,source=?,summary='',confidence=NULL,
                    updated_at=max(updated_at,?),expires_at=? WHERE id=?""",
                   (data["space"],rev,state,title,source,data["updated_at"],data.get("expires_at"),item))
        if moving:
            db.execute("DELETE FROM space_moves WHERE item=?", (item,))
    else:
        db.execute("""INSERT INTO items(id,space,kind,origin,drive_id,drive_version,rev,state,title,source,
                    created_at,updated_at,expires_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (item,data["space"],data["kind"],data.get("origin","syn"),data.get("drive_id"),
                    data.get("drive_version"),rev,state,title,source,data["created_at"],data["updated_at"],data.get("expires_at")))
    if not deleted:
        chunks(db,item,rev,data["body"])
    return True


def note_body(db, item):
    body = ""
    for seq, part in db.execute("SELECT seq,body FROM chunks WHERE item=? ORDER BY seq", (item,)):
        start = seq * 1800
        if start > len(body) or not part.startswith(body[start:]):
            raise SynError("Unvollständige Textabschnitte")
        body = body[:start] + part
    if not body:
        raise SynError("Leerer Eintrag")
    return body


def move_item(store, db, item, expected_rev, target):
    """Admin only. Caller owns the write transaction, including archive enqueue."""
    row = db.execute("SELECT * FROM items WHERE id=? AND rev=? AND state='live' AND origin='syn'",
                     (item, expected_rev)).fetchone()
    if not row or row["space"] == target or not db.execute(
        "SELECT 1 FROM spaces WHERE id=? AND enabled=1", (target,)
    ).fetchone():
        raise SynError("Eintrag oder Zielbereich ungültig. Bitte neu laden.")
    if db.execute("SELECT 1 FROM approvals WHERE item=?", (item,)).fetchone() or db.execute(
        "SELECT 1 FROM jobs WHERE item=? AND status IN ('leased','ready','failed')", (item,)
    ).fetchone():
        raise SynError("Ausstehende Änderung oder Löschanfrage")
    body = note_body(db, item)
    rev = expected_rev + 1
    data = {k: row[k] for k in ("id","kind","origin","created_at","updated_at","expires_at","title","source")}
    data.update(schema=1, op="put", space=target, rev=rev, body=body)
    payload = store.archive.seal(json.dumps(data, ensure_ascii=False).encode())
    apply_record(db, data, row)
    db.execute("INSERT INTO jobs(id,item,rev,op,payload,due) VALUES(?,?,?,'publish',?,unixepoch())",
               (str(uuid.uuid4()), item, rev, payload))
    db.execute("INSERT INTO activity(at,principal,action,item,rev) VALUES(unixepoch(),'dashboard','move',?,?)",
               (item, rev))
    return store.result(db, item, rev)
