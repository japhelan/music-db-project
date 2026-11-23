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
            al.release_date,
            l.name AS label,
            (
                SELECT GROUP_CONCAT(DISTINCT ar.name ORDER BY ar.name SEPARATOR ', ')
                FROM Album_Artist aa
                JOIN Artist ar ON ar.id = aa.artist_id
                WHERE aa.album_id = al.id
            ) AS artists,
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
            ) AS average_rating
        FROM Album al
        LEFT JOIN Label l ON l.id = al.label_id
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
        sql += f" AND al.label_id IN ({placeholders})"
        params.extend(label_ids)

    if year_start is not None:
        sql += " AND al.release_date >= %s"
        params.append(f"{year_start}-01-01")

    if year_end is not None:
        sql += " AND al.release_date <= %s"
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
        ORDER BY al.release_date DESC, al.title ASC
        LIMIT %s OFFSET %s
    """
    params.extend((limit, offset))
    return sql, params


OPTION_QUERIES = {
    "genres": "SELECT id, genre_name FROM Genre ORDER BY genre_name",
    "countries": "SELECT id, name FROM Country ORDER BY name",
    "labels": "SELECT id, name FROM Label ORDER BY name",
}
