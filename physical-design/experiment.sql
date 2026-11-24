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

SHOW INDEX FROM Album;
SHOW INDEX FROM Artist;

-- Run the experiment and save the output to baseline.txt
    -- docker exec -i music-mysql mysql --raw -uroot -pexample music \
    -- < physical-design/experiment.sql > physical-design/baseline.txt