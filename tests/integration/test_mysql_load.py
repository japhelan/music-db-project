from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine, text
from testcontainers.community.mysql import MySqlContainer

from airflow.models import DagBag
from include.etl import transform_records

DAG_ID = "music_releases_test_etl"


@pytest.fixture(scope="module")
def mysql_engine():
    with MySqlContainer(
        "mysql:8",
        dbname="music",
        dialect="pymysql",
        username="root",
        root_password="test",
        password="test",
    ) as mysql:
        url = mysql.get_connection_url()
        engine = create_engine(url)
        schema = Path("database/schema.sql").read_text(encoding="utf-8")
        with engine.begin() as connection:
            for statement in schema.split(";"):
                if statement.strip():
                    connection.execute(text(statement))
        yield engine
        engine.dispose()


@pytest.fixture(scope="module")
def dag():
    dag_bag = DagBag(dag_folder="dags", include_examples=False)
    assert not dag_bag.import_errors, dag_bag.import_errors
    return dag_bag.dags[DAG_ID]


@pytest.fixture
def records():
    return [
        {
            "id": "album-1",
            "title": "A",
            "date": "2018",
            "country": "US",
            "country_name": "United States",
            "artist_credits": [
                {"artist": {"id": "artist-1", "name": "Artist One"}},
                {"artist": {"id": "artist-2", "name": "Artist Two"}},
            ],
            "labels": [{"id": "label-1", "name": "Sub Pop"}],
            "genres": ["rock", "pop"],
        }
    ]


def call_load_tasks(dag, mysql_engine, result):
    class Hook:
        def get_sqlalchemy_engine(self):
            return mysql_engine

    load_dimensions = dag.get_task("load_dimensions").python_callable
    load_albums = dag.get_task("load_albums").python_callable
    load_relationships = dag.get_task("load_relationships").python_callable

    with patch.dict(
        load_dimensions.__globals__, {"MySqlHook": lambda mysql_conn_id: Hook()}
    ):
        load_dimensions(
            result["country_list"],
            result["label_list"],
            result["artist_list"],
            result["genre_list"],
        )

    with patch.dict(
        load_albums.__globals__, {"MySqlHook": lambda mysql_conn_id: Hook()}
    ):
        load_albums(result["album_list"])

    with patch.dict(
        load_relationships.__globals__,
        {"MySqlHook": lambda mysql_conn_id: Hook()},
    ):
        load_relationships(
            result["album_artist_list"],
            result["genre_album_list"],
        )


@pytest.mark.integration
def test_load_is_idempotent_and_resolves_foreign_keys(dag, mysql_engine, records):
    result = transform_records(records)

    call_load_tasks(dag, mysql_engine, result)
    call_load_tasks(dag, mysql_engine, result)

    with mysql_engine.connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM Album")).scalar_one() == 1
        assert connection.execute(text("SELECT COUNT(*) FROM Artist")).scalar_one() == 2
        assert (
            connection.execute(text("SELECT COUNT(*) FROM Album_Artist")).scalar_one()
            == 2
        )
        assert (
            connection.execute(text("SELECT COUNT(*) FROM Genre_Album")).scalar_one()
            == 2
        )

        album_label = connection.execute(
            text("""
                SELECT Label.musicbrainz_id
                FROM Album
                JOIN Label ON Label.id = Album.label_id
                WHERE Album.musicbrainz_id = :mbid
            """),
            {"mbid": "album-1"},
        ).scalar_one()
        assert album_label == "label-1"


@pytest.mark.integration
def test_dimension_load_rolls_back_as_one_transaction(dag, mysql_engine):
    load_dimensions = dag.get_task("load_dimensions").python_callable

    class Hook:
        def get_sqlalchemy_engine(self):
            return mysql_engine

    country = [{"id": "ZZ", "name": "Rollback Country"}]
    artist = [
        {
            "name": "Artist",
            "musicbrainz_id": "artist-roll-back",
            "country_id": "XX",
        }
    ]

    with patch.dict(
        load_dimensions.__globals__,
        {"MySqlHook": lambda mysql_conn_id: Hook()},
    ):
        with pytest.raises(Exception):
            load_dimensions(country, [], artist, [])

    with mysql_engine.connect() as connection:
        assert (
            connection.execute(
                text("SELECT COUNT(*) FROM Country WHERE id = 'ZZ'")
            ).scalar_one()
            == 0
        )


@pytest.mark.integration
def test_artist_migration_is_rerunnable(mysql_engine):
    migration = Path("database/migrations/001_add_artist_musicbrainz_id.sql")
    sql = migration.read_text(encoding="utf-8")

    for _ in range(2):
        with mysql_engine.begin() as connection:
            for statement in sql.split(";"):
                if statement.strip():
                    connection.execute(text(statement))

    with mysql_engine.connect() as connection:
        column_count = connection.execute(text("""
            SELECT COUNT(*)
                FROM information_schema.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'Artist'
                  AND COLUMN_NAME = 'musicbrainz_id'
            """)).scalar_one()
        index_count = connection.execute(text("""
                SELECT COUNT(DISTINCT INDEX_NAME)
                FROM information_schema.STATISTICS
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'Artist'
                  AND INDEX_NAME = 'uq_artist_musicbrainz_id'
            """)).scalar_one()

    assert column_count == 1
    assert index_count == 1


@pytest.mark.integration
def test_schema_migration_is_rerunnable(mysql_engine):
    migration = Path(
        "database/migrations/002_add_indexes_and_relationship_constraints.sql"
    )
    sql = migration.read_text(encoding="utf-8")

    for _ in range(2):
        with mysql_engine.begin() as connection:
            for statement in sql.split(";"):
                if statement.strip():
                    connection.execute(text(statement))

    with mysql_engine.connect() as connection:
        bridge_constraints = connection.execute(text("""
                SELECT TABLE_NAME, COLUMN_NAME, IS_NULLABLE, COLUMN_DEFAULT
                FROM information_schema.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME IN ('Album_Artist', 'Genre_Album')
                  AND COLUMN_NAME = 'is_primary'
            """)).all()
        index_count = connection.execute(text("""
                SELECT COUNT(DISTINCT INDEX_NAME)
                FROM information_schema.STATISTICS
                WHERE TABLE_SCHEMA = DATABASE()
                  AND INDEX_NAME IN (
                    'idx_album_release_date',
                    'idx_album_artist_album_id',
                    'idx_genre_album_album_id',
                    'idx_rating_album_id',
                    'idx_library_instance_user_id',
                    'idx_listening_instance_user_id'
                  )
            """)).scalar_one()

    assert len(bridge_constraints) == 2
    assert all(row.IS_NULLABLE == "NO" for row in bridge_constraints)
    assert index_count == 6
