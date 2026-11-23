from datetime import datetime
import logging
import os
from pathlib import Path
from typing import Any

from airflow.providers.mysql.hooks.mysql import MySqlHook
from airflow.sdk import dag, task
from sqlalchemy import bindparam, text

from include.etl import extract_records, transform_records

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MAX_RECORDS = int(os.getenv("MUSIC_RELEASES_MAX_RECORDS", "10"))
LOGGER = logging.getLogger(__name__)


def get_engine():
    hook = MySqlHook(mysql_conn_id="db_music")
    return hook.get_sqlalchemy_engine()


def fetch_id_map(connection, table: str, key_column: str) -> dict[str, int]:
    if table not in {"Label", "Artist", "Album", "Genre"}:
        raise ValueError(f"Unsupported table: {table}")

    result = connection.execute(text(f"SELECT id, {key_column} FROM {table}"))
    return {
        row._mapping[key_column]: row._mapping["id"]
        for row in result
        if row._mapping[key_column] is not None
    }


@dag(
    dag_id="music_releases_test_etl",
    start_date=datetime(year=2023, month=1, day=1, hour=9, minute=0),
    schedule="@daily",
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2},
    tags=["music"],
)
def music_releases_test_etl():
    @task
    def extract_tar() -> list[dict[str, Any]]:
        """Read and normalize up to MAX_RECORDS from the tar archive."""
        source_path = PROJECT_ROOT / "data_acquisition" / "raw" / "release.tar.xz"
        return extract_records(source_path, MAX_RECORDS)

    @task(multiple_outputs=True)
    def transform_data(
        records: list[dict[str, Any]],
    ) -> dict[str, list[dict[str, Any]] | list[str]]:
        """Validate and normalize entities and relationships."""
        return transform_records(records)

    @task
    def load_dimensions(
        country_list: list[dict[str, Any]],
        label_list: list[dict[str, Any]],
        artist_list: list[dict[str, Any]],
        genre_list: list[str],
    ) -> None:
        """Load dimension tables in one transaction."""
        engine = get_engine()

        with engine.begin() as conn:
            if country_list:
                conn.execute(
                    text("""
                        INSERT INTO Country (id, name)
                        VALUES (:id, :name)
                        ON DUPLICATE KEY UPDATE
                            name = IF(VALUES(name) = id, name, VALUES(name))
                    """),
                    country_list,
                )

            if label_list:
                conn.execute(
                    text("""
                        INSERT INTO Label (name, musicbrainz_id)
                        VALUES (:name, :musicbrainz_id)
                        ON DUPLICATE KEY UPDATE name = VALUES(name)
                    """),
                    label_list,
                )

            if artist_list:
                conn.execute(
                    text("""
                        INSERT INTO Artist (name, musicbrainz_id, country_id)
                        VALUES (:name, :musicbrainz_id, :country_id)
                        ON DUPLICATE KEY UPDATE
                            name = VALUES(name),
                            country_id = COALESCE(VALUES(country_id), country_id)
                    """),
                    artist_list,
                )

            if genre_list:
                conn.execute(
                    text("""
                        INSERT INTO Genre (genre_name)
                        VALUES (:genre_name)
                        ON DUPLICATE KEY UPDATE genre_name = VALUES(genre_name)
                    """),
                    [{"genre_name": genre} for genre in genre_list],
                )

    @task
    def load_albums(
        album_list: list[dict[str, Any]],
    ) -> None:
        """Load albums after their label dimension."""
        engine = get_engine()

        with engine.begin() as conn:
            label_ids = fetch_id_map(conn, "Label", "musicbrainz_id")
            album_rows = [
                {
                    "title": album["title"],
                    "release_date": album["release_date"],
                    "musicbrainz_id": album["musicbrainz_id"],
                    "label_id": label_ids.get(album["label_musicbrainz_id"]),
                }
                for album in album_list
            ]
            if album_rows:
                conn.execute(
                    text("""
                        INSERT INTO Album (title, release_date, musicbrainz_id, label_id)
                        VALUES (:title, :release_date, :musicbrainz_id, :label_id)
                        ON DUPLICATE KEY UPDATE
                            title = VALUES(title),
                            release_date = VALUES(release_date),
                            label_id = VALUES(label_id)
                    """),
                    album_rows,
                )

    @task
    def load_relationships(
        album_artist_list: list[dict[str, Any]],
        genre_album_list: list[dict[str, Any]],
    ) -> None:
        """Load bridge-table relationships after dimensions and albums."""
        engine = get_engine()

        with engine.begin() as conn:
            artist_ids = fetch_id_map(conn, "Artist", "musicbrainz_id")
            album_ids = fetch_id_map(conn, "Album", "musicbrainz_id")

            if album_artist_list:
                rows = []
                skipped = 0
                for item in album_artist_list:
                    artist_id = artist_ids.get(item["artist_musicbrainz_id"])
                    album_id = album_ids.get(item["album_musicbrainz_id"])
                    if artist_id is None or album_id is None:
                        skipped += 1
                        continue
                    rows.append(
                        {
                            "artist_id": artist_id,
                            "album_id": album_id,
                            "is_primary": item["is_primary"],
                        }
                    )
                if skipped:
                    LOGGER.warning(
                        "Skipped %d unresolved Album_Artist relationships", skipped
                    )
                if rows:
                    conn.execute(
                        text("""
                            INSERT INTO Album_Artist
                                (artist_id, album_id, is_primary)
                            VALUES (:artist_id, :album_id, :is_primary)
                            ON DUPLICATE KEY UPDATE is_primary = VALUES(is_primary)
                        """),
                        rows,
                    )

            if genre_album_list:
                genre_ids = fetch_id_map(conn, "Genre", "genre_name")
                rows = []
                skipped = 0
                for item in genre_album_list:
                    genre_id = genre_ids.get(item["genre_name"])
                    album_id = album_ids.get(item["album_musicbrainz_id"])
                    if genre_id is None or album_id is None:
                        skipped += 1
                        continue
                    rows.append(
                        {
                            "genre_id": genre_id,
                            "album_id": album_id,
                        }
                    )
                if skipped:
                    LOGGER.warning(
                        "Skipped %d unresolved Genre_Album relationships", skipped
                    )
                if rows:
                    conn.execute(
                        text("""
                            INSERT INTO Genre_Album
                                (genre_id, album_id, is_primary)
                            VALUES (:genre_id, :album_id, false)
                            ON DUPLICATE KEY UPDATE is_primary = VALUES(is_primary)
                        """),
                        rows,
                    )

    @task
    def verify_load(
        album_list: list[dict[str, Any]],
    ) -> dict[str, int]:
        """Verify that transformed album MBIDs exist in the database."""
        if not album_list:
            return {"expected": 0, "found": 0}

        engine = get_engine()
        mbids = [album["musicbrainz_id"] for album in album_list]

        with engine.connect() as conn:
            found = conn.execute(
                text("""
                    SELECT COUNT(*) AS count
                    FROM Album
                    WHERE musicbrainz_id IN :mbids
                """).bindparams(bindparam("mbids", expanding=True)),
                {"mbids": mbids},
            ).scalar_one()

        return {"expected": len(set(mbids)), "found": int(found)}

    raw_records = extract_tar()
    transformed = transform_data(raw_records)
    dimensions_loaded = load_dimensions(
        transformed["country_list"],
        transformed["label_list"],
        transformed["artist_list"],
        transformed["genre_list"],
    )
    albums_loaded = load_albums(transformed["album_list"])
    relationships_loaded = load_relationships(
        transformed["album_artist_list"],
        transformed["genre_album_list"],
    )
    dimensions_loaded >> albums_loaded >> relationships_loaded
    verify_load(transformed["album_list"]).set_upstream(relationships_loaded)


music_releases_test_etl()
