from airflow.models import DagBag


def test_streaming_dag_structure():
    dag_bag = DagBag(dag_folder="dags", include_examples=False)
    assert not dag_bag.import_errors, dag_bag.import_errors
    dag = dag_bag.dags["music_releases_streaming_etl"]

    assert dag.max_active_runs == 1
    assert dag.default_args["retries"] >= 2
    assert dag.get_task("load_chunk_task").upstream_task_ids >= {"list_chunks"}
    assert dag.get_task("cleanup_staging").upstream_task_ids >= {
        "stage_archive",
        "load_chunk_task",
    }
