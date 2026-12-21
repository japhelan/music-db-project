-- Only applies to the release-grain Album table that migration 008 renames to
-- Release. The new Album table gets its precision column from schema.sql.
SET @column_exists = (
    SELECT COUNT(*)
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'Album'
      AND COLUMN_NAME = 'release_date_precision'
) + (
    SELECT COUNT(*) = 0
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'Album'
      AND COLUMN_NAME = 'release_date'
);
SET @statement = IF(
    @column_exists = 0,
    'ALTER TABLE Album ADD COLUMN release_date_precision ENUM(''year'', ''month'', ''day'') NULL',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;
