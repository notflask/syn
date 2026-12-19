BEGIN IMMEDIATE;
CREATE TABLE admin (id INTEGER PRIMARY KEY CHECK(id=1), login TEXT UNIQUE, salt BLOB, verifier BLOB, origin TEXT) STRICT;
CREATE TABLE clients (principal TEXT PRIMARY KEY, label TEXT UNIQUE, digest TEXT UNIQUE, last_used INTEGER) STRICT;
CREATE TABLE activity (id INTEGER PRIMARY KEY, at INTEGER, principal TEXT, action TEXT, item TEXT, rev INTEGER) STRICT;
CREATE INDEX activity_item ON activity(item,at);
CREATE TABLE settings (name TEXT PRIMARY KEY, value BLOB NOT NULL) STRICT;
PRAGMA user_version=2;
COMMIT;
