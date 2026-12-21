-- Example queries for using the database
-- An Album is a release group: one row per album, however many times it was
-- released. first_release_date is its earliest known release date, and
-- first_release_date_precision shows which parts of that date the source gave.
-- Release holds each specific issue with its own label, country and date.

-- Find all albums by The Beatles
SELECT *
FROM Album AS al
LEFT JOIN Album_Artist AS aa ON aa.album_id = al.id
LEFT JOIN Artist AS ar ON ar.id = aa.artist_id
WHERE ar.name = 'The Beatles';

-- Find 10 Most Recent Dream Pop Albums
SELECT al.title, al.first_release_date, al.first_release_date_precision,
       ar.name AS artist_name
FROM Album AS al
LEFT JOIN Album_Artist AS aa ON aa.album_id = al.id
LEFT JOIN Artist AS ar ON ar.id = aa.artist_id
LEFT JOIN Genre_Album AS ag ON ag.album_id = al.id
LEFT JOIN Genre AS g ON g.id = ag.genre_id
WHERE g.genre_name = 'dream pop'
ORDER BY al.first_release_date DESC
LIMIT 10;


-- Find albums released on labels that released elliot smith albums
WITH elliott_smith_labels AS (
    SELECT DISTINCT rel.label_id
    FROM Album AS al
    JOIN Album_Artist AS aa ON aa.album_id = al.id
    JOIN Artist AS ar ON ar.id = aa.artist_id
    JOIN `Release` AS rel ON rel.album_id = al.id
    WHERE ar.name = 'Elliott Smith' AND rel.label_id IS NOT NULL
)
SELECT DISTINCT al.id AS album_id, ar.name AS artist_name, al.title,
       al.first_release_date, al.first_release_date_precision, rel.label_id
FROM `Release` AS rel
JOIN Album AS al ON al.id = rel.album_id
LEFT JOIN Album_Artist AS aa ON aa.album_id = al.id
LEFT JOIN Artist AS ar ON ar.id = aa.artist_id
WHERE rel.label_id IN (
    SELECT label_id
    FROM elliott_smith_labels
);

-- Find label with most releases

SELECT rel.label_id, l.name, COUNT(*) AS release_count
FROM `Release` AS rel
JOIN Label AS l ON l.id = rel.label_id
WHERE l.name <> '[no label]'
GROUP BY rel.label_id, l.name
ORDER BY release_count DESC
LIMIT 1;

-- Find artists who have released an ambient techno album (and how many)
WITH ambient_techno_albums AS (
    SELECT al.id AS album_id, al.title, al.first_release_date, ar.id AS artist_id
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

-- get album count by first release year from 1980-1990

WITH release_counts AS (
    SELECT 
        EXTRACT(YEAR FROM al.first_release_date) AS release_year,
        COUNT(*) OVER (
            PARTITION BY EXTRACT(YEAR FROM al.first_release_date)
        ) AS release_count_by_year
    FROM Album AS al
    WHERE EXTRACT(YEAR FROM al.first_release_date) BETWEEN 1980 AND 1990
)
SELECT *
FROM release_counts
GROUP BY release_year
ORDER BY release_count_by_year DESC;

-- Find users with largest libraries

SELECT u.id, u.name, COUNT(li.album_id) AS library_size
FROM Library_Instance AS li
JOIN User AS u ON u.id = li.user_id
GROUP BY u.id, u.name
ORDER BY library_size DESC
LIMIT 5;

-- Find Albums with highest rating
WITH multi_listen_albums AS (
    SELECT Album.id AS album_id, Album.title, Album.first_release_date,
           Album.first_release_date_precision
    FROM Album
    LEFT JOIN Listening_Instance AS li ON li.album_id = Album.id
    GROUP BY Album.id
    HAVING COUNT(li.user_id) > 1
)
SELECT mla.album_id, mla.title, mla.first_release_date, mla.first_release_date_precision,
       ar.name AS artist_name, AVG(r.score) AS average_rating, COUNT(li.user_id) AS listen_count
FROM multi_listen_albums AS mla
LEFT JOIN Album_Artist AS aa ON aa.album_id = mla.album_id
LEFT JOIN Artist AS ar ON ar.id = aa.artist_id
LEFT JOIN Rating AS r ON r.album_id = mla.album_id
LEFT JOIN Listening_Instance AS li ON li.album_id = mla.album_id
GROUP BY mla.album_id, mla.title, mla.first_release_date, mla.first_release_date_precision, ar.name
ORDER BY AVG(r.score) DESC, COUNT(li.user_id) DESC
LIMIT 5;

-- Find the most listened to album (in the database) from the UK

WITH uk_albums AS (
    SELECT al.id AS album_id, al.title, al.first_release_date, al.first_release_date_precision,
           ar.name AS artist_name
    FROM Album AS al
    LEFT JOIN Album_Artist AS aa ON aa.album_id = al.id
    LEFT JOIN Artist AS ar ON ar.id = aa.artist_id
    WHERE ar.country_id = 'GB'
)
SELECT ua.album_id, ua.title, ua.first_release_date, ua.first_release_date_precision,
       ua.artist_name, COUNT(li.user_id) AS listen_count
FROM Listening_Instance as li
LEFT JOIN uk_albums AS ua ON ua.album_id = li.album_id
WHERE ua.album_id IS NOT NULL
GROUP BY ua.album_id, ua.title, ua.first_release_date, ua.first_release_date_precision,
         ua.artist_name
ORDER BY COUNT(li.user_id) DESC
LIMIT 5;
