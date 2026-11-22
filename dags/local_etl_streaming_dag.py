from datetime import datetime
import os
from pathlib import Path
from typing import Any

from airflow.providers.mysql.hooks.mysql import MySqlHook
from airflow.sdk import dag, get_current_context, task

from include.streaming_etl import (
    finalize_run,
    load_chunk,
    safe_run_id,
    stage_chunks,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SOURCE_PATH = Path(
    os.getenv(
        "MUSIC_RELEASES_SOURCE",
        PROJECT_ROOT / "data_acquisition" / "raw" / "release.tar.xz",
    )
)
STAGING_DIR = Path(
    os.getenv(
        "MUSIC_RELEASES_STAGING_DIR",
        "/usr/local/airflow/data_acquisition/staging",
    )
)
AUDIT_DIR = Path(
    os.getenv(
        "MUSIC_RELEASES_AUDIT_DIR",
        "/usr/local/airflow/data_acquisition/audit",
    )
)
CHUNK_SIZE = int(os.getenv("MUSIC_RELEASES_CHUNK_SIZE", "5000"))
# 0 streams the entire archive.
MAX_RECORDS = int(os.getenv("MUSIC_RELEASES_STREAM_MAX_RECORDS", "0"))


def get_engine():
    hook = MySqlHook(mysql_conn_id="db_music")
    return hook.get_sqlalchemy_engine()


@dag(
    dag_id="music_releases_streaming_etl",
    start_date=datetime(year=2023, month=1, day=1, hour=9, minute=0),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2},
    tags=["music", "streaming"],
)
def music_releases_streaming_etl():
    @task
    def stage_archive() -> dict[str, Any]:
        """Stream the archive into JSONL chunks without holding it in memory."""
        run_id = str(get_current_context()["dag_run"].run_id)
        run_dir = STAGING_DIR / safe_run_id(run_id or "manual")
        manifest = stage_chunks(SOURCE_PATH, run_dir, CHUNK_SIZE, MAX_RECORDS or None)
        return {
            "run_dir": str(run_dir),
            "chunk_paths": [chunk["path"] for chunk in manifest["chunks"]],
        }

    @task
    def list_chunks(staged: dict[str, Any]) -> list[str]:
        return staged["chunk_paths"]

    # One chunk at a time keeps memory bounded and avoids upsert deadlocks.
    @task(max_active_tis_per_dag=1)
    def load_chunk_task(chunk_path: str) -> dict[str, Any]:
        """Transform, load, and verify a single chunk in one transaction."""
        return load_chunk(get_engine(), Path(chunk_path))

    @task
    def cleanup_staging(
        staged: dict[str, Any],
        load_results: Any,
    ) -> str:
        """Write the audit manifest and remove staging after a successful load."""
        run_id = str(get_current_context()["dag_run"].run_id)
        audit_path = finalize_run(
            Path(staged["run_dir"]),
            AUDIT_DIR,
            run_id or "manual",
            list(load_results),
        )
        return str(audit_path)

    staged = stage_archive()
    results = load_chunk_task.expand(chunk_path=list_chunks(staged))
    cleanup_staging(staged, results)


music_releases_streaming_etl()
