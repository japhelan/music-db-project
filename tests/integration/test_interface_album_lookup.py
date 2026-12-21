import pytest

from interface.queries import build_album_lookup_query


@pytest.mark.integration
def test_album_lookup_filters_and_pages_duplicate_releases(mysql_engine):
    with mysql_engine.begin() as conn:
        conn.exec_driver_sql(
            "INSERT INTO Artist (id, name) VALUES "
            "(1, 'The Beatles'), (2, 'Guest'), (3, 'Other Artist')"
        )
        conn.exec_driver_sql(
            "INSERT INTO Album (id, title, first_release_date) VALUES (%s, %s, %s)",
            [(album_id, "Revolver", "1966-08-05") for album_id in range(1, 57)],
        )
        conn.exec_driver_sql(
            "INSERT INTO Album_Artist (artist_id, album_id) VALUES (%s, %s)",
            [(1, album_id) for album_id in range(1, 56)]
            + [(2, 1), (3, 56)],
        )

        def find(offset, artist="The Beatles"):
            sql, params = build_album_lookup_query(
                "Revolver", artist_text=artist, limit=50, offset=offset
            )
            return conn.exec_driver_sql(sql, tuple(params)).mappings().all()

        first_page = find(0)
        second_page = find(50)
        assert len(first_page) == 50
        assert len(second_page) == 5
        assert {row["id"] for row in first_page + second_page} == set(range(1, 56))
        assert any(row["artist"] == "Guest, The Beatles" for row in first_page + second_page)
        assert [row["id"] for row in find(0, "Other Artist")] == [56]
        assert find(0, "No match") == []
