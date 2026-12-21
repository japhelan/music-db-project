from interface.queries import (
    DELETE_LIBRARY_INSTANCE,
    LIBRARY_HISTORY,
    UPSERT_LIBRARY_INSTANCE,
    ALBUM_LISTENING_COUNT,
    INSERT_LISTENING_INSTANCE,
    LISTENING_HISTORY,
    OPTION_QUERIES,
    UPSERT_RATING,
    EXISTING_FIRST_LISTEN,
    MOVE_FIRST_LISTEN,
    build_album_lookup_query,
    build_search_query,
)


def test_build_search_query_uses_parameters_for_filters():
    sql, params = build_search_query(
        search_text="blue",
        genre_ids=[3, 7],
        country_ids=["US", "GB"],
        label_ids=[2],
        year_start=2018,
        year_end=2020,
        min_rating=4,
        limit=25,
        offset=25,
    )

    assert "%s" in sql
    assert "LIMIT %s OFFSET %s" in sql
    assert "blue" not in sql
    assert params == [
        "%blue%",
        "%blue%",
        3,
        7,
        "US",
        "GB",
        2,
        "2018-01-01",
        "2020-12-31",
        4,
        25,
        25,
    ]


def test_build_search_query_has_safe_defaults():
    sql, params = build_search_query()

    assert "WHERE 1 = 1" in sql
    assert "AS countries" in sql
    assert "JOIN Country c ON c.id = ar.country_id" in sql
    assert "LIMIT %s OFFSET %s" in sql
    assert params == [25, 0]


def test_search_returns_one_row_per_album_and_filters_labels_through_releases():
    sql, _ = build_search_query(label_ids=[2])

    assert "ORDER BY al.first_release_date DESC" in sql
    assert "AS release_count" in sql
    assert "rel.label_id IN (%s)" in sql
    assert "al.label_id" not in sql
    assert "al.release_date" not in sql


def test_album_lookup_is_limited_and_parameterized():
    sql, params = build_album_lookup_query(
        " blue ", limit=20, offset=40, artist_text=" Miles "
    )

    assert "UNION" in sql
    assert "WHERE title LIKE %s" in sql
    assert "WHERE ar.name LIKE %s" in sql
    assert "filter_ar.name LIKE %s" in sql
    assert "LIMIT %s OFFSET %s" in sql
    assert "blue" not in sql
    assert "Miles" not in sql
    assert params == ["%blue%", "%blue%", "%Miles%", 20, 40]


def test_album_lookup_without_artist_filter():
    sql, params = build_album_lookup_query("Revolver")
    assert "filter_ar.name LIKE %s" not in sql
    assert params == ["%Revolver%", "%Revolver%", 50, 0]


def test_listening_queries_are_parameterized():
    assert "VALUES (%s, %s, %s, %s, %s, %s)" in INSERT_LISTENING_INSTANCE
    assert "WHERE album_id = %s" in ALBUM_LISTENING_COUNT
    assert "LIMIT %s" in LISTENING_HISTORY
    assert "FROM Medium" in OPTION_QUERIES["mediums"]


def test_country_lookup_only_includes_countries_with_artists():
    country_query = OPTION_QUERIES["countries"]
    assert "JOIN Artist ar ON ar.country_id = c.id" in country_query


def test_genre_lookup_only_includes_used_genres():
    genre_query = OPTION_QUERIES["genres"]
    assert "JOIN Genre_Album" in genre_query
    assert "SELECT DISTINCT" in genre_query


def test_listen_count_and_first_listen_columns():
    sql, _ = build_search_query()
    assert "AS listen_count" in sql
    assert "li.first_listen" in LISTENING_HISTORY
    assert "li.first_listened_at" in LISTENING_HISTORY
    assert "AS artist" in LISTENING_HISTORY
    assert "li.user_id = %s" in LISTENING_HISTORY
    assert "AS listen_number" in LISTENING_HISTORY
    assert "AS total_listens" in LISTENING_HISTORY
    assert "first_listen = TRUE" in EXISTING_FIRST_LISTEN
    assert "id <> %s" in MOVE_FIRST_LISTEN


def test_rating_is_upserted_per_user_and_album():
    assert "INSERT INTO Rating" in UPSERT_RATING
    assert "ON DUPLICATE KEY UPDATE" in UPSERT_RATING
    assert "r.score AS rating" in LISTENING_HISTORY


def test_library_queries_use_parameters():
    assert "ON DUPLICATE KEY UPDATE" in UPSERT_LIBRARY_INSTANCE
    assert UPSERT_LIBRARY_INSTANCE.count("%s") == 4
    assert "FROM Library_Instance" in LIBRARY_HISTORY
    assert LIBRARY_HISTORY.count("%s") == 2


def test_delete_library_instance_targets_single_row():
    assert "WHERE id = %s AND user_id = %s" in DELETE_LIBRARY_INSTANCE
