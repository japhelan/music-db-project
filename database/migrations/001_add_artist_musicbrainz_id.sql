SET @column_exists = (
    SELECT COUNT(*)
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'Artist'
      AND COLUMN_NAME = 'musicbrainz_id'
);
SET @add_column = IF(
    @column_exists = 0,
    'ALTER TABLE Artist ADD COLUMN musicbrainz_id CHAR(36) NULL',
    'SELECT 1'
);
PREPARE migration FROM @add_column;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @index_exists = (
    SELECT COUNT(*)
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'Artist'
      AND INDEX_NAME = 'uq_artist_musicbrainz_id'
);
SET @add_index = IF(
    @index_exists = 0,
    'ALTER TABLE Artist ADD UNIQUE INDEX uq_artist_musicbrainz_id (musicbrainz_id)',
    'SELECT 1'
);
PREPARE migration FROM @add_index;
EXECUTE migration;
DEALLOCATE PREPARE migration;
