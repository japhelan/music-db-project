SET @unique_exists = (
    SELECT COUNT(*)
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'Medium'
      AND INDEX_NAME = 'uq_medium_name'
);
SET @add_unique = IF(
    @unique_exists = 0,
    'ALTER TABLE Medium ADD UNIQUE INDEX uq_medium_name (name)',
    'SELECT 1'
);
PREPARE migration FROM @add_unique;
EXECUTE migration;
DEALLOCATE PREPARE migration;

INSERT IGNORE INTO Medium (name) VALUES
    ('CD'), ('Digital Media'), ('Vinyl'), ('12" Vinyl'), ('7" Vinyl'),
    ('Cassette'), ('DVD'), ('Blu-ray'), ('SACD'), ('Other');
