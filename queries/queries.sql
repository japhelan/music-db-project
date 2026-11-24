-- Example queries for using the database

-- Find all albums by The Beatles
SELECT *
FROM Album AS al
LEFT JOIN Album_Artist AS aa ON aa.album_id = al.id
LEFT JOIN Artist AS ar ON ar.id = aa.artist_id
WHERE ar.name = 'The Beatles'

-- Find 10 Most Recent Ambient Electronic Releases
