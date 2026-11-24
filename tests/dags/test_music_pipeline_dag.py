from airflow.models import DagBag


def test_pipeline_dag_runs_schema_acquire_load_then_synthetic_data():
    dag_bag = DagBag(dag_folder="dags", include_examples=False)
    assert not dag_bag.import_errors, dag_bag.import_errors
    assert list(dag_bag.dags) == ["music_pipeline"]
    dag = dag_bag.dags["music_pipeline"]

    assert dag.max_active_runs == 1
    assert dag.default_args["retries"] >= 2
    assert dag.get_task("stage_archive").upstream_task_ids == {"setup_database"}
    assert dag.get_task("load_chunk_task").upstream_task_ids >= {"list_chunks"}
    assert dag.get_task("cleanup_staging").upstream_task_ids >= {
        "stage_archive",
        "load_chunk_task",
    }
    assert dag.get_task("generate_synthetic_data").upstream_task_ids == {
        "cleanup_staging"
    }
