from interface.queries import build_search_query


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
    assert "LIMIT %s OFFSET %s" in sql
    assert params == [25, 0]
