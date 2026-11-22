SET @table_schema = DATABASE();

SET @idx_exists = (
    SELECT COUNT(*)
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = @table_schema
      AND TABLE_NAME = 'Album'
      AND INDEX_NAME = 'idx_album_release_date'
);
SET @statement = IF(
    @idx_exists = 0,
    'ALTER TABLE Album ADD INDEX idx_album_release_date (release_date)',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @idx_exists = (
    SELECT COUNT(*)
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = @table_schema
      AND TABLE_NAME = 'Album_Artist'
      AND INDEX_NAME = 'idx_album_artist_album_id'
);
SET @statement = IF(
    @idx_exists = 0,
    'ALTER TABLE Album_Artist ADD INDEX idx_album_artist_album_id (album_id)',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @idx_exists = (
    SELECT COUNT(*)
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = @table_schema
      AND TABLE_NAME = 'Genre_Album'
      AND INDEX_NAME = 'idx_genre_album_album_id'
);
SET @statement = IF(
    @idx_exists = 0,
    'ALTER TABLE Genre_Album ADD INDEX idx_genre_album_album_id (album_id)',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @idx_exists = (
    SELECT COUNT(*)
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = @table_schema
      AND TABLE_NAME = 'Rating'
      AND INDEX_NAME = 'idx_rating_album_id'
);
SET @statement = IF(
    @idx_exists = 0,
    'ALTER TABLE Rating ADD INDEX idx_rating_album_id (album_id)',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @idx_exists = (
    SELECT COUNT(*)
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = @table_schema
      AND TABLE_NAME = 'Library_Instance'
      AND INDEX_NAME = 'idx_library_instance_user_id'
);
SET @statement = IF(
    @idx_exists = 0,
    'ALTER TABLE Library_Instance ADD INDEX idx_library_instance_user_id (user_id)',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @idx_exists = (
    SELECT COUNT(*)
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = @table_schema
      AND TABLE_NAME = 'Listening_Instance'
      AND INDEX_NAME = 'idx_listening_instance_user_id'
);
SET @statement = IF(
    @idx_exists = 0,
    'ALTER TABLE Listening_Instance ADD INDEX idx_listening_instance_user_id (user_id, listened_at)',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @idx_exists = (
    SELECT COUNT(*)
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = @table_schema
      AND TABLE_NAME = 'Listening_Instance'
      AND INDEX_NAME = 'idx_listening_instance_medium_id'
);
SET @statement = IF(
    @idx_exists = 0,
    'ALTER TABLE Listening_Instance ADD INDEX idx_listening_instance_medium_id (medium_id)',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;

UPDATE Album_Artist SET is_primary = FALSE WHERE is_primary IS NULL;
UPDATE Genre_Album SET is_primary = FALSE WHERE is_primary IS NULL;

ALTER TABLE Album_Artist
    MODIFY is_primary BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE Genre_Album
    MODIFY is_primary BOOLEAN NOT NULL DEFAULT FALSE;
