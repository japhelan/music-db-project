from pathlib import Path

from airflow.models import DagBag


DAG_ID = "music_releases_test_etl"


def get_dag():
    dag_bag = DagBag(dag_folder="dags", include_examples=False)
    assert not dag_bag.import_errors, dag_bag.import_errors
    return dag_bag.dags[DAG_ID]


def test_dag_import_and_task_dependencies():
    dag = get_dag()

    assert dag.get_task("extract_tar")
    assert dag.get_task("transform_data").upstream_task_ids >= {"extract_tar"}
    assert dag.get_task("load_albums").upstream_task_ids >= {
        "load_dimensions",
    }
    assert dag.get_task("load_relationships").upstream_task_ids >= {"load_albums"}
    assert dag.get_task("verify_load").upstream_task_ids >= {"load_relationships"}


def test_artist_migration_is_rerunnable():
    migration = Path("database/migrations/001_add_artist_musicbrainz_id.sql")
    sql = migration.read_text(encoding="utf-8")

    assert "information_schema.COLUMNS" in sql
    assert "ADD COLUMN musicbrainz_id" in sql
    assert "information_schema.STATISTICS" in sql
    assert "uq_artist_musicbrainz_id" in sql
