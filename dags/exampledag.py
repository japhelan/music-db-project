import json
from datetime import datetime
from pathlib import Path
from typing import Any

from airflow.providers.common.sql.operators.sql import SQLExecuteQueryOperator
from airflow.providers.mysql.hooks.mysql import MySqlHook
from airflow.sdk import dag, task

PROJECT_ROOT = Path(__file__).resolve().parents[1]
MAX_RECORDS = 10

"""
ETL DAG for processing music releases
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
    template_searchpath=[str(PROJECT_ROOT / "database")],
)
def music_releases_test_etl():
    create_schema = SQLExecuteQueryOperator(  # db schema creation
        task_id="create_schema",
        conn_id="db_music",
        sql="schema.sql",
        split_statements=True,
    )

    @task()  # getting records from file #TODO : add dump collector functionality to skip that step entirely
    def extract_data() -> list[dict[str, Any]]:
        source_path = PROJECT_ROOT / "data-acquisition" / "raw" / "releases_2018.jsonl"
        records = []
        with source_path.open(encoding="utf-8") as source:
            for line in source:
                if line.strip():
                    records.append(json.loads(line))
                if len(records) == MAX_RECORDS:
                    break
        return records

    @task()
    def transform_data(
        records: list[dict[str, Any]],
    ) -> dict[str, Any]:  # get actual fields
        albums = []
        genre_list = []

        for record in records:  # extract/error checking
            musicbrainz_id = record.get("id")
            title = record.get("title")
            if not isinstance(musicbrainz_id, str) or not musicbrainz_id:
                raise ValueError("Release is missing its MusicBrainz ID")
            if not isinstance(title, str) or not title:
                raise ValueError(f"Release {musicbrainz_id} is missing its title")
            if len(musicbrainz_id) > 36:
                raise ValueError(f"MusicBrainz ID is too long: {musicbrainz_id}")
            if len(title) > 100:
                raise ValueError(
                    f"Album title exceeds 100 characters: {musicbrainz_id}"
                )

            release_date = record.get("date")  # making sure date is right format
            if release_date is not None and release_date != "":
                if not isinstance(release_date, str):
                    raise ValueError(f"Invalid release date for {musicbrainz_id}")
                if len(release_date) == 10:
                    release_date = (
                        datetime.strptime(release_date, "%Y-%m-%d").date().isoformat()
                    )
                elif len(release_date) == 7:
                    datetime.strptime(release_date, "%Y-%m")
                    release_date = None
                elif len(release_date) == 4:
                    datetime.strptime(release_date, "%Y")
                    release_date = None
                else:
                    raise ValueError(
                        f"Unsupported release date {release_date!r} for {musicbrainz_id}"
                    )
            # genre stuff
            tag_list = record.get("tag-list", [])
            for tag in tag_list:
                genre = tag.get("name")
                if genre:
                    genre_list.append(genre)

            albums.append(
                {
                    "title": title,
                    "release_date": release_date,
                    "musicbrainz_id": musicbrainz_id,
                }
            )
        return {"albums": albums, "genre_list": genre_list}

    @task()
    def load_data(data: dict[str, Any]) -> None:
        albums = data["albums"]
        genre_list = data["genre_list"]
        mysql_hook = MySqlHook(mysql_conn_id="db_music")
        sql = """
            INSERT INTO Album (title, release_date, musicbrainz_id)
            VALUES (%s, %s, %s)
            ON DUPLICATE KEY UPDATE
                title = VALUES(title),
                release_date = COALESCE(VALUES(release_date), release_date)
        """
        for album in albums:
            mysql_hook.run(
                sql,
                parameters=(
                    album["title"],
                    album["release_date"],
                    album["musicbrainz_id"],
                ),
            )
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
    data = transform_data(raw_records)
    load_data(data)
    create_schema >> raw_records


music_releases_test_etl()
