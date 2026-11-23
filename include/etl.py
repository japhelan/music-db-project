import json
import logging
import tarfile
from datetime import datetime
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger(__name__)


def as_list(value: Any) -> list:
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return []


def normalize_release_date(value: Any) -> str | None:
    if value is None:
        return None
    value = str(value).strip()
    if not value:
        return None
    if len(value) == 4 and value.isdigit():
        return f"{value}-01-01"
    if len(value) == 7:
        try:
            return datetime.strptime(value, "%Y-%m").strftime("%Y-%m-01")
        except ValueError:
            return None
    if len(value) == 10:
        try:
            return datetime.strptime(value, "%Y-%m-%d").strftime("%Y-%m-%d")
        except ValueError:
            return None
    return None


def required_text(value: Any, field: str, max_length: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} is required")
    value = value.strip()
    if len(value) > max_length:
        raise ValueError(f"{field} exceeds {max_length} characters")
    return value


def extract_genre_names(entries: Any) -> list[str]:
    names = []
    for entry in as_list(entries):
        name = entry.get("name") if isinstance(entry, dict) else entry
        if isinstance(name, str) and name.strip():
            names.append(name.strip())
    return names


def normalize_source_record(raw: dict[str, Any]) -> dict[str, Any]:
    country_name = None
    for event in as_list(raw.get("release-event-list")):
        if not isinstance(event, dict):
            continue
        area = event.get("area")
        if isinstance(area, dict) and area.get("name"):
            country_name = area["name"]
            break

    genres = []
    # Dump records use "genres"/"tags"; search API records use "tag-list";
    # staged chunks already hold "genres" as plain strings.
    for key in ("genres", "tags", "tag-list"):
        genres = extract_genre_names(raw.get(key))
        if genres:
            break

    return {
        "id": raw.get("id"),
        "title": raw.get("title"),
        "date": raw.get("date"),
        "country": raw.get("country"),
        "country_name": country_name,
        "artist_credits": [
            credit
            for credit in as_list(raw.get("artist-credit"))
            if isinstance(credit, dict)
        ],
        "labels": [
            label
            for info in as_list(raw.get("label-info-list"))
            if isinstance(info, dict)
            for label in [info.get("label")]
            if isinstance(label, dict) and label.get("id") and label.get("name")
        ],
        "genres": sorted(set(genres)),
    }


def extract_records(source_path: Path, max_records: int) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with tarfile.open(source_path, "r:xz") as tar:
        for member in tar:
            if member.isfile():
                file = tar.extractfile(member)
                if file:
                    for line in file:
                        if len(records) == max_records:
                            break
                        if line.strip():
                            try:
                                raw = json.loads(line.decode("utf-8"))
                            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                                LOGGER.warning("Skipping invalid JSONL record: %s", exc)
                                continue
                            if isinstance(raw, dict):
                                records.append(normalize_source_record(raw))
            if len(records) == max_records:
                break
    return records


def transform_records(
    records: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]] | list[str]]:
    albums = []
    countries = {}
    labels = {}
    artists = {}
    genres = set()
    album_artists = {}
    genre_albums = set()

    for record in records:
        album_id = required_text(record.get("id"), "musicbrainz_id", 36)
        title = required_text(record.get("title"), "title", 100)

        country_code = record.get("country")
        if country_code is not None:
            country_code = str(country_code).strip()
            if len(country_code) != 2:
                raise ValueError(
                    f"country code must contain exactly 2 characters: {country_code}"
                )

        if country_code:
            country_name = record.get("country_name") or country_code
            country_name = required_text(country_name, "country name", 50)
            countries.setdefault(
                country_code, {"id": country_code, "name": country_name}
            )

        label_id = None
        for label in as_list(record.get("labels")):
            label_mb_id = required_text(
                label.get("id"), "label musicbrainz_id", 36
            )
            label_name = required_text(label.get("name"), "label name", 50)
            labels.setdefault(
                label_mb_id,
                {"name": label_name, "musicbrainz_id": label_mb_id},
            )
            if label_id is None:
                label_id = label_mb_id

        albums.append(
            {
                "title": title,
                "release_date": normalize_release_date(record.get("date")),
                "musicbrainz_id": album_id,
                "label_musicbrainz_id": label_id,
            }
        )

        for index, credit in enumerate(as_list(record.get("artist_credits"))):
            artist = credit.get("artist")
            if not isinstance(artist, dict):
                continue
            artist_mb_id = artist.get("id")
            artist_name = artist.get("name") or credit.get("name")
            if not artist_mb_id or not artist_name:
                continue
            artist_mb_id = required_text(artist_mb_id, "artist musicbrainz_id", 36)
            artist_name = required_text(artist_name, "artist name", 100)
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

        for genre_name in as_list(record.get("genres")):
            genre_name = required_text(genre_name, "genre name", 100)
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
