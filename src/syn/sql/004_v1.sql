BEGIN IMMEDIATE;
CREATE TABLE sessions(
 sid TEXT PRIMARY KEY,
 created_at INTEGER NOT NULL,
 expires_at INTEGER NOT NULL,
 last_seen INTEGER NOT NULL,
 label TEXT NOT NULL DEFAULT ''
) STRICT;
CREATE INDEX sessions_expiry ON sessions(expires_at);
CREATE TABLE oauth_clients(
 client_id TEXT PRIMARY KEY,
 client_secret_hash TEXT,
 client_name TEXT NOT NULL,
 redirect_uris TEXT NOT NULL,
 created_at INTEGER NOT NULL
) STRICT;
CREATE TABLE oauth_codes(
 code_hash TEXT PRIMARY KEY,
 client_id TEXT NOT NULL REFERENCES oauth_clients(client_id) ON DELETE CASCADE,
 redirect_uri TEXT NOT NULL,
 code_challenge TEXT NOT NULL,
 code_challenge_method TEXT NOT NULL DEFAULT 'S256',
 scope TEXT NOT NULL DEFAULT '',
 space TEXT NOT NULL REFERENCES spaces(id),
 role TEXT NOT NULL CHECK(role IN('reader','writer','owner')),
 expires_at INTEGER NOT NULL
) STRICT;
CREATE INDEX oauth_codes_expiry ON oauth_codes(expires_at);
CREATE TABLE oauth_tokens(
 token_hash TEXT PRIMARY KEY,
 refresh_hash TEXT UNIQUE,
 client_id TEXT NOT NULL REFERENCES oauth_clients(client_id) ON DELETE CASCADE,
 principal TEXT NOT NULL REFERENCES clients(principal) ON DELETE CASCADE,
 scope TEXT NOT NULL DEFAULT '',
 expires_at INTEGER NOT NULL,
 refresh_expires_at INTEGER NOT NULL,
 created_at INTEGER NOT NULL
) STRICT;
CREATE INDEX oauth_tokens_principal ON oauth_tokens(principal);
CREATE INDEX activity_at ON activity(at DESC);
PRAGMA user_version=4;
COMMIT;
