from datetime import date

import pytest
from sqlalchemy import text

from include.synthetic_data import populate


@pytest.mark.integration
def test_populate_loads_consistent_rows_and_is_rerunnable(mysql_engine):
    with mysql_engine.begin() as connection:
        connection.execute(text("INSERT IGNORE INTO Genre (id, genre_name) VALUES (1, 'rock')"))
        for i in range(1, 31):
            connection.execute(
                text("INSERT IGNORE INTO Album (id, title, first_release_date) VALUES (:i, :t, '2018-06-01')"),
                {"i": 1000 + i, "t": f"Synthetic Album {i}"},
            )
            connection.execute(
                text("INSERT IGNORE INTO Genre_Album (genre_id, album_id) VALUES (1, :i)"),
                {"i": 1000 + i},
            )

    kwargs = dict(
        users=5, avg_library=8, avg_listens=25, seed=3, today=date(2026, 1, 1)
    )
    first = populate(mysql_engine, **kwargs)
    second = populate(mysql_engine, **kwargs)
    assert first == second

    with mysql_engine.connect() as connection:
        def count(sql):
            return connection.execute(text(sql)).scalar_one()

        assert count("SELECT COUNT(*) FROM `User` WHERE email LIKE '%@synthetic.example'") == 5
        assert count("SELECT COUNT(*) FROM Library_Instance") == second["library_instances"]
        assert count("SELECT COUNT(*) FROM Listening_Instance") == second["listening_instances"]
        assert count("SELECT COUNT(*) FROM Rating") == second["ratings"] > 0
        assert (
            count(
                "SELECT COUNT(*) FROM Rating r JOIN Listening_Instance li "
                "ON li.user_id = r.user_id AND li.album_id = r.album_id "
                "AND li.first_listen WHERE r.date_rated < DATE(li.first_listened_at)"
            )
            == 0
        )
        assert (
            count(
                "SELECT COUNT(*) FROM Listening_Instance "
                "WHERE first_listen AND listened_at <> first_listened_at"
            )
            == 0
        )
        assert (
            count(
                "SELECT COUNT(*) FROM (SELECT user_id, album_id FROM Listening_Instance "
                "WHERE first_listen GROUP BY user_id, album_id HAVING COUNT(*) > 1) d"
            )
            == 0
        )
