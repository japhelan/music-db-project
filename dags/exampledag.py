import json
from datetime import datetime
from pathlib import Path
from typing import Any
import tarfile
import numpy as np
import pandas as pd
from airflow.providers.mysql.hooks.mysql import MySqlHook
from airflow.sdk import dag, task
from sqlalchemy import text

# Resolves to the project root on the host and /usr/local/airflow in the container
PROJECT_ROOT = Path(__file__).resolve().parent.parent
MAX_RECORDS = 10


def _as_list(value: Any) -> list:
    """Nested columns come back from XCom as numpy arrays, not lists."""
    if isinstance(value, (list, np.ndarray)):
        return list(value)
    return []


"""
ETL DAG for processing music releases
Assumes the database schema already exists.

To initialize the schema, run:
  mysql -h mysql -u root -pexample music < database/schema.sql

things to do:
- Implement dump collector functionality to skip raw file extraction
- add other tables in database 
"""


@dag(
    start_date=datetime(year=2023, month=1, day=1, hour=9, minute=0),
    schedule="@daily",
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2},
    tags=["music"],
)
def music_releases_test_etl():
    @task()
    def extract_data() -> pd.DataFrame:
        """Extract music release records from JSONL file"""
        source_path = PROJECT_ROOT / "data-acquisition" / "raw" / "releases_2018.jsonl"
        records = []
        raw_df = pd.read_json(source_path, lines=True)

        # artist-credit mixes dicts (artists) with str (join phrases), which
        # Airflow's Arrow-based DataFrame XCom serialization can't handle, so
        # flatten it before returning.
        raw_df["artist_names"] = raw_df["artist-credit"].apply(
            lambda credits: (
                "; ".join(
                    c["name"] for c in credits if isinstance(c, dict) and c.get("name")
                )
                if isinstance(credits, list)
                else None
            )
        )
        raw_df = raw_df.drop(columns=["artist-credit"])

        return raw_df

    @task()
    def extract_tar() -> pd.DataFrame:
        """Extract music release records from release.tar.xz file (temp)"""
        source_path = PROJECT_ROOT / "data-acquisition" / "raw" / "release.tar.xz"
        records = []

        # raw_df = pd.read_csv("data_archive.tar.gz", compression="infer") check later

        with tarfile.open(source_path, "r:xz") as tar:
            for member in tar.getmembers():
                if member.isfile():
                    f = tar.extractfile(member)
                    if f:
                        for line in f:
                            line = line.decode("utf-8")
                            if line.strip():
                                records.append(json.loads(line))
                            if len(records) == MAX_RECORDS:
                                break
        return pd.DataFrame(records)

    @task(multiple_outputs=True)
    def transform_data(
        raw_df: pd.DataFrame,
    ) -> dict[str, Any]:
        """Transform and validate music release data"""
        albums = []
        genre_list = []
        # TODO : album . genre . date . label  . artist
        # actually lowkey don't need any transformations rn what im thinking of is just raw loading nvm get genres

        edited_df = raw_df.copy()

        # drop complex nested columns that can't be stored/serialized as-is
        edited_df = edited_df.drop(
            columns=[
                "artist-credit-phrase",
                "text-representation",
                "release-group",
                "release-event-list",
                "medium-list",
            ],
            errors="ignore",
        )

        # one row per distinct label (columns match the Label table)
        label_df = pd.DataFrame(
            [
                {
                    "name": info["label"].get("name"),
                    "musicbrainz_id": info["label"]["id"],
                }
                for infos in edited_df["label-info-list"]
                for info in _as_list(infos)
                if isinstance(info, dict)
                if (info.get("label") or {}).get("id") and info["label"].get("name")
            ],
            columns=["name", "musicbrainz_id"],
        ).drop_duplicates("musicbrainz_id")

        # get entire list of distinct genres
        all_genres = set()
        for tags in edited_df["tag-list"]:
            for tag in _as_list(tags):
                if isinstance(tag, dict):
                    genre_name = tag.get("name")
                    if genre_name:
                        all_genres.add(genre_name)

        all_genres = list(all_genres)

        # get entire list of countries for country table
        all_countries = edited_df["country"].dropna().unique().tolist()

        # get album dataframe with relevant columns for table
        album_df = edited_df[["title", "date", "id"]].copy()
        album_df.columns = ["title", "release_date", "musicbrainz_id"]

        return {
            "edited_df": edited_df,
            "genre_list": all_genres,
            "album_df": album_df,
            "label_df": label_df,
            "country_list": all_countries,
        }

    @task()
    def load_data(
        edited_df: pd.DataFrame,
        genre_list: list[str],
        album_df: pd.DataFrame,
        label_df: pd.DataFrame | None = None,
    ) -> None:
        """Load albums, labels and genres into the database"""

        mysql_hook = MySqlHook(mysql_conn_id="db_music")
        engine = mysql_hook.get_sqlalchemy_engine()

        if label_df is not None and not label_df.empty:
            label_sql = text("""
                INSERT INTO Label (name, musicbrainz_id)
                VALUES (:name, :musicbrainz_id)
                ON DUPLICATE KEY UPDATE name = VALUES(name)
                """)
            with engine.begin() as conn:
                conn.execute(label_sql, label_df.to_dict("records"))

        album_sql = text("""
            INSERT INTO Album (title, release_date, musicbrainz_id)
            VALUES (:title, :release_date, :musicbrainz_id)
            ON DUPLICATE KEY UPDATE
                title = VALUES(title),
                release_date = VALUES(release_date)
            """)
        album_records = (
            album_df[["title", "release_date", "musicbrainz_id"]]
            .astype(object)
            .where(album_df.notna(), None)
            .to_dict("records")
        )
        with engine.begin() as conn:
            conn.execute(album_sql, album_records)

        genre_sql = """
            INSERT INTO Genre (genre_name)
            VALUES (%s)
            ON DUPLICATE KEY UPDATE
                genre_name = VALUES(genre_name)
        """
        for genre in genre_list:
            mysql_hook.run(
                genre_sql,
                parameters=(genre,),
            )

    raw_records = extract_data()
    transformed = transform_data(raw_records)
    load_data(
        transformed["edited_df"],
        transformed["genre_list"],
        transformed["album_df"],
        transformed["label_df"],
    )


music_releases_test_etl()
