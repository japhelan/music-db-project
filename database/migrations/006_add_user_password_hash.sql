SET @column_exists = (
    SELECT COUNT(*)
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'User'
      AND COLUMN_NAME = 'password_hash'
);
SET @statement = IF(
    @column_exists = 0,
    'ALTER TABLE `User` ADD COLUMN password_hash VARCHAR(255) NULL',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;
