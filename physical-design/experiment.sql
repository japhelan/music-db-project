-- query performance analysis

SELECT 'Q1: albums by The Beatles' AS query;
EXPLAIN ANALYZE
SELECT al.title, al.release_date
FROM Album al
JOIN Album_Artist aa ON aa.album_id = al.id
JOIN Artist ar ON ar.id = aa.artist_id
WHERE ar.name = 'The Beatles';

SELECT 'Q2: 10 most recent releases' AS query;
EXPLAIN ANALYZE
SELECT id, title, release_date
FROM Album
ORDER BY release_date DESC, title
LIMIT 10;

SELECT 'Q3: albums on same label as elliot smith ' AS query;
EXPLAIN ANALYZE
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

SELECT 'Q4: ambient techno albums by artist' AS query;
EXPLAIN ANALYZE
WITH ambient_techno_albums AS (
    SELECT al.id AS album_id, al.title, al.release_date, al.label_id, ar.id AS artist_id
    FROM Album AS al
    LEFT JOIN Album_Artist AS aa ON aa.album_id = al.id
    LEFT JOIN Artist AS ar ON ar.id = aa.artist_id
    LEFT JOIN Genre_Album AS ag ON ag.album_id = al.id
    LEFT JOIN Genre AS g ON g.id = ag.genre_id
    WHERE g.genre_name = 'ambient techno'
)
SELECT DISTINCT ar.name AS artist_name, COUNT(ata.album_id) AS ambient_techno_album_count
FROM Artist AS ar
JOIN Album_Artist AS aa ON aa.artist_id = ar.id
JOIN ambient_techno_albums AS ata ON ata.album_id = aa.album_id
GROUP BY ar.name;

SELECT 'Q5: multi-listen albums' AS query;
EXPLAIN ANALYZE
WITH multi_listen_albums AS (
    SELECT Album.id AS album_id, Album.title, Album.release_date
    FROM Album
    LEFT JOIN Listening_Instance AS li ON li.album_id = Album.id
    GROUP BY Album.id
    HAVING COUNT(li.user_id) > 1
)
SELECT mla.album_id, mla.title, mla.release_date, ar.name AS artist_name, AVG(r.score) AS average_rating, COUNT(li.user_id) AS listen_count
FROM multi_listen_albums AS mla
LEFT JOIN Album_Artist AS aa ON aa.album_id = mla.album_id
LEFT JOIN Artist AS ar ON ar.id = aa.artist_id
LEFT JOIN Rating AS r ON r.album_id = mla.album_id
LEFT JOIN Listening_Instance AS li ON li.album_id = mla.album_id
GROUP BY mla.album_id, mla.title, mla.release_date, ar.name
ORDER BY AVG(r.score) DESC, COUNT(li.user_id) DESC
LIMIT 5;

SELECT 'Q5.5: multi-listen albums revisited' AS query;
EXPLAIN ANALYZE
WITH listen_counts AS (
    SELECT album_id, COUNT(*) AS listen_count
    FROM Listening_Instance
    GROUP BY album_id
    HAVING COUNT(*) > 1
)
SELECT li.album_id, li.listen_count, al.title, ar.name AS artist_name, AVG(r.score) AS average_rating
FROM listen_counts as li JOIN Album AS al ON al.id = li.album_id
JOIN Album_Artist AS aa ON aa.album_id = li.album_id
JOIN Artist AS ar ON ar.id = aa.artist_id
JOIN Rating AS r ON r.album_id = li.album_id
GROUP BY li.album_id, li.listen_count, al.title, ar.name
LIMIT 5;

SHOW INDEX FROM Album;

SHOW INDEX FROM Artist;

SHOW INDEX FROM Album_Artist;

SHOW INDEX FROM Genre_Album;

SHOW INDEX FROM Listening_Instance;

SHOW INDEX FROM Rating;

SHOW INDEX FROM User;

-- Run the experiment and save the output to baseline.txt
    -- docker exec -i music-mysql mysql --raw -uroot -pexample music \
    -- < physical-design/experiment.sql > physical-design/baseline.txt