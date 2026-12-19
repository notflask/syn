BEGIN IMMEDIATE;
CREATE TABLE entities(item TEXT REFERENCES items(id), kind TEXT, name TEXT, PRIMARY KEY(item,kind,name)) STRICT;
CREATE INDEX entity_lookup ON entities(kind,name);
CREATE TABLE approvals(principal TEXT, request_id TEXT, item TEXT REFERENCES items(id), rev INTEGER, created INTEGER, PRIMARY KEY(principal,request_id)) STRICT;
CREATE TRIGGER invalidate_entities BEFORE UPDATE ON items BEGIN
 DELETE FROM entities WHERE item=old.id;
 DELETE FROM approvals WHERE item=old.id;
END;
CREATE TRIGGER tag_chunks AFTER INSERT ON chunks BEGIN
 INSERT OR IGNORE INTO entities(item,kind,name)
 SELECT new.item,json_extract(value,'$[0]'),json_extract(value,'$[1]')
 FROM json_each(syn_entities((SELECT title FROM items WHERE id=new.item)||char(10)||new.body));
END;
INSERT OR IGNORE INTO entities(item,kind,name)
 SELECT c.item,json_extract(j.value,'$[0]'),json_extract(j.value,'$[1]')
 FROM chunks c JOIN items i ON i.id=c.item, json_each(syn_entities(i.title||char(10)||c.body)) j;
PRAGMA user_version=3;
COMMIT;
