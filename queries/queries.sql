-- Example queries for using the database

-- Find all releases by The Beatles
SELECT *
FROM Album AS al
LEFT JOIN Album_Artist AS aa ON aa.album_id = al.id
LEFT JOIN Artist AS ar ON ar.id = aa.artist_id
WHERE ar.name = 'The Beatles'

-- Find 10 Most Recent Dream Pop Releases
SELECT al.title, al.release_date, ar.name AS artist_name
FROM Album AS al
LEFT JOIN Album_Artist AS aa ON aa.album_id = al.id
LEFT JOIN Artist AS ar ON ar.id = aa.artist_id
LEFT JOIN Genre_Album AS ag ON ag.album_id = al.id
LEFT JOIN Genre AS g ON g.id = ag.genre_id
WHERE g.genre_name = 'dream pop'
ORDER BY al.release_date DESC
LIMIT 10;


-- Find albums released from labels that released elliot smith albums
WITH elliott_smith_albums AS (
    SELECT al.id AS album_id, al.title, al.release_date, al.label_id, ar.id AS artist_id
    FROM Album AS al
    LEFT JOIN Album_Artist AS aa ON aa.album_id = al.id
    LEFT JOIN Artist AS ar ON ar.id = aa.artist_id
    WHERE ar.name = 'Elliott Smith'
)
SELECT Album.id AS album_id, ar.name AS artist_name, Album.title, Album.release_date, Album.label_id
FROM Album
LEFT JOIN Album_Artist AS aa ON aa.album_id = Album.id
LEFT JOIN Artist AS ar ON ar.id = aa.artist_id
WHERE label_id IN (
    SELECT label_id
    FROM elliott_smith_albums
);

-- Find label  with most releases

SELECT al.label_id, l.name, COUNT(*) AS release_count
FROM Album AS al
JOIN Label AS l ON l.id = al.label_id
WHERE l.name <> '[no label]'
GROUP BY al.label_id, l.name
ORDER BY release_count DESC
LIMIT 1;

