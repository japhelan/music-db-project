SET @table_schema = DATABASE();

-- The Album indexes below only apply to the release-grain Album table, which
-- migration 008 renames to Release. Treat them as present once Album has moved
-- to release groups, where migration 008 creates its own indexes.
SET @album_is_release_grain = (
    SELECT COUNT(*)
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = @table_schema
      AND TABLE_NAME = 'Album'
      AND COLUMN_NAME = 'release_date'
);

-- creates index on release_date 
SET @idx_exists = (
    SELECT COUNT(*)
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = @table_schema
      AND TABLE_NAME = 'Album'
      AND INDEX_NAME = 'idx_album_release_date'
) + (@album_is_release_grain = 0);
SET @statement = IF(
    @idx_exists = 0,
    'ALTER TABLE Album ADD INDEX idx_album_release_date (release_date)',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;

-- create artist name index
SET @idx_exists = (
    SELECT COUNT(*)
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = @table_schema
      AND TABLE_NAME = 'Artist'
      AND INDEX_NAME = 'idx_artist_name'
);
SET @statement = IF(
    @idx_exists = 0,
    'ALTER TABLE Artist ADD INDEX idx_artist_name (name)',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;

-- composite index on user_id, date_added, and id (library instance)
SET @idx_exists = (
    SELECT COUNT(*)
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = @table_schema
      AND TABLE_NAME = 'Library_Instance'
      AND INDEX_NAME = 'idx_library_instance_user_id'
);
SET @statement = IF(
    @idx_exists = 0,
    'ALTER TABLE Library_Instance ADD INDEX idx_library_instance_user_id (user_id, date_added, id)',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;

-- listening instance listened_at composite index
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

-- odd index for q2
SET @idx_exists = (
    SELECT COUNT(*)
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = @table_schema
      AND TABLE_NAME = 'Album'
      AND INDEX_NAME = 'idx_album_release_title'
) + (@album_is_release_grain = 0);
SET @statement = IF(
    @idx_exists = 0,
    'CREATE INDEX idx_album_release_title ON Album (release_date DESC, title ASC)',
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
