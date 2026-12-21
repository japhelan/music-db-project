from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from threading import Barrier

import pymysql
import pytest

from interface import services
from include.synthetic_data import populate
from interface.queries import (
    DELETE_LIBRARY_INSTANCE,
    LIBRARY_HISTORY,
    LISTENING_HISTORY,
    build_search_query,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def app_db(mysql_engine, monkeypatch):
    url = mysql_engine.url
    monkeypatch.setattr(
        services,
        "get_connection",
        lambda: pymysql.connect(
            host=url.host,
            port=url.port,
            user=url.username,
            password=url.password,
            database=url.database,
            cursorclass=pymysql.cursors.DictCursor,
        ),
    )
    with mysql_engine.begin() as conn:
        conn.exec_driver_sql("INSERT IGNORE INTO Album (id, title) VALUES (1, 'Album')")
    return mysql_engine


def test_accounts_cannot_claim_legacy_users_and_support_duplicate_names(app_db):
    with app_db.begin() as conn:
        conn.exec_driver_sql(
            "INSERT INTO `User` (name, email) VALUES ('Legacy', 'legacy@example.com')"
        )
    assert services.authenticate("legacy@example.com", "any password here") is None
    with pytest.raises(pymysql.err.IntegrityError):
        services.register_user("Legacy", "legacy@example.com", "password long enough")
    with pytest.raises(ValueError, match="reserved"):
        services.register_user("User", "user@SYNTHETIC.EXAMPLE", "password long enough")

    services.register_user("Same Name", "one@example.com", "first secure password")
    services.register_user("Same Name", "two@example.com", "second secure password")
    first = services.authenticate("one@example.com", "first secure password")
    second = services.authenticate("two@example.com", "second secure password")
    assert first["id"] != second["id"]
    assert services.authenticate("one@example.com", "wrong password") is None
    assert services.authenticate("unknown@example.com", "first secure password") is None
    with app_db.connect() as conn:
        stored = conn.exec_driver_sql(
            "SELECT password_hash FROM `User` WHERE id = %s", (first["id"],)
        ).scalar_one()
    assert stored != "first secure password"
    assert stored.startswith("$argon2")


def test_listening_rolls_back_and_personal_queries_are_scoped(app_db):
    services.register_user("User", "user@example.com", "a long enough password")
    services.register_user("Other", "other@example.com", "another long password")
    first = services.authenticate("user@example.com", "a long enough password")["id"]
    other = services.authenticate("other@example.com", "another long password")["id"]
    first_time = datetime(2026, 1, 1)
    services.record_listening(first, 1, first_time, None, True, 4)
    services.record_listening(other, 1, first_time, None, True, None)

    with pytest.raises(pymysql.err.OperationalError, match="Check constraint"):
        services.record_listening(first, 1, datetime(2026, 2, 1), None, True, 6)

    with app_db.begin() as conn:
        history = conn.exec_driver_sql(LISTENING_HISTORY, (first, 100)).mappings().all()
        assert len(history) == 1
        assert history[0]["first_listen"] == 1
        assert history[0]["first_listened_at"] == first_time
        assert history[0]["rating"] == 4
        conn.exec_driver_sql(
            "INSERT INTO Library_Instance (user_id, album_id, date_added) "
            "VALUES (%s, 1, '2026-01-01'), (%s, 1, '2026-01-01')",
            (first, other),
        )
        other_library = conn.exec_driver_sql(LIBRARY_HISTORY, (other, 100)).mappings().one()
        assert (
            conn.exec_driver_sql(DELETE_LIBRARY_INSTANCE, (other_library["id"], first)).rowcount
            == 0
        )
        assert len(conn.exec_driver_sql(LIBRARY_HISTORY, (other, 100)).all()) == 1


def test_concurrent_first_listens_leave_only_one_flag(app_db):
    services.register_user("User", "race@example.com", "password long enough")
    user_id = services.authenticate("race@example.com", "password long enough")["id"]
    barrier = Barrier(2)

    def submit(day):
        barrier.wait(timeout=10)
        services.record_listening(user_id, 1, datetime(2026, 1, day), None, True, None)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(submit, (1, 2)))
    with app_db.connect() as conn:
        rows = conn.exec_driver_sql(
            "SELECT listened_at, first_listen, first_listened_at "
            "FROM Listening_Instance WHERE user_id = %s", (user_id,)
        ).mappings().all()
    assert len(rows) == 2
    first = [row for row in rows if row["first_listen"]]
    assert len(first) == 1
    assert all(row["first_listened_at"] == first[0]["listened_at"] for row in rows)


def test_synthetic_refresh_preserves_authenticated_user_matching_database_collation(app_db):
    email = "real@syntheti\u00e7.example"
    services.register_user("Real", email, "password long enough")
    user_id = services.authenticate(email, "password long enough")["id"]
    services.record_listening(user_id, 1, datetime(2026, 1, 1), None, True, 4)
    with app_db.connect() as conn:
        assert conn.exec_driver_sql(
            "SELECT email LIKE %s FROM `User` WHERE id = %s",
            ("%@synthetic.example", user_id),
        ).scalar_one() == 1
    populate(app_db, users=1, avg_library=0, avg_listens=0, seed=1, today=date(2026, 1, 1))
    with app_db.connect() as conn:
        assert conn.exec_driver_sql(
            "SELECT COUNT(*) FROM `User` WHERE id = %s", (user_id,)
        ).scalar_one() == 1
        assert len(conn.exec_driver_sql(LISTENING_HISTORY, (user_id, 100)).all()) == 1


def test_documented_database_grants_support_app_operations(app_db, monkeypatch):
    with app_db.begin() as conn:
        conn.exec_driver_sql(
            "CREATE USER 'music_app_test'@'%%' IDENTIFIED BY 'test-only-password'"
        )
        for table in (
            "Country", "Label", "Medium", "Genre", "Artist", "Album", "Release",
            "Album_Artist", "Genre_Album",
        ):
            conn.exec_driver_sql(f"GRANT SELECT ON music.`{table}` TO 'music_app_test'@'%%'")
        for table in ("User", "Rating", "Listening_Instance"):
            conn.exec_driver_sql(
                f"GRANT SELECT, INSERT, UPDATE ON music.`{table}` TO 'music_app_test'@'%%'"
            )
        conn.exec_driver_sql(
            "GRANT SELECT, INSERT, UPDATE, DELETE ON music.Library_Instance "
            "TO 'music_app_test'@'%%'"
        )
    url = app_db.url
    monkeypatch.setattr(
        services,
        "get_connection",
        lambda: pymysql.connect(
            host=url.host, port=url.port, user="music_app_test",
            password="test-only-password", database=url.database,
            cursorclass=pymysql.cursors.DictCursor,
        ),
    )
    services.register_user("Restricted", "restricted@example.com", "password long enough")
    user_id = services.authenticate("restricted@example.com", "password long enough")["id"]
    services.record_listening(user_id, 1, datetime(2026, 1, 1), None, True, 4)
    with services.get_connection() as conn:
        with conn.cursor() as cursor:
            sql, params = build_search_query()
            cursor.execute(sql, params)
            cursor.execute(LISTENING_HISTORY, (user_id, 100))
            assert len(cursor.fetchall()) == 1
            with pytest.raises(pymysql.err.OperationalError, match="denied"):
                cursor.execute("CREATE TABLE unauthorized (id INT)")
