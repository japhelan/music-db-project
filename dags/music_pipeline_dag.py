from datetime import datetime
import logging
import os
from pathlib import Path
from typing import Any

from airflow.providers.mysql.hooks.mysql import MySqlHook
from airflow.sdk import dag, get_current_context, task

from include.acquisition import parse_date_range
from include.database_setup import apply_schema
from include.streaming_etl import (
    finalize_run,
    load_chunk,
    safe_run_id,
    stage_chunks,
)
from include.synthetic_data import populate

LOGGER = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATABASE_DIR = Path(os.getenv("MUSIC_DATABASE_DIR", PROJECT_ROOT / "database"))
# A local archive is used when present; otherwise the latest official dump is
# streamed from MusicBrainz.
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
# 0 keeps every release that matches the date range.
MAX_RECORDS = int(os.getenv("MUSIC_RELEASES_MAX_RECORDS", "1000000"))
# Set both to empty strings to keep releases from every year.
DATE_START = os.getenv("MUSIC_RELEASES_DATE_START", "")
DATE_END = os.getenv("MUSIC_RELEASES_DATE_END", "")

# 0 users skips the synthetic data stage.
SYNTHETIC_USERS = int(os.getenv("MUSIC_SYNTHETIC_USERS", "100"))
SYNTHETIC_AVG_LIBRARY = float(os.getenv("MUSIC_SYNTHETIC_AVG_LIBRARY", "40"))
SYNTHETIC_AVG_LISTENS = float(os.getenv("MUSIC_SYNTHETIC_AVG_LISTENS", "200"))
SYNTHETIC_RATING_RATE = float(os.getenv("MUSIC_SYNTHETIC_RATING_RATE", "0.4"))
SYNTHETIC_SEED = os.getenv("MUSIC_SYNTHETIC_SEED")


def get_engine():
    hook = MySqlHook(mysql_conn_id="db_music")
    return hook.get_sqlalchemy_engine()


@dag(
    dag_id="music_pipeline",
    start_date=datetime(year=2023, month=1, day=1, hour=9, minute=0),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2},
    tags=["music"],
)
def music_pipeline():
    """Schema -> acquire and stage releases -> load -> synthetic listening data."""

    @task
    def setup_database() -> list[str]:
        """Create the schema and apply all migrations (safe to rerun)."""
        return apply_schema(get_engine(), DATABASE_DIR)

    @task
    def stage_archive() -> dict[str, Any]:
        """Stream the dump, keep matching releases, and write JSONL chunks."""
        run_id = str(get_current_context()["dag_run"].run_id)
        run_dir = STAGING_DIR / safe_run_id(run_id or "manual")
        manifest = stage_chunks(
            SOURCE_PATH,
            run_dir,
            CHUNK_SIZE,
            MAX_RECORDS or None,
            parse_date_range(DATE_START, DATE_END),
        )
        LOGGER.info(
            "Staged %s of %s scanned releases from %s (date range: %s)",
            manifest["records_staged"],
            manifest["records_scanned"],
            manifest["source"],
            manifest["date_range"] or "all years",
        )
        if manifest["truncated"]:
            LOGGER.warning(
                "Stopped at MUSIC_RELEASES_MAX_RECORDS=%s; more releases remain "
                "in the source. Raise or unset the cap to load everything.",
                MAX_RECORDS,
            )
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

    @task
    def generate_synthetic_data() -> dict[str, int]:
        """Replace synthetic users and their library/listening history."""
        if SYNTHETIC_USERS <= 0:
            return {
                "users": 0,
                "library_instances": 0,
                "listening_instances": 0,
                "ratings": 0,
            }
        return populate(
            get_engine(),
            users=SYNTHETIC_USERS,
            avg_library=SYNTHETIC_AVG_LIBRARY,
            avg_listens=SYNTHETIC_AVG_LISTENS,
            rating_rate=SYNTHETIC_RATING_RATE,
            seed=int(SYNTHETIC_SEED) if SYNTHETIC_SEED else None,
        )

    schema = setup_database()
    staged = stage_archive()
    schema >> staged
    results = load_chunk_task.expand(chunk_path=list_chunks(staged))
    cleanup_staging(staged, results) >> generate_synthetic_data()


music_pipeline()
