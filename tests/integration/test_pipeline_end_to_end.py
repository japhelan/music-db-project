import io
import json
import tarfile
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

from include.database_setup import apply_schema
from include.streaming_etl import load_chunk, stage_chunks
from include.synthetic_data import populate

DATABASE_DIR = Path("database")


def release(index, year):
    return {
        "id": f"album-{index}",
        "title": f"Album {index}",
        "date": f"{year}-03-01",
        "country": "US",
        "release-group": {
            "id": f"group-{index // 2}",
            "title": f"Group {index // 2}",
            "primary-type": "Album",
        },
        "artist-credit": [
            {"name": "Artist", "artist": {"id": "artist-1", "name": "Artist"}}
        ],
        "label-info": [{"label": {"id": "label-1", "name": "Sub Pop"}}],
        "genres": [{"name": "rock"}],
    }


@pytest.mark.integration
def test_apply_schema_is_rerunnable(mysql_engine):
    first = apply_schema(mysql_engine, DATABASE_DIR)
    second = apply_schema(mysql_engine, DATABASE_DIR)

    assert first == second
    assert first[0] == "schema.sql"
    assert len(first) > 1
    with mysql_engine.connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM Medium")).scalar_one() == 10
        assert (
            connection.execute(
                text(
                    "SELECT COUNT(*) FROM information_schema.STATISTICS "
                    "WHERE TABLE_SCHEMA = DATABASE() AND INDEX_NAME = 'idx_album_release_date'"
                )
            ).scalar_one()
            == 1
        )


LEGACY_ALBUM = """
CREATE TABLE IF NOT EXISTS Album (
    id INT NOT NULL AUTO_INCREMENT,
    title VARCHAR(255) NOT NULL,
    label_id INT,
    release_date DATE,
    musicbrainz_id CHAR(36) UNIQUE,
    PRIMARY KEY (id),
    FOREIGN KEY (label_id) REFERENCES Label(id)
)
"""


def legacy_schema_statements():
    """The current schema, but with the old one-row-per-release Album table."""
    statements = []
    for statement in (DATABASE_DIR / "schema.sql").read_text(encoding="utf-8").split(";"):
        statement = statement.strip()
        if not statement or "TABLE IF NOT EXISTS `Release`" in statement:
            continue
        statements.append(
            LEGACY_ALBUM if "TABLE IF NOT EXISTS Album (" in statement else statement
        )
    return statements


@pytest.mark.integration
def test_migration_converts_release_grain_database_and_resets_user_activity(
    mysql_engine, tmp_path
):
    with mysql_engine.begin() as conn:
        conn.exec_driver_sql("CREATE DATABASE legacy_music")
    legacy_engine = create_engine(mysql_engine.url.set(database="legacy_music"))
    try:
        with legacy_engine.begin() as conn:
            for statement in legacy_schema_statements():
                conn.exec_driver_sql(statement)
            conn.exec_driver_sql(
                "INSERT INTO `User` (id, name, email, password_hash) "
                "VALUES (1, 'Legacy', 'legacy@example.com', 'hash')"
            )
            conn.exec_driver_sql("INSERT INTO Label (id, name, musicbrainz_id) VALUES (1, 'Sub Pop', 'l-1')")
            conn.exec_driver_sql(
                "INSERT INTO Album (id, title, label_id, release_date, musicbrainz_id) VALUES "
                "(1, 'Legacy', 1, '2018-01-01', 'legacy-album'), "
                "(2, 'Legacy (reissue)', 1, '2019-05-05', 'legacy-reissue')"
            )
            conn.exec_driver_sql("INSERT INTO Artist (id, name) VALUES (1, 'Artist')")
            conn.exec_driver_sql("INSERT INTO Genre (id, genre_name) VALUES (1, 'rock')")
            conn.exec_driver_sql(
                "INSERT INTO Album_Artist (artist_id, album_id) VALUES (1, 1), (1, 2)"
            )
            conn.exec_driver_sql("INSERT INTO Genre_Album (genre_id, album_id) VALUES (1, 1)")
            conn.exec_driver_sql(
                "INSERT INTO Library_Instance (user_id, album_id, date_added) "
                "VALUES (1, 1, '2020-01-01')"
            )
            conn.exec_driver_sql(
                "INSERT INTO Rating (score, user_id, album_id, date_rated) "
                "VALUES (5, 1, 1, '2020-01-01')"
            )
            conn.exec_driver_sql(
                "INSERT INTO Listening_Instance (user_id, album_id, listened_at) "
                "VALUES (1, 1, '2020-01-01 10:00:00')"
            )

        apply_schema(legacy_engine, DATABASE_DIR)

        def one(sql):
            with legacy_engine.connect() as conn:
                return conn.exec_driver_sql(sql).all()

        assert one("SELECT email, password_hash FROM `User`") == [
            ("legacy@example.com", "hash")
        ]
        assert one(
            "SELECT id, title, label_id, release_date, album_id, musicbrainz_id "
            "FROM `Release` ORDER BY id"
        ) == [
            (1, "Legacy", 1, date(2018, 1, 1), None, "legacy-album"),
            (2, "Legacy (reissue)", 1, date(2019, 5, 5), None, "legacy-reissue"),
        ]
        for table in (
            "Album", "Album_Artist", "Genre_Album",
            "Library_Instance", "Rating", "Listening_Instance",
        ):
            assert one(f"SELECT COUNT(*) FROM {table}") == [(0,)], table
        assert dict(
            one(
                "SELECT TABLE_NAME, REFERENCED_TABLE_NAME FROM information_schema.KEY_COLUMN_USAGE "
                "WHERE TABLE_SCHEMA = DATABASE() AND COLUMN_NAME = 'album_id' "
                "AND REFERENCED_TABLE_NAME IS NOT NULL"
            )
        ) == {
            table: "Album"
            for table in (
                "Release", "Album_Artist", "Genre_Album",
                "Library_Instance", "Rating", "Listening_Instance",
            )
        }
        assert {
            tuple(row)
            for row in one(
                "SELECT TABLE_NAME, INDEX_NAME FROM information_schema.STATISTICS "
                "WHERE TABLE_SCHEMA = DATABASE() AND INDEX_NAME LIKE 'idx_%%release%%'"
            )
        } == {
            ("Album", "idx_album_release_date"),
            ("Album", "idx_album_release_title"),
            ("Release", "idx_release_release_date"),
        }

        # Reloading the dump links the preserved release rows to their albums.
        chunk = tmp_path / "legacy-album.jsonl"
        chunk.write_text(
            json.dumps(
                {
                    "id": "legacy-album",
                    "title": "Legacy",
                    "date": "2018",
                    "release_group": {"id": "legacy-group", "title": "Legacy"},
                }
            ),
            encoding="utf-8",
        )
        load_chunk(legacy_engine, chunk)
        album_id = one("SELECT id FROM Album WHERE musicbrainz_id = 'legacy-group'")[0][0]
        assert one(
            "SELECT id, album_id, release_date_precision FROM `Release` ORDER BY id"
        ) == [(1, album_id, "year"), (2, None, None)]

        # Once converted, rerunning the migrations must not reset new activity again.
        with legacy_engine.begin() as conn:
            conn.exec_driver_sql(
                "INSERT INTO Library_Instance (user_id, album_id, date_added) "
                "VALUES (1, %s, '2021-01-01')",
                (album_id,),
            )
        apply_schema(legacy_engine, DATABASE_DIR)
        assert one("SELECT COUNT(*) FROM Library_Instance") == [(1,)]
        assert one("SELECT COUNT(*) FROM Album") == [(1,)]
        assert one("SELECT COUNT(*) FROM `Release` WHERE album_id IS NOT NULL") == [(1,)]
    finally:
        legacy_engine.dispose()


@pytest.mark.integration
def test_migration_resumes_after_stopping_between_rename_and_rebuild(mysql_engine):
    with mysql_engine.begin() as conn:
        conn.exec_driver_sql("CREATE DATABASE interrupted_music")
    engine = create_engine(mysql_engine.url.set(database="interrupted_music"))
    try:
        with engine.begin() as conn:
            for statement in legacy_schema_statements():
                conn.exec_driver_sql(statement)
            conn.exec_driver_sql(
                "INSERT INTO Album (id, title, release_date, musicbrainz_id) "
                "VALUES (1, 'Legacy', '2018-01-01', 'legacy-album')"
            )
            # The state migration 008 leaves if it stops right after renaming.
            conn.exec_driver_sql(
                "DROP TABLE Listening_Instance, Library_Instance, Rating, "
                "Album_Artist, Genre_Album"
            )
            conn.exec_driver_sql("RENAME TABLE Album TO `Release`")

        apply_schema(engine, DATABASE_DIR)

        with engine.connect() as conn:
            assert conn.exec_driver_sql(
                "SELECT title, release_date, album_id FROM `Release`"
            ).all() == [("Legacy", date(2018, 1, 1), None)]
            assert conn.exec_driver_sql(
                "SELECT COUNT(*) FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'Album' "
                "AND COLUMN_NAME = 'first_release_date'"
            ).scalar_one() == 1
            assert {
                row[0]
                for row in conn.exec_driver_sql(
                    "SELECT TABLE_NAME FROM information_schema.KEY_COLUMN_USAGE "
                    "WHERE TABLE_SCHEMA = DATABASE() AND COLUMN_NAME = 'album_id' "
                    "AND REFERENCED_TABLE_NAME = 'Album'"
                )
            } == {
                "Release", "Album_Artist", "Genre_Album",
                "Library_Instance", "Rating", "Listening_Instance",
            }
    finally:
        engine.dispose()


@pytest.mark.integration
def test_pipeline_end_to_end_from_archive_to_synthetic_data(mysql_engine, tmp_path):
    payload = "\n".join(
        json.dumps(release(i, 2018 if i <= 6 else 2019)) for i in range(1, 9)
    ).encode()
    archive = tmp_path / "release.tar.xz"
    with tarfile.open(archive, "w:xz") as tar:
        info = tarfile.TarInfo("mbdump/release")
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))

    apply_schema(mysql_engine, DATABASE_DIR)
    manifest = stage_chunks(
        archive,
        tmp_path / "run",
        chunk_size=4,
        date_range=("2018-01-01", "2018-12-31"),
    )
    for chunk in manifest["chunks"]:
        result = load_chunk(mysql_engine, Path(chunk["path"]))
        assert result["expected"] == result["found"]
    summary = populate(
        mysql_engine,
        users=3,
        avg_library=3,
        avg_listens=10,
        seed=1,
        today=date(2026, 1, 1),
    )

    with mysql_engine.connect() as connection:
        assert (
            connection.execute(
                text("SELECT COUNT(*) FROM `Release` WHERE musicbrainz_id LIKE 'album-%'")
            ).scalar_one()
            == 6
        )
        assert (
            connection.execute(
                text("SELECT COUNT(*) FROM Album WHERE musicbrainz_id LIKE 'group-%'")
            ).scalar_one()
            == 4
        )
        assert (
            connection.execute(text("SELECT COUNT(*) FROM Listening_Instance")).scalar_one()
            == summary["listening_instances"]
            > 0
        )
