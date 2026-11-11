"""Tests that exampledag.py extracts distinct genres and loads them into the Genre table."""

from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest
from airflow.models import DagBag

DAG_ID = "music_releases_test_etl"


@pytest.fixture(scope="module")
def dag():
    dag_bag = DagBag(dag_folder="dags/exampledag.py", include_examples=False)
    assert not dag_bag.import_errors, dag_bag.import_errors
    return dag_bag.dags[DAG_ID]  # get_dag() would hit the Airflow metadata DB


@pytest.fixture
def raw_df():
    return pd.DataFrame(
        {
            "id": ["id-1", "id-2", "id-3", "id-4"],
            "title": ["A", "B", "C", "D"],
            "date": ["2018-01-01", "2018-02-01", "2018", None],
            "country": ["US", "GB", "US", None],
            "tag-list": [
                [{"name": "rock", "count": 1}, {"name": "pop", "count": 2}],
                [{"name": "rock", "count": 3}],
                [{"name": "", "count": 1}, {"count": 1}],  # unusable tags
                None,  # release without tags
            ],
            "label-info-list": [
                [{"label": {"id": "l-1", "name": "Sub Pop"}, "catalog-number": "X1"}],
                [
                    {"label": {"id": "l-1", "name": "Sub Pop"}},  # duplicate label
                    {"label": {"id": "l-2", "name": "Warp"}},
                ],
                [{"catalog-number": "no-label"}],  # entry without a label
                None,
            ],
        }
    )


@pytest.fixture
def mock_hook_cls(dag):
    """Replace MySqlHook in the DAG module's namespace (DagBag loads it under its own module name)."""
    load = dag.get_task("load_data").python_callable
    with patch.dict(load.__globals__, {"MySqlHook": MagicMock()}):
        yield load.__globals__["MySqlHook"]


def test_transform_extracts_distinct_genres(dag, raw_df):
    transform = dag.get_task("transform_data").python_callable
    result = transform(raw_df)

    assert sorted(result["genre_list"]) == ["pop", "rock"]
    assert list(result["album_df"].columns) == [
        "title",
        "release_date",
        "musicbrainz_id",
    ]


def test_transform_handles_numpy_arrays_from_xcom(dag, raw_df):
    """Airflow's DataFrame XCom round-trip turns list cells into numpy arrays."""
    for col in ("tag-list", "label-info-list"):
        raw_df[col] = raw_df[col].apply(
            lambda v: np.array(v, dtype=object) if isinstance(v, list) else v
        )
    transform = dag.get_task("transform_data").python_callable
    result = transform(raw_df)

    assert sorted(result["genre_list"]) == ["pop", "rock"]
    assert sorted(result["label_df"]["musicbrainz_id"]) == ["l-1", "l-2"]


def test_load_inserts_each_genre_into_genre_table(dag, raw_df, mock_hook_cls):
    transform = dag.get_task("transform_data").python_callable
    load = dag.get_task("load_data").python_callable
    transformed = transform(raw_df)

    hook = mock_hook_cls.return_value
    load(
        transformed["edited_df"],
        transformed["genre_list"],
        transformed["album_df"],
    )

    mock_hook_cls.assert_called_once_with(mysql_conn_id="db_music")

    # Album rows are written through pandas, genres through hook.run
    assert hook.run.call_count == len(transformed["genre_list"])
    for call in hook.run.call_args_list:
        assert "INSERT INTO Genre (genre_name)" in call.args[0]
    inserted = sorted(call.kwargs["parameters"][0] for call in hook.run.call_args_list)
    assert inserted == ["pop", "rock"]


def test_transform_builds_one_row_per_distinct_label(dag, raw_df):
    transform = dag.get_task("transform_data").python_callable
    label_df = transform(raw_df)["label_df"]

    assert list(label_df.columns) == ["name", "musicbrainz_id"]
    assert label_df.to_dict("records") == [
        {"name": "Sub Pop", "musicbrainz_id": "l-1"},
        {"name": "Warp", "musicbrainz_id": "l-2"},
    ]


def test_load_upserts_labels(dag, raw_df, mock_hook_cls):
    transform = dag.get_task("transform_data").python_callable
    load = dag.get_task("load_data").python_callable
    transformed = transform(raw_df)

    load(
        transformed["edited_df"],
        transformed["genre_list"],
        transformed["album_df"],
        transformed["label_df"],
    )

    conn = (
        mock_hook_cls.return_value.get_sqlalchemy_engine.return_value.begin.return_value.__enter__.return_value
    )
    stmt, rows = conn.execute.call_args.args
    assert "INSERT INTO Label" in str(stmt)
    assert "ON DUPLICATE KEY UPDATE" in str(stmt)
    assert len(rows) == 2


def test_load_is_idempotent_for_existing_genres(dag, mock_hook_cls):
    load = dag.get_task("load_data").python_callable
    empty_albums = pd.DataFrame(columns=["title", "release_date", "musicbrainz_id"])

    load(pd.DataFrame(), ["rock"], empty_albums)

    sql = mock_hook_cls.return_value.run.call_args.args[0]
    assert "ON DUPLICATE KEY UPDATE" in sql


# --- Integration test: requires a reachable `db_music` connection with the schema loaded ---

TEST_GENRES = ["__test_genre_rock", "__test_genre_pop"]


@pytest.fixture
def real_hook():
    from airflow.providers.mysql.hooks.mysql import MySqlHook

    hook = MySqlHook(mysql_conn_id="db_music")
    try:
        hook.get_first("SELECT 1 FROM Genre LIMIT 1")
    except Exception as exc:
        pytest.skip(f"db_music not reachable or Genre table missing: {exc}")

    cleanup = "DELETE FROM Genre WHERE genre_name LIKE '\\_\\_test\\_genre\\_%'"
    hook.run(cleanup)
    yield hook
    hook.run(cleanup)


def test_load_writes_genres_to_real_database(dag, real_hook):
    load = dag.get_task("load_data").python_callable
    empty_albums = pd.DataFrame(columns=["title", "release_date", "musicbrainz_id"])

    # Loading twice also verifies duplicates don't raise or create extra rows
    load(pd.DataFrame(), TEST_GENRES, empty_albums)
    load(pd.DataFrame(), TEST_GENRES, empty_albums)

    rows = real_hook.get_records(
        "SELECT genre_name FROM Genre WHERE genre_name LIKE '\\_\\_test\\_genre\\_%'"
    )
    assert sorted(r[0] for r in rows) == sorted(TEST_GENRES)
