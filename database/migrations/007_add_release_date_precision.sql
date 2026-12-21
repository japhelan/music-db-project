SET @column_exists = (
    SELECT COUNT(*)
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'Album'
      AND COLUMN_NAME = 'release_date_precision'
);
SET @statement = IF(
    @column_exists = 0,
    'ALTER TABLE Album ADD COLUMN release_date_precision ENUM(''year'', ''month'', ''day'') NULL',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;
