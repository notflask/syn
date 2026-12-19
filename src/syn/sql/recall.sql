SELECT r.id,r.rev,r.title,r.source,r.drive_id,r.drive_version,c.locator,
 snippet(search,1,'[',']',' … ',24) AS excerpt, bm25(search,4,1) AS score
FROM search JOIN chunks c ON c.id=search.rowid
JOIN readable r ON r.id=c.item AND r.rev=c.rev
WHERE search MATCH :query AND r.principal=:principal AND (:space='*' OR r.space=:space)
ORDER BY score,r.id,c.seq LIMIT min(50,max(1,:k));
