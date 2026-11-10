import json
from datetime import datetime
from pathlib import Path
from typing import Any
import tarfile
import pandas as pd
from airflow.providers.mysql.hooks.mysql import MySqlHook
from airflow.sdk import dag, task

# Point to the actual project directory for data files
PROJECT_ROOT = Path("/Users/jack/Repos/music-db-project")
MAX_RECORDS = 10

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

        """        with source_path.open(encoding="utf-8") as source:
                    for line in source:
                        if line.strip():
                            records.append(json.loads(line))
                        if len(records) == MAX_RECORDS:
                            break
                raw_df = pd.DataFrame(
                    records
                )  # just doing this to not break anyhting becuase its not hte focus ^_^"""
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

        # splitting genre dict as column into multiple columns (max seen in data is three, some will just be null)
        edited_df = raw_df.copy()

        # drop complex nested columns that can't be stored/serialized as-is
        edited_df = edited_df.drop(
            columns=[
                "artist-credit-phrase",
                "text-representation",
                "release-group",
                "release-event-list",
                "label-info-list",
                "medium-list",
            ],
            errors="ignore",
        )

        # get entire list of distinct genres
        all_genres = set()
        for tags in edited_df["tag-list"]:
            if isinstance(tags, list):
                for tag in tags:
                    if isinstance(tag, dict):
                        genre_name = tag.get("name")
                        if genre_name:
                            all_genres.add(genre_name)

        all_genres = list(all_genres)

        album_df = edited_df[["title", "date", "id"]].copy()
        album_df.columns = ["title", "release_date", "musicbrainz_id"]

        return {
            "edited_df": edited_df,
            "genre_list": all_genres,
            "album_df": album_df,
        }

        """# getting records
        for _, record in records.iterrows():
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

            release_date = record.get("date")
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
        return pd.DataFrame(albums)"""

    @task()
    def load_data(
        edited_df: pd.DataFrame, genre_list: list[str], album_df: pd.DataFrame
    ) -> None:
        """Load albums and genres into the database"""

        mysql_hook = MySqlHook(mysql_conn_id="db_music")
        engine = mysql_hook.get_sqlalchemy_engine()

        album_df.to_sql(
            "Album", con=engine, if_exists="append", index=False
        )  # upload albums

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
        transformed["edited_df"], transformed["genre_list"], transformed["album_df"]
    )


music_releases_test_etl()
