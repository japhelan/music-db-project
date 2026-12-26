def build_search_query(
    *,
    search_text="",
    genre_ids=None,
    country_ids=None,
    label_ids=None,
    year_start=None,
    year_end=None,
    min_rating=None,
    limit=25,
    offset=0,
):
    sql = """
        SELECT
            al.id AS album_id,
            al.title,
            al.primary_type,
            al.first_release_date,
            al.first_release_date_precision,
            (
                SELECT COUNT(*)
                FROM `Release` rel
                WHERE rel.album_id = al.id
            ) AS release_count,
            (
                SELECT GROUP_CONCAT(DISTINCT l.name ORDER BY l.name SEPARATOR ', ')
                FROM `Release` rel
                JOIN Label l ON l.id = rel.label_id
                WHERE rel.album_id = al.id
            ) AS labels,
            (
                SELECT GROUP_CONCAT(DISTINCT ar.name ORDER BY ar.name SEPARATOR ', ')
                FROM Album_Artist aa
                JOIN Artist ar ON ar.id = aa.artist_id
                WHERE aa.album_id = al.id
            ) AS artists,
            (
                SELECT GROUP_CONCAT(DISTINCT c.name ORDER BY c.name SEPARATOR ', ')
                FROM Album_Artist aa
                JOIN Artist ar ON ar.id = aa.artist_id
                JOIN Country c ON c.id = ar.country_id
                WHERE aa.album_id = al.id
            ) AS countries,
            (
                SELECT GROUP_CONCAT(DISTINCT g.genre_name
                                      ORDER BY g.genre_name SEPARATOR ', ')
                FROM Genre_Album ga
                JOIN Genre g ON g.id = ga.genre_id
                WHERE ga.album_id = al.id
            ) AS genres,
            (
                SELECT ROUND(AVG(r.score), 2)
                FROM Rating r
                WHERE r.album_id = al.id
            ) AS average_rating,
            (
                SELECT COUNT(*)
                FROM Listening_Instance li
                WHERE li.album_id = al.id
            ) AS listen_count
        FROM Album al
        WHERE 1 = 1
    """
    params = []

    search_text = search_text.strip()
    if search_text:
        sql += """
            AND (
                al.title LIKE %s
                OR EXISTS (
                    SELECT 1
                    FROM Album_Artist aa
                    JOIN Artist ar ON ar.id = aa.artist_id
                    WHERE aa.album_id = al.id
                      AND ar.name LIKE %s
                )
            )
        """
        params.extend((f"%{search_text}%", f"%{search_text}%"))

    if genre_ids:
        placeholders = ", ".join(["%s"] * len(genre_ids))
        sql += f"""
            AND EXISTS (
                SELECT 1 FROM Genre_Album ga
                WHERE ga.album_id = al.id
                  AND ga.genre_id IN ({placeholders})
            )
        """
        params.extend(genre_ids)

    if country_ids:
        placeholders = ", ".join(["%s"] * len(country_ids))
        sql += f"""
            AND EXISTS (
                SELECT 1
                FROM Album_Artist aa
                JOIN Artist ar ON ar.id = aa.artist_id
                WHERE aa.album_id = al.id
                  AND ar.country_id IN ({placeholders})
            )
        """
        params.extend(country_ids)

    if label_ids:
        placeholders = ", ".join(["%s"] * len(label_ids))
        sql += f"""
            AND EXISTS (
                SELECT 1 FROM `Release` rel
                WHERE rel.album_id = al.id
                  AND rel.label_id IN ({placeholders})
            )
        """
        params.extend(label_ids)

    if year_start is not None:
        sql += " AND al.first_release_date >= %s"
        params.append(f"{year_start}-01-01")

    if year_end is not None:
        sql += " AND al.first_release_date <= %s"
        params.append(f"{year_end}-12-31")

    if min_rating is not None:
        sql += """
            AND (
                SELECT AVG(r.score)
                FROM Rating r
                WHERE r.album_id = al.id
            ) >= %s
        """
        params.append(min_rating)

    sql += """
        ORDER BY al.first_release_date DESC, al.title ASC
        LIMIT %s OFFSET %s
    """
    params.extend((limit, offset))
    return sql, params


OPTION_QUERIES = {
    "genres": """
        SELECT DISTINCT g.id, g.genre_name
        FROM Genre g
        JOIN Genre_Album ga ON ga.genre_id = g.id
        JOIN Album al ON al.id = ga.album_id
        ORDER BY g.genre_name
    """,
    "countries": """
        SELECT DISTINCT c.id, c.name
        FROM Country c
        JOIN Artist ar ON ar.country_id = c.id
        ORDER BY c.name
    """,
    "labels": "SELECT id, name FROM Label ORDER BY name",
    "mediums": "SELECT id, name FROM Medium ORDER BY name",
}

INSERT_LISTENING_INSTANCE = """
    INSERT INTO Listening_Instance
        (user_id, album_id, listened_at, medium_id,
         first_listen, first_listened_at)
    VALUES (%s, %s, %s, %s, %s, %s)
"""

LISTENING_HISTORY = """
    SELECT
        li.id,
        u.name AS user,
        al.title AS album,
        (
            SELECT GROUP_CONCAT(DISTINCT ar.name ORDER BY ar.name SEPARATOR ', ')
            FROM Album_Artist aa
            JOIN Artist ar ON ar.id = aa.artist_id
            WHERE aa.album_id = li.album_id
        ) AS artist,
        li.listened_at,
        COALESCE(m.name, 'Unknown') AS medium,
        li.first_listen,
        li.first_listened_at,
        ROW_NUMBER() OVER (
            PARTITION BY li.user_id, li.album_id
            ORDER BY li.listened_at, li.id
        ) AS listen_number,
        COUNT(*) OVER (
            PARTITION BY li.user_id, li.album_id
        ) AS total_listens,
        r.score AS rating
    FROM Listening_Instance li
    JOIN `User` u ON u.id = li.user_id
    JOIN Album al ON al.id = li.album_id
    LEFT JOIN Medium m ON m.id = li.medium_id
    LEFT JOIN Rating r ON r.user_id = li.user_id AND r.album_id = li.album_id
    WHERE li.user_id = %s
    ORDER BY li.listened_at DESC
    LIMIT %s
"""

# Date of the listen currently flagged as the user's first listen of an album.
EXISTING_FIRST_LISTEN = """
    SELECT first_listened_at
    FROM Listening_Instance
    WHERE user_id = %s AND album_id = %s AND first_listen = TRUE
    ORDER BY listened_at, id
    LIMIT 1
"""

# When a new listen is marked as the first one, the earlier flag moves to it.
MOVE_FIRST_LISTEN = """
    UPDATE Listening_Instance
    SET first_listen = FALSE,
        first_listened_at = %s
    WHERE user_id = %s AND album_id = %s AND id <> %s
"""

UPSERT_RATING = """
    INSERT INTO Rating (score, user_id, album_id, date_rated)
    VALUES (%s, %s, %s, %s)
    ON DUPLICATE KEY UPDATE score = VALUES(score), date_rated = VALUES(date_rated)
"""

ALBUM_LISTENING_COUNT = """
    SELECT COUNT(*) AS listening_count
    FROM Listening_Instance
    WHERE album_id = %s
"""

# Library_Instance is unique per (user, album); re-adding updates the favorite flag.
UPSERT_LIBRARY_INSTANCE = """
    INSERT INTO Library_Instance (user_id, album_id, date_added, is_favorite)
    VALUES (%s, %s, %s, %s)
    ON DUPLICATE KEY UPDATE is_favorite = VALUES(is_favorite)
"""

ALBUM_LIBRARY_COUNT = """
    SELECT COUNT(*) AS library_count
    FROM Library_Instance
    WHERE album_id = %s
"""

LIBRARY_HISTORY = """
    SELECT
        lib.id,
        u.name AS user,
        al.title AS album,
        (
            SELECT GROUP_CONCAT(DISTINCT ar.name ORDER BY ar.name SEPARATOR ', ')
            FROM Album_Artist aa
            JOIN Artist ar ON ar.id = aa.artist_id
            WHERE aa.album_id = lib.album_id
        ) AS artist,
        lib.date_added,
        lib.is_favorite,
        (
            SELECT COUNT(*)
            FROM Listening_Instance li
            WHERE li.user_id = lib.user_id AND li.album_id = lib.album_id
        ) AS total_listens,
        r.score AS rating
    FROM Library_Instance lib
    JOIN `User` u ON u.id = lib.user_id
    JOIN Album al ON al.id = lib.album_id
    LEFT JOIN Rating r ON r.user_id = lib.user_id AND r.album_id = lib.album_id
    WHERE lib.user_id = %s
    ORDER BY lib.date_added DESC, lib.id DESC
    LIMIT %s
"""

DELETE_LIBRARY_INSTANCE = """
    DELETE FROM Library_Instance
    WHERE id = %s AND user_id = %s
"""


ALBUM_DETAIL = """
    SELECT
        al.id,
        al.title,
        al.primary_type,
        al.first_release_date,
        al.first_release_date_precision,
        al.musicbrainz_id,
        (
            SELECT GROUP_CONCAT(DISTINCT ar.name ORDER BY ar.name SEPARATOR ', ')
            FROM Album_Artist aa
            JOIN Artist ar ON ar.id = aa.artist_id
            WHERE aa.album_id = al.id
        ) AS artists,
        (
            SELECT GROUP_CONCAT(DISTINCT g.genre_name ORDER BY g.genre_name SEPARATOR ', ')
            FROM Genre_Album ga
            JOIN Genre g ON g.id = ga.genre_id
            WHERE ga.album_id = al.id
        ) AS genres,
        (SELECT ROUND(AVG(r.score), 2) FROM Rating r WHERE r.album_id = al.id)
            AS average_rating,
        (SELECT COUNT(*) FROM Rating r WHERE r.album_id = al.id) AS rating_count,
        (SELECT COUNT(*) FROM Listening_Instance li WHERE li.album_id = al.id)
            AS listen_count,
        (SELECT COUNT(*) FROM Library_Instance lib WHERE lib.album_id = al.id)
            AS library_count
    FROM Album al
    WHERE al.id = %s
"""

ALBUM_RELEASES = """
    SELECT
        rel.id,
        rel.title,
        rel.release_date,
        rel.release_date_precision,
        c.name AS country,
        l.name AS label,
        rel.musicbrainz_id
    FROM `Release` rel
    LEFT JOIN Country c ON c.id = rel.country_id
    LEFT JOIN Label l ON l.id = rel.label_id
    WHERE rel.album_id = %s
    ORDER BY rel.release_date IS NULL, rel.release_date, rel.id
"""

# Parameters: (user_id, album_id) repeated for each of the four subqueries.
USER_ALBUM_ACTIVITY = """
    SELECT
        (SELECT r.score FROM Rating r
         WHERE r.user_id = %s AND r.album_id = %s) AS rating,
        (SELECT COUNT(*) FROM Listening_Instance li
         WHERE li.user_id = %s AND li.album_id = %s) AS listen_count,
        (SELECT lib.is_favorite FROM Library_Instance lib
         WHERE lib.user_id = %s AND lib.album_id = %s) AS is_favorite,
        (SELECT COUNT(*) FROM Library_Instance lib
         WHERE lib.user_id = %s AND lib.album_id = %s) AS in_library
"""
