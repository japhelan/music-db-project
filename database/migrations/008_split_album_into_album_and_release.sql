-- Album becomes one row per MusicBrainz release group, and the old release-grain
-- rows move to Release. Databases created from schema.sql already have this shape.
--
-- Converting an older database RESETS all user activity (ratings, library entries
-- and listening history) and the album relationship tables, because they reference
-- release ids that cannot be mapped to release groups. User accounts are kept.
-- Converted Release rows keep a NULL album_id until the pipeline reloads them.

SET @legacy = (
    SELECT COUNT(*)
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'Album'
      AND COLUMN_NAME = 'label_id'
);

-- The empty Release table that schema.sql just created points at the old Album.
SET @statement = IF(
    @legacy > 0,
    'DROP TABLE IF EXISTS Listening_Instance, Library_Instance, Rating, Album_Artist, Genre_Album, `Release`',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @statement = IF(@legacy > 0, 'RENAME TABLE Album TO `Release`', 'SELECT 1');
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @idx_exists = (
    SELECT COUNT(*)
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'Release'
      AND INDEX_NAME = 'idx_album_release_date'
);
SET @statement = IF(
    @idx_exists > 0,
    'ALTER TABLE `Release` RENAME INDEX idx_album_release_date TO idx_release_release_date',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @idx_exists = (
    SELECT COUNT(*)
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'Release'
      AND INDEX_NAME = 'idx_album_release_title'
);
SET @statement = IF(
    @idx_exists > 0,
    'ALTER TABLE `Release` DROP INDEX idx_album_release_title',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;

CREATE TABLE IF NOT EXISTS Album (
    id INT NOT NULL AUTO_INCREMENT,
    title VARCHAR(255) NOT NULL,
    primary_type VARCHAR(50),
    first_release_date DATE,
    first_release_date_precision ENUM('year', 'month', 'day'),
    musicbrainz_id CHAR(36) UNIQUE,
    PRIMARY KEY (id)
);

SET @column_exists = (
    SELECT COUNT(*)
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'Release'
      AND COLUMN_NAME = 'album_id'
);
SET @statement = IF(
    @column_exists = 0,
    'ALTER TABLE `Release` ADD COLUMN album_id INT NULL, ADD CONSTRAINT fk_release_album FOREIGN KEY (album_id) REFERENCES Album(id)',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @column_exists = (
    SELECT COUNT(*)
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'Release'
      AND COLUMN_NAME = 'country_id'
);
SET @statement = IF(
    @column_exists = 0,
    'ALTER TABLE `Release` ADD COLUMN country_id CHAR(2) NULL, ADD CONSTRAINT fk_release_country FOREIGN KEY (country_id) REFERENCES Country(id)',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @column_exists = (
    SELECT COUNT(*)
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'Release'
      AND COLUMN_NAME = 'release_date_precision'
);
SET @statement = IF(
    @column_exists = 0,
    'ALTER TABLE `Release` ADD COLUMN release_date_precision ENUM(''year'', ''month'', ''day'') NULL',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;

CREATE TABLE IF NOT EXISTS Album_Artist (
    artist_id INT NOT NULL,
    album_id INT NOT NULL,
    is_primary BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (artist_id, album_id),
    FOREIGN KEY (artist_id) REFERENCES Artist(id),
    FOREIGN KEY (album_id) REFERENCES Album(id)
);

CREATE TABLE IF NOT EXISTS Genre_Album (
    genre_id INT NOT NULL,
    album_id INT NOT NULL,
    is_primary BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (genre_id, album_id),
    FOREIGN KEY (genre_id) REFERENCES Genre(id),
    FOREIGN KEY (album_id) REFERENCES Album(id)
);

CREATE TABLE IF NOT EXISTS Rating (
    id INT NOT NULL AUTO_INCREMENT,
    score INT NOT NULL,
    user_id INT NOT NULL,
    album_id INT NOT NULL,
    date_rated DATE NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (user_id, album_id),
    FOREIGN KEY (user_id) REFERENCES `User`(id),
    FOREIGN KEY (album_id) REFERENCES Album(id),
    CHECK (score >= 1 AND score <= 5)
);

CREATE TABLE IF NOT EXISTS Library_Instance (
    id INT NOT NULL AUTO_INCREMENT,
    user_id INT NOT NULL,
    album_id INT NOT NULL,
    date_added DATE NOT NULL,
    is_favorite BOOL NOT NULL DEFAULT FALSE,
    PRIMARY KEY (id),
    UNIQUE (user_id, album_id),
    FOREIGN KEY (user_id) REFERENCES `User`(id),
    FOREIGN KEY (album_id) REFERENCES Album(id)
);

CREATE TABLE IF NOT EXISTS Listening_Instance (
    id INT NOT NULL AUTO_INCREMENT,
    user_id INT NOT NULL,
    album_id INT NOT NULL,
    listened_at DATETIME NOT NULL,
    medium_id INT,
    first_listen BOOLEAN,
    first_listened_at DATETIME,
    PRIMARY KEY (id),
    FOREIGN KEY (user_id) REFERENCES `User`(id),
    FOREIGN KEY (album_id) REFERENCES Album(id),
    FOREIGN KEY (medium_id) REFERENCES Medium(id)
);

SET @idx_exists = (
    SELECT COUNT(*)
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'Album'
      AND INDEX_NAME = 'idx_album_release_date'
);
SET @statement = IF(
    @idx_exists = 0,
    'ALTER TABLE Album ADD INDEX idx_album_release_date (first_release_date)',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @idx_exists = (
    SELECT COUNT(*)
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'Album'
      AND INDEX_NAME = 'idx_album_release_title'
);
SET @statement = IF(
    @idx_exists = 0,
    'CREATE INDEX idx_album_release_title ON Album (first_release_date DESC, title ASC)',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @idx_exists = (
    SELECT COUNT(*)
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'Release'
      AND INDEX_NAME = 'idx_release_release_date'
);
SET @statement = IF(
    @idx_exists = 0,
    'ALTER TABLE `Release` ADD INDEX idx_release_release_date (release_date)',
    'SELECT 1'
);
PREPARE migration FROM @statement;
EXECUTE migration;
DEALLOCATE PREPARE migration;

SET @idx_exists = (
    SELECT COUNT(*)
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE()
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

SET @idx_exists = (
    SELECT COUNT(*)
    FROM information_schema.STATISTICS
    WHERE TABLE_SCHEMA = DATABASE()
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
