import { DatabaseSync } from 'node:sqlite';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import assert from 'node:assert/strict';
const sql = name => readFileSync(new URL('../db/'+name+'.sql',import.meta.url),'utf8');
test('v5 preserves isolation and rejects unapproved space changes', t => {
 const {db,find}=setup(t);
 db.function('syn_entities', _text => '[]');
 for (const migration of ['002_dashboard','003_memory','004_v1','005_spaces']) {
   db.exec(sql(migration));
 }
 assert.equal(db.prepare('PRAGMA user_version').get().user_version,5);
 const move="UPDATE items SET rev=2,space='b' WHERE id='x'";
 assert.throws(()=>db.exec(move), /invalid transition/);
 assert.deepEqual(find(),['x']);
 db.exec("BEGIN; INSERT INTO space_moves VALUES('x',2,'b');");
 db.exec(move);
 db.exec("DELETE FROM space_moves; INSERT INTO chunks(item,rev,seq,body) VALUES('x',2,0,'Preis für Server'); COMMIT;");
 assert.deepEqual(find(),[]);
 assert.ok(find('owner','b').includes('x'));
 assert.deepEqual(db.prepare('PRAGMA foreign_key_check').all(),[]);
});
function setup(t){
 const db = new DatabaseSync(':memory:');
 t.after(()=>db.close());
 db.exec(sql('001_initial'));
 db.exec(`
 INSERT INTO spaces(id,name) VALUES ('a','Projekt'),('b','Privat');
 INSERT INTO grants VALUES ('sol','a','writer'),('neon','a','reader'),('owner','b','owner');
 INSERT INTO items(id,space,kind,origin,rev,state,title,created_at,updated_at)
 VALUES ('x','a','decision','syn',1,'live','Kosten',1,1),
 ('y','b','memory','syn',1,'live','Privat',1,1),
 ('z','a','note','syn',1,'pending','Entwurf',1,1);
 INSERT INTO chunks(id,item,rev,seq,body) VALUES(1,'x',1,0,'Preis für Server'),(2,'y',1,0,'Preis privat');
 INSERT INTO models VALUES ('test',3);
 INSERT INTO embeddings VALUES (1,'test',3,zeroblob(12));
 INSERT INTO cache VALUES ('x',1,printf('%064d',0),512,1);`);
 const query=db.prepare(sql('recall'));
 return {db,find:(principal='sol',space='a',q='Preis')=>query.all({principal,space,query:q,k:10}).map(r=>r.id),
 count:table=>db.prepare('SELECT count(*) n FROM '+table).get().n};
}
test('shared recall, isolation, scope revocation',t=>{
 const {db,find}=setup(t);
 assert.deepEqual(find(),['x']); assert.deepEqual(find('neon'),['x']);
 assert.deepEqual(find('sol','b'),[]); assert.deepEqual(find('owner','b'),['y']);
 assert.deepEqual(find('sol','a','Kosten'),['x']);
 db.exec("UPDATE spaces SET enabled=0 WHERE id='a'");
 assert.deepEqual(find(),[]);
});
test('revision invalidates cached data, vectors and FTS atomically',t=>{
 const {db,find,count}=setup(t);
 const change="UPDATE items SET rev=2,title='Neu' WHERE id='x'";
 db.exec('BEGIN;'+change); assert.deepEqual(find(),[]); db.exec('ROLLBACK');
 assert.deepEqual(find(),['x']); assert.equal(count('cache'),1);
 db.exec(change); assert.equal(count('embeddings'),0); assert.equal(count('cache'),0);
 assert.deepEqual(find(),[]);
 assert.throws(()=>db.exec("INSERT INTO chunks(item,rev,seq,body) VALUES('x',1,0,'alt')"));
 db.exec("INSERT INTO chunks(item,rev,seq,body) VALUES('x',2,0,'Änderung')");
 assert.deepEqual(find('sol','a','Anderung'),['x']);
 assert.deepEqual(db.prepare('PRAGMA foreign_key_check').all(),[]);
});
test('no pending, expired or deleted results',t=>{
 const {db,find}=setup(t);
 assert.throws(()=>db.exec("INSERT INTO chunks(item,rev,seq,body) VALUES('z',1,0,'Preis')"));
 db.exec("UPDATE items SET rev=2,expires_at=1 WHERE id='x'; INSERT INTO chunks(item,rev,seq,body) VALUES('x',2,0,'Preis')");
 assert.deepEqual(find(),[]);
 db.exec("UPDATE items SET rev=3,state='deleted',title='' WHERE id='x'");
 assert.throws(()=>db.exec("UPDATE items SET rev=4,state='live' WHERE id='x'"));
 assert.throws(()=>db.exec("DELETE FROM items WHERE id='x'"));
});
test('reject invalid links, dimensions and revisions',t=>{
 const {db}=setup(t);
 for(const s of ["INSERT INTO links VALUES ('a','x','y','ref')",
 "INSERT INTO embeddings VALUES (2,'test',3,zeroblob(4))",
 "UPDATE items SET title='oops' WHERE id='x'",
 "UPDATE items SET space='b',rev=2 WHERE id='x'"]) assert.throws(()=>db.exec(s));
});
test('deduplicate requests and jobs, validate worker leases',t=>{
 const {db}=setup(t);
 for(const stmt of ["INSERT INTO requests VALUES ('sol','123','hash','x',1)",
 "INSERT INTO jobs(id,item,rev,op,due) VALUES ('j','x',1,'publish',0)"]){
 db.exec(stmt); assert.throws(()=>db.exec(stmt));
 }
 assert.throws(()=>db.exec("UPDATE jobs SET status='leased'"));
 db.exec("UPDATE jobs SET status='leased',lease_id='w',lease_until=20");
 assert.equal(db.prepare("UPDATE jobs SET attempts=1 WHERE lease_id='stale'").run().changes,0);
});
test('migration is versioned and fails closed on accidental replay',t=>{
 const {db,find}=setup(t);
 assert.equal(db.prepare('PRAGMA user_version').get().user_version,1);
 assert.throws(()=>db.exec(sql('001_initial'))); db.exec('ROLLBACK');
 assert.deepEqual(find(),['x']);
 assert.equal(db.prepare('PRAGMA integrity_check').get().integrity_check,'ok');
});
