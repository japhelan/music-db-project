SET @column_exists = (
    SELECT COUNT(*)
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'Listening_Instance'
      AND COLUMN_NAME = 'first_listen'
);
SET @statement = IF(
    @column_exists = 0,
    'ALTER TABLE Listening_Instance ADD COLUMN first_listen BOOLEAN NULL',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @column_exists = (
    SELECT COUNT(*)
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'Listening_Instance'
      AND COLUMN_NAME = 'first_listened_at'
);
SET @statement = IF(
    @column_exists = 0,
    'ALTER TABLE Listening_Instance ADD COLUMN first_listened_at DATETIME NULL',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;

UPDATE Listening_Instance li
JOIN (
    SELECT
        id,
        MIN(listened_at) OVER (PARTITION BY user_id, album_id) AS first_at,
        ROW_NUMBER() OVER (
            PARTITION BY user_id, album_id
            ORDER BY listened_at, id
        ) AS listen_rank
    FROM Listening_Instance
) f ON f.id = li.id
SET li.first_listened_at = f.first_at,
    li.first_listen = (f.listen_rank = 1);
