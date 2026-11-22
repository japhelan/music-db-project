import json
import tarfile
from datetime import datetime
from pathlib import Path
from typing import Any

from airflow.providers.mysql.hooks.mysql import MySqlHook
from airflow.sdk import dag, task
from sqlalchemy import bindparam, text

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MAX_RECORDS = 10


def _as_list(value: Any) -> list:
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return []


def _normalize_release_date(value: Any) -> str | None:
    if value is None:
        return None
    value = str(value).strip()
    if not value:
        return None
    if len(value) == 4 and value.isdigit():
        return f"{value}-01-01"
    if (
        len(value) == 7
        and value[4] == "-"
        and value[:4].isdigit()
        and value[5:].isdigit()
    ):
        return f"{value}-01"
    if len(value) == 10:
        try:
            datetime(*(int(part) for part in value.split("-")))
            return value
        except (TypeError, ValueError):
            return None
    return None


def _required_text(value: Any, field: str, max_length: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} is required")
    value = value.strip()
    if len(value) > max_length:
        raise ValueError(f"{field} exceeds {max_length} characters")
    return value


def _normalize_source_record(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize a source record from JSONL or the MusicBrainz tar archive."""
    country_name = None
    for event in _as_list(raw.get("release-event-list")):
        if not isinstance(event, dict):
            continue
        area = event.get("area")
        if isinstance(area, dict) and area.get("name"):
            country_name = area["name"]
            break

    return {
        "id": raw.get("id"),
        "title": raw.get("title"),
        "date": raw.get("date"),
        "country": raw.get("country"),
        "country_name": country_name,
        "artist_credits": [
            credit
            for credit in _as_list(raw.get("artist-credit"))
            if isinstance(credit, dict)
        ],
        "labels": [
            label
            for info in _as_list(raw.get("label-info-list"))
            if isinstance(info, dict)
            for label in [info.get("label")]
            if isinstance(label, dict) and label.get("id") and label.get("name")
        ],
        "genres": [
            tag["name"]
            for tag in _as_list(raw.get("tag-list"))
            if isinstance(tag, dict) and tag.get("name")
        ],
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
        source_path = PROJECT_ROOT / "data-acquisition" / "raw" / "release.tar.xz"
        records = []

        with tarfile.open(source_path, "r:xz") as tar:
            for member in tar.getmembers():
                if member.isfile():
                    file = tar.extractfile(member)
                    if file:
                        for line in file:
                            if len(records) == MAX_RECORDS:
                                break
                            if line.strip():
                                raw = json.loads(line.decode("utf-8"))
                                if not isinstance(raw, dict):
                                    continue
                                records.append(_normalize_source_record(raw))
                if len(records) == MAX_RECORDS:
                    break
        return records

    @task(multiple_outputs=True)
    def transform_data(
        records: list[dict[str, Any]],
    ) -> dict[str, list[dict[str, Any]] | list[str]]:
        """Validate and normalize entities and relationships."""
        albums = []
        countries = {}
        labels = {}
        artists = {}
        genres = set()
        album_artists = {}
        genre_albums = set()

        for record in records:
            album_id = _required_text(record.get("id"), "musicbrainz_id", 36)
            title = _required_text(record.get("title"), "title", 100)

            country_code = record.get("country")
            if country_code is not None:
                country_code = str(country_code).strip()
                if len(country_code) != 2:
                    raise ValueError(
                        f"country code must contain exactly 2 characters: {country_code}"
                    )

            if country_code:
                country_name = record.get("country_name") or country_code
                country_name = _required_text(country_name, "country name", 50)
                countries.setdefault(
                    country_code, {"id": country_code, "name": country_name}
                )

            label_id = None
            for label in record["labels"]:
                label_mb_id = _required_text(
                    label.get("id"), "label musicbrainz_id", 36
                )
                label_name = _required_text(label.get("name"), "label name", 50)
                labels.setdefault(
                    label_mb_id,
                    {"name": label_name, "musicbrainz_id": label_mb_id},
                )
                if label_id is None:
                    label_id = label_mb_id

            albums.append(
                {
                    "title": title,
                    "release_date": _normalize_release_date(record.get("date")),
                    "musicbrainz_id": album_id,
                    "label_musicbrainz_id": label_id,
                }
            )

            for index, credit in enumerate(record["artist_credits"]):
                artist = credit.get("artist")
                if not isinstance(artist, dict):
                    continue
                artist_mb_id = artist.get("id")
                artist_name = artist.get("name") or credit.get("name")
                if not artist_mb_id or not artist_name:
                    continue
                artist_mb_id = _required_text(artist_mb_id, "artist musicbrainz_id", 36)
                artist_name = _required_text(artist_name, "artist name", 100)
                artists.setdefault(
                    artist_mb_id,
                    {
                        "name": artist_name,
                        "musicbrainz_id": artist_mb_id,
                        "country_id": None,
                    },
                )
                album_artists[(artist_mb_id, album_id)] = {
                    "artist_musicbrainz_id": artist_mb_id,
                    "album_musicbrainz_id": album_id,
                    "is_primary": index == 0,
                }

            for genre_name in record["genres"]:
                genre_name = _required_text(genre_name, "genre name", 100)
                genres.add(genre_name)
                genre_albums.add((genre_name, album_id))

        return {
            "country_list": [countries[key] for key in sorted(countries)],
            "label_list": [labels[key] for key in sorted(labels)],
            "album_list": albums,
            "artist_list": [artists[key] for key in sorted(artists)],
            "genre_list": sorted(genres),
            "album_artist_list": [album_artists[key] for key in sorted(album_artists)],
            "genre_album_list": [
                {"genre_name": genre, "album_musicbrainz_id": album}
                for genre, album in sorted(genre_albums)
            ],
        }

    @task
    def load_dimensions(
        country_list: list[dict[str, Any]],
        label_list: list[dict[str, Any]],
        artist_list: list[dict[str, Any]],
        genre_list: list[str],
    ) -> None:
        """Load dimension tables in one transaction."""
        hook = MySqlHook(mysql_conn_id="db_music")
        engine = hook.get_sqlalchemy_engine()

        with engine.begin() as conn:
            if country_list:
                conn.execute(
                    text("""
                        INSERT INTO Country (id, name)
                        VALUES (:id, :name)
                        ON DUPLICATE KEY UPDATE name = VALUES(name)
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
                            country_id = VALUES(country_id)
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
        label_list: list[dict[str, Any]],
    ) -> None:
        """Load albums after their label dimension."""
        hook = MySqlHook(mysql_conn_id="db_music")
        engine = hook.get_sqlalchemy_engine()

        with engine.begin() as conn:
            label_ids = {
                row._mapping["musicbrainz_id"]: row._mapping["id"]
                for row in conn.execute(
                    text("SELECT id, musicbrainz_id FROM Label")
                )
            } if label_list else {}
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
        artist_list: list[dict[str, Any]],
        album_list: list[dict[str, Any]],
    ) -> None:
        """Load bridge-table relationships after dimensions and albums."""
        hook = MySqlHook(mysql_conn_id="db_music")
        engine = hook.get_sqlalchemy_engine()

        with engine.begin() as conn:
            artist_ids = {
                row._mapping["musicbrainz_id"]: row._mapping["id"]
                for row in conn.execute(
                    text("SELECT id, musicbrainz_id FROM Artist")
                )
            } if artist_list else {}
            album_ids = {
                row._mapping["musicbrainz_id"]: row._mapping["id"]
                for row in conn.execute(
                    text("SELECT id, musicbrainz_id FROM Album")
                )
            } if album_list else {}

            if album_artist_list:
                conn.execute(
                    text("""
                        INSERT INTO Album_Artist
                            (artist_id, album_id, is_primary)
                        VALUES (:artist_id, :album_id, :is_primary)
                        ON DUPLICATE KEY UPDATE is_primary = VALUES(is_primary)
                    """),
                    [
                        {
                            "artist_id": artist_ids.get(item["artist_musicbrainz_id"]),
                            "album_id": album_ids.get(item["album_musicbrainz_id"]),
                            "is_primary": item["is_primary"],
                        }
                        for item in album_artist_list
                        if artist_ids.get(item["artist_musicbrainz_id"]) is not None
                        and album_ids.get(item["album_musicbrainz_id"]) is not None
                    ],
                )

            if genre_album_list:
                genre_ids = {
                    row._mapping["genre_name"]: row._mapping["id"]
                    for row in conn.execute(text("SELECT id, genre_name FROM Genre"))
                }
                conn.execute(
                    text("""
                        INSERT INTO Genre_Album
                            (genre_id, album_id, is_primary)
                        VALUES (:genre_id, :album_id, false)
                        ON DUPLICATE KEY UPDATE genre_id = VALUES(genre_id)
                    """),
                    [
                        {
                            "genre_id": genre_ids.get(item["genre_name"]),
                            "album_id": album_ids.get(item["album_musicbrainz_id"]),
                        }
                        for item in genre_album_list
                        if genre_ids.get(item["genre_name"]) is not None
                        and album_ids.get(item["album_musicbrainz_id"]) is not None
                    ],
                )

    @task
    def verify_load(
        album_list: list[dict[str, Any]],
    ) -> dict[str, int]:
        """Verify that transformed album MBIDs exist in the database."""
        if not album_list:
            return {"expected": 0, "found": 0}

        hook = MySqlHook(mysql_conn_id="db_music")
        engine = hook.get_sqlalchemy_engine()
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
    albums_loaded = load_albums(
        transformed["album_list"],
        transformed["label_list"],
    )
    relationships_loaded = load_relationships(
        transformed["album_artist_list"],
        transformed["genre_album_list"],
        transformed["artist_list"],
        transformed["album_list"],
    )
    albums_loaded.set_upstream(dimensions_loaded)
    relationships_loaded.set_upstream(albums_loaded)
    verify_load(transformed["album_list"]).set_upstream(relationships_loaded)


music_releases_test_etl()
