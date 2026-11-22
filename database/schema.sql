USE music;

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
    PRIMARY KEY (id)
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

CREATE TABLE IF NOT EXISTS Album (  
    id INT NOT NULL AUTO_INCREMENT,
    title VARCHAR(100) NOT NULL,
    label_id INT,
    release_date DATE,
    musicbrainz_id CHAR(36) UNIQUE,
    PRIMARY KEY (id),
    FOREIGN KEY (label_id) REFERENCES Label(id)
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
    PRIMARY KEY (id),
    FOREIGN KEY (user_id) REFERENCES `User`(id),
    FOREIGN KEY (album_id) REFERENCES Album(id),
    FOREIGN KEY (medium_id) REFERENCES Medium(id)
);

CREATE INDEX idx_album_release_date ON Album (release_date);
CREATE INDEX idx_album_artist_album_id ON Album_Artist (album_id);
CREATE INDEX idx_genre_album_album_id ON Genre_Album (album_id);
CREATE INDEX idx_rating_album_id ON Rating (album_id);
CREATE INDEX idx_library_instance_user_id ON Library_Instance (user_id);
CREATE INDEX idx_listening_instance_user_id ON Listening_Instance (user_id, listened_at);