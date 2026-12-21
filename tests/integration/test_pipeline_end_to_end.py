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


@pytest.mark.integration
def test_migrations_preserve_existing_users_and_release_dates(mysql_engine, tmp_path):
    with mysql_engine.begin() as conn:
        conn.exec_driver_sql("CREATE DATABASE legacy_music")
    legacy_engine = create_engine(mysql_engine.url.set(database="legacy_music"))
    try:
        with legacy_engine.begin() as conn:
            conn.exec_driver_sql(
                "CREATE TABLE `User` (id INT NOT NULL AUTO_INCREMENT PRIMARY KEY, "
                "name VARCHAR(50) NOT NULL, email VARCHAR(100) NOT NULL UNIQUE)"
            )
            conn.exec_driver_sql(
                "INSERT INTO `User` (name, email) VALUES ('Legacy', 'legacy@example.com')"
            )
            conn.exec_driver_sql(
                "CREATE TABLE Album (id INT NOT NULL AUTO_INCREMENT PRIMARY KEY, "
                "title VARCHAR(255) NOT NULL, label_id INT, release_date DATE, "
                "musicbrainz_id CHAR(36) UNIQUE)"
            )
            conn.exec_driver_sql(
                "INSERT INTO Album (title, release_date, musicbrainz_id) "
                "VALUES ('Legacy', '2018-01-01', 'legacy-album')"
            )
        apply_schema(legacy_engine, DATABASE_DIR)
        apply_schema(legacy_engine, DATABASE_DIR)
        with legacy_engine.connect() as conn:
            row = conn.exec_driver_sql(
                "SELECT name, email, password_hash FROM `User`"
            ).mappings().one()
            album = conn.exec_driver_sql(
                "SELECT release_date, release_date_precision FROM Album"
            ).mappings().one()
        assert dict(row) == {
            "name": "Legacy", "email": "legacy@example.com", "password_hash": None,
        }
        assert album["release_date"] == date(2018, 1, 1)
        assert album["release_date_precision"] is None

        chunk = tmp_path / "legacy-album.jsonl"
        chunk.write_text(
            json.dumps({"id": "legacy-album", "title": "Legacy", "date": "2018"}),
            encoding="utf-8",
        )
        load_chunk(legacy_engine, chunk)
        with legacy_engine.connect() as conn:
            album = conn.exec_driver_sql(
                "SELECT release_date, release_date_precision FROM Album"
            ).mappings().one()
        assert album["release_date"] == date(2018, 1, 1)
        assert album["release_date_precision"] == "year"
    finally:
        legacy_engine.dispose()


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
                text("SELECT COUNT(*) FROM Album WHERE musicbrainz_id LIKE 'album-%'")
            ).scalar_one()
            == 6
        )
        assert (
            connection.execute(text("SELECT COUNT(*) FROM Listening_Instance")).scalar_one()
            == summary["listening_instances"]
            > 0
        )
