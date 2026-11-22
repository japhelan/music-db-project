"""Tests for the normalized MusicBrainz Airflow ETL DAG."""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from airflow.models import DagBag

DAG_ID = "music_releases_test_etl"


@pytest.fixture(scope="module")
def dag():
    dag_bag = DagBag(dag_folder="dags/exampledag.py", include_examples=False)
    assert not dag_bag.import_errors, dag_bag.import_errors
    return dag_bag.dags[DAG_ID]


@pytest.fixture
def records():
    return [
        {
            "id": "album-1",
            "title": "A",
            "date": "2018-01-01",
            "country": "US",
            "country_name": "United States",
            "artist_credits": [
                {"artist": {"id": "artist-1", "name": "Artist One"}},
                {"artist": {"id": "artist-2", "name": "Artist Two"}},
            ],
            "labels": [{"id": "label-1", "name": "Sub Pop"}],
            "genres": ["rock", "pop"],
        },
        {
            "id": "album-2",
            "title": "B",
            "date": "2018",
            "country": "GB",
            "country_name": "United Kingdom",
            "artist_credits": [
                {"artist": {"id": "artist-1", "name": "Artist One"}},
            ],
            "labels": [{"id": "label-1", "name": "Sub Pop"}],
            "genres": ["rock"],
        },
        {
            "id": "album-3",
            "title": "C",
            "date": None,
            "country": None,
            "country_name": None,
            "artist_credits": [],
            "labels": [],
            "genres": [],
        },
    ]


@pytest.fixture
def mock_hook_cls(dag):
    load = dag.get_task("load_dimensions").python_callable
    with patch.dict(load.__globals__, {"MySqlHook": MagicMock()}):
        yield load.__globals__["MySqlHook"]


def test_tar_is_the_primary_extract_task(dag):
    extract = dag.get_task("extract_tar").python_callable
    transform = dag.get_task("transform_data")

    assert callable(extract)
    assert transform.upstream_task_ids >= {"extract_tar"}


def test_transform_normalizes_dimensions_and_relationships(dag, records):
    transform = dag.get_task("transform_data").python_callable
    result = transform(records)

    assert result["genre_list"] == ["pop", "rock"]
    assert result["country_list"] == [
        {"id": "GB", "name": "United Kingdom"},
        {"id": "US", "name": "United States"},
    ]
    assert result["label_list"] == [{"name": "Sub Pop", "musicbrainz_id": "label-1"}]
    assert result["artist_list"] == [
        {
            "name": "Artist One",
            "musicbrainz_id": "artist-1",
            "country_id": None,
        },
        {
            "name": "Artist Two",
            "musicbrainz_id": "artist-2",
            "country_id": None,
        },
    ]
    assert len(result["album_artist_list"]) == 3
    assert len(result["genre_album_list"]) == 3


def test_transform_normalizes_partial_release_dates(dag, records):
    transform = dag.get_task("transform_data").python_callable
    albums = transform(records)["album_list"]

    assert albums[0]["release_date"] == "2018-01-01"
    assert albums[1]["release_date"] == "2018-01-01"
    assert albums[2]["release_date"] is None


@pytest.mark.parametrize(
    "field,value,maximum",
    [
        ("title", "", 100),
        ("title", "x" * 101, 100),
        ("musicbrainz_id", "", 36),
    ],
)
def test_transform_rejects_invalid_required_values(dag, field, value, maximum):
    transform = dag.get_task("transform_data").python_callable
    record = {
        "id": "album-1",
        "title": "Valid",
        "date": "2018",
        "country": "US",
        "country_name": "United States",
        "artist_credits": [],
        "labels": [],
        "genres": [],
    }
    record[field if field != "musicbrainz_id" else "id"] = value

    with pytest.raises(ValueError):
        transform([record])


def test_transform_rejects_invalid_country_code(dag, records):
    transform = dag.get_task("transform_data").python_callable
    records[0]["country"] = "USA"

    with pytest.raises(ValueError, match="exactly 2"):
        transform(records)


def test_load_tasks_are_split_and_resolve_foreign_keys(dag, records, mock_hook_cls):
    transform = dag.get_task("transform_data").python_callable
    load_dimensions = dag.get_task("load_dimensions").python_callable
    load_albums = dag.get_task("load_albums").python_callable
    load_relationships = dag.get_task("load_relationships").python_callable
    result = transform(records)

    load_dimensions(
        result["country_list"],
        result["label_list"],
        result["artist_list"],
        result["genre_list"],
    )
    load_albums(
        result["album_list"],
        result["label_list"],
    )
    load_relationships(
        result["album_artist_list"],
        result["genre_album_list"],
        result["artist_list"],
        result["album_list"],
    )

    conn = (
        mock_hook_cls.return_value.get_sqlalchemy_engine.return_value.begin.return_value.__enter__.return_value
    )
    statements = [str(call.args[0]) for call in conn.execute.call_args_list]
    assert any("INSERT INTO Country" in statement for statement in statements)
    assert any("INSERT INTO Album" in statement for statement in statements)
    assert any("INSERT INTO Album_Artist" in statement for statement in statements)
    assert any("INSERT INTO Genre_Album" in statement for statement in statements)
    assert dag.get_task("load_albums").upstream_task_ids >= {"load_dimensions"}
    assert dag.get_task("load_relationships").upstream_task_ids >= {"load_albums"}
    assert dag.get_task("verify_load").upstream_task_ids >= {"load_relationships"}


def test_each_load_task_is_atomic(dag, records, mock_hook_cls):
    transform = dag.get_task("transform_data").python_callable
    load_dimensions = dag.get_task("load_dimensions").python_callable
    load_albums = dag.get_task("load_albums").python_callable
    load_relationships = dag.get_task("load_relationships").python_callable
    result = transform(records)
    engine = mock_hook_cls.return_value.get_sqlalchemy_engine.return_value

    load_dimensions(
        result["country_list"],
        result["label_list"],
        result["artist_list"],
        result["genre_list"],
    )
    load_albums(
        result["album_list"],
        result["label_list"],
    )
    load_relationships(
        result["album_artist_list"],
        result["genre_album_list"],
        result["artist_list"],
        result["album_list"],
    )

    assert engine.begin.call_count == 3


def test_artist_migration_is_idempotent():
    migration = Path("database/migrations/001_add_artist_musicbrainz_id.sql")
    sql = migration.read_text(encoding="utf-8")

    assert "information_schema.COLUMNS" in sql
    assert "ADD COLUMN musicbrainz_id" in sql
    assert "uq_artist_musicbrainz_id" in sql
