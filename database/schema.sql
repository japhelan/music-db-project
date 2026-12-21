CREATE TABLE IF NOT EXISTS Country (
    id CHAR(2) NOT NULL,
    name VARCHAR(50) NOT NULL,
    PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS Label (
    id INT NOT NULL AUTO_INCREMENT,
    name VARCHAR(50) NOT NULL,
    musicbrainz_id CHAR(36) UNIQUE,
    PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS Medium (
    id INT NOT NULL AUTO_INCREMENT,
    name VARCHAR(50) NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (name)
);

CREATE TABLE IF NOT EXISTS Genre (
    id INT NOT NULL AUTO_INCREMENT,
    genre_name VARCHAR(100) NOT NULL UNIQUE,
    PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS `User` (
    id INT NOT NULL AUTO_INCREMENT,
    name VARCHAR(50) NOT NULL,
    email VARCHAR(100) NOT NULL UNIQUE,
    password_hash VARCHAR(255),
    PRIMARY KEY (id)
);

CREATE TABLE IF NOT EXISTS Artist (
    id INT NOT NULL AUTO_INCREMENT,
    name VARCHAR(100) NOT NULL,
    musicbrainz_id CHAR(36) UNIQUE,
    dob DATE,
    country_id CHAR(2),
    PRIMARY KEY (id),
    FOREIGN KEY (country_id) REFERENCES Country(id)
);

-- An album is a MusicBrainz release group: one row per album, however many
-- times it was released. first_release_date is the earliest known release date.
CREATE TABLE IF NOT EXISTS Album (
    id INT NOT NULL AUTO_INCREMENT,
    title VARCHAR(255) NOT NULL,
    primary_type VARCHAR(50),
    first_release_date DATE,
    first_release_date_precision ENUM('year', 'month', 'day'),
    musicbrainz_id CHAR(36) UNIQUE,
    PRIMARY KEY (id)
);

-- A specific issue of an album (country, label, date). album_id is only NULL
-- for releases converted from an older database until the pipeline reloads them.
CREATE TABLE IF NOT EXISTS `Release` (
    id INT NOT NULL AUTO_INCREMENT,
    album_id INT,
    title VARCHAR(255) NOT NULL,
    label_id INT,
    country_id CHAR(2),
    release_date DATE,
    release_date_precision ENUM('year', 'month', 'day'),
    musicbrainz_id CHAR(36) UNIQUE,
    PRIMARY KEY (id),
    FOREIGN KEY (album_id) REFERENCES Album(id),
    FOREIGN KEY (label_id) REFERENCES Label(id),
    FOREIGN KEY (country_id) REFERENCES Country(id)
);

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

INSERT IGNORE INTO Medium (name) VALUES
    ('CD'), ('Digital Media'), ('Vinyl'), ('12" Vinyl'), ('7" Vinyl'),
    ('Cassette'), ('DVD'), ('Blu-ray'), ('SACD'), ('Other');
