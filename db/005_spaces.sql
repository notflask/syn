BEGIN IMMEDIATE;
CREATE TABLE space_moves(
 item TEXT PRIMARY KEY REFERENCES items(id), rev INTEGER NOT NULL,
 target TEXT NOT NULL REFERENCES spaces(id)
) STRICT;
DROP TRIGGER revision;
CREATE TRIGGER revision BEFORE UPDATE ON items BEGIN
 SELECT RAISE(ABORT,'invalid transition') WHERE
 new.id<>old.id OR (new.space<>old.space AND (
 old.origin<>'syn' OR NOT EXISTS(
 SELECT 1 FROM space_moves WHERE item=old.id AND rev=new.rev AND target=new.space
 ))) OR new.origin<>old.origin OR new.kind<>old.kind
 OR new.drive_id IS NOT old.drive_id OR new.created_at<>old.created_at
 OR old.state='deleted' OR new.rev<>old.rev+1 OR new.updated_at<old.updated_at;
 DELETE FROM chunks WHERE item=old.id;
 DELETE FROM cache WHERE item=old.id;
 DELETE FROM links WHERE space=old.space AND (src=old.id OR dst=old.id);
END;
PRAGMA user_version=5;
COMMIT;
