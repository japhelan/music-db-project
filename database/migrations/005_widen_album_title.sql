SET @current_length = (
    SELECT CHARACTER_MAXIMUM_LENGTH
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'Album'
      AND COLUMN_NAME = 'title'
);
SET @statement = IF(
    @current_length < 255,
    'ALTER TABLE Album MODIFY title VARCHAR(255) NOT NULL',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;
