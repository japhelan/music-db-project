import logging
import re
import tarfile
from datetime import date
from typing import Any

import pycountry

LOGGER = logging.getLogger(__name__)

# MusicBrainz uses codes outside ISO 3166-1 that pycountry cannot name.
MUSICBRAINZ_COUNTRY_NAMES = {
    "XE": "Europe",
    "XK": "Kosovo",
    "XW": "[Worldwide]",
}


def as_list(value: Any) -> list:
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return []


def parse_release_date(value: Any) -> tuple[str | None, str | None]:
    if value is None:
        return None, None
    value = str(value).strip()
    if not re.fullmatch(r"[0-9]{4}(?:-[0-9]{2}(?:-[0-9]{2})?)?", value):
        return None, None
    precision = {4: "year", 7: "month", 10: "day"}[len(value)]
    padded = value + {"year": "-01-01", "month": "-01", "day": ""}[precision]
    try:
        return date.fromisoformat(padded).isoformat(), precision
    except ValueError:
        return None, None


def normalize_release_date(value: Any) -> str | None:
    return parse_release_date(value)[0]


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


def first_key(raw: dict[str, Any], *keys: str) -> list:
    """Return the first non-empty list under any key (dump vs. search API names)."""
    for key in keys:
        value = as_list(raw.get(key))
        if value:
            return value
    return []


def find_country_name(raw: dict[str, Any]) -> str | None:
    country_code = raw.get("country")
    fallback = None
    for event in first_key(raw, "release-events", "release-event-list"):
        area = event.get("area") if isinstance(event, dict) else None
        if not isinstance(area, dict) or not area.get("name"):
            continue
        if country_code in as_list(area.get("iso-3166-1-codes")):
            return area["name"]
        fallback = fallback or area["name"]
    return fallback


def normalize_release_group(raw: Any) -> dict[str, Any] | None:
    """Keep the release-group fields that define an album."""
    if not isinstance(raw, dict) or not raw.get("id"):
        return None
    return {
        "id": raw["id"],
        "title": raw.get("title"),
        "primary_type": raw.get("primary-type") or raw.get("type"),
        "first_release_date": raw.get("first-release-date"),
    }


def earlier_date(
    current: tuple[str | None, str | None], candidate: tuple[str | None, str | None]
) -> tuple[str | None, str | None]:
    """Return the earlier (date, precision); on a tie keep the current one."""
    if candidate[0] is None:
        return current
    if current[0] is None or candidate[0] < current[0]:
        return candidate
    return current


def normalize_source_record(raw: dict[str, Any]) -> dict[str, Any]:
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
        "country_name": find_country_name(raw),
        "release_group": normalize_release_group(raw.get("release-group")),
        "artist_credits": [
            credit
            for credit in as_list(raw.get("artist-credit"))
            if isinstance(credit, dict)
        ],
        # Dump records use "label-info"; search API records use "label-info-list".
        # Keep only id and name; dump labels embed large alias/tag lists.
        "labels": [
            {"id": label["id"], "name": label["name"]}
            for info in first_key(raw, "label-info", "label-info-list")
            if isinstance(info, dict)
            for label in [info.get("label")]
            if isinstance(label, dict) and label.get("id") and label.get("name")
        ],
        "genres": sorted(set(genres)),
    }


# Plain-text files that ship alongside mbdump/ in MusicBrainz dump archives.
ARCHIVE_METADATA_FILES = frozenset(
    {
        "TIMESTAMP",
        "COPYING",
        "COPYING-PDDL",
        "README",
        "REPLICATION_SEQUENCE",
        "SCHEMA_SEQUENCE",
        "JSON_DUMPS_SCHEMA_NUMBER",
    }
)


def is_data_member(member: tarfile.TarInfo) -> bool:
    return member.isfile() and member.name not in ARCHIVE_METADATA_FILES


def normalize_country_code(value: Any) -> str | None:
    """Return a two-letter country code, or None when the value is unusable."""
    if not isinstance(value, str):
        return None
    value = value.strip().upper()
    return value if len(value) == 2 else None


def country_name_for_code(code: str) -> str:
    """Best-known name for a country code, falling back to the code itself."""
    if code in MUSICBRAINZ_COUNTRY_NAMES:
        return MUSICBRAINZ_COUNTRY_NAMES[code]
    country = pycountry.countries.get(alpha_2=code)
    if country is not None and len(country.name) <= 50:
        return country.name
    return code


def add_country(
    countries: dict[str, dict[str, str]], code: str, name: str | None = None
) -> None:
    """Register a country, preferring the lookup name over the source name.

    The source name is only used for codes the lookup cannot name, and a
    real name always replaces a code-only placeholder.
    """
    resolved = country_name_for_code(code)
    if resolved == code and name:
        resolved = name
    resolved = required_text(resolved, "country name", 50)
    existing = countries.get(code)
    if existing is None or (existing["name"] == code and resolved != code):
        countries[code] = {"id": code, "name": resolved}


def transform_records(
    records: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]] | list[str]]:
    albums = {}
    releases = []
    countries = {}
    labels = {}
    artists = {}
    genres = set()
    album_artists = {}
    genre_albums = set()

    for record in records:
        release_id = required_text(record.get("id"), "musicbrainz_id", 36)
        title = required_text(record.get("title"), "title", 255)

        group = record.get("release_group")
        if not isinstance(group, dict):
            raise ValueError("release_group is required")
        album_id = required_text(group.get("id"), "release group musicbrainz_id", 36)
        album_title = required_text(group.get("title") or title, "album title", 255)
        primary_type = group.get("primary_type")
        primary_type = (
            required_text(primary_type, "primary type", 50)
            if isinstance(primary_type, str) and primary_type.strip()
            else None
        )

        country_code = record.get("country")
        if country_code is not None:
            country_code = str(country_code).strip()
            if len(country_code) != 2:
                raise ValueError(
                    f"country code must contain exactly 2 characters: {country_code}"
                )

        if country_code:
            add_country(countries, country_code, record.get("country_name"))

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

        release_date, release_date_precision = parse_release_date(record.get("date"))
        releases.append(
            {
                "title": title,
                "release_date": release_date,
                "release_date_precision": release_date_precision,
                "musicbrainz_id": release_id,
                "album_musicbrainz_id": album_id,
                "label_musicbrainz_id": label_id,
                "country_id": country_code or None,
            }
        )

        # An album's first release date is the earliest of the source's own
        # first-release-date and the dates of the releases seen.
        first_date = earlier_date(
            parse_release_date(group.get("first_release_date")),
            (release_date, release_date_precision),
        )
        album = albums.setdefault(
            album_id,
            {
                "title": album_title,
                "primary_type": primary_type,
                "first_release_date": None,
                "first_release_date_precision": None,
                "musicbrainz_id": album_id,
            },
        )
        album["primary_type"] = album["primary_type"] or primary_type
        (
            album["first_release_date"],
            album["first_release_date_precision"],
        ) = earlier_date(
            (album["first_release_date"], album["first_release_date_precision"]),
            first_date,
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
            artist_country = normalize_country_code(artist.get("country"))
            if artist_country:
                add_country(countries, artist_country)
            entry = artists.setdefault(
                artist_mb_id,
                {
                    "name": artist_name,
                    "musicbrainz_id": artist_mb_id,
                    "country_id": artist_country,
                },
            )
            if entry["country_id"] is None:
                entry["country_id"] = artist_country
            link = album_artists.setdefault(
                (artist_mb_id, album_id),
                {
                    "artist_musicbrainz_id": artist_mb_id,
                    "album_musicbrainz_id": album_id,
                    "is_primary": False,
                },
            )
            link["is_primary"] = link["is_primary"] or index == 0

        for genre_name in as_list(record.get("genres")):
            genre_name = required_text(genre_name, "genre name", 100)
            genres.add(genre_name)
            genre_albums.add((genre_name, album_id))

    return {
        "country_list": [countries[key] for key in sorted(countries)],
        "label_list": [labels[key] for key in sorted(labels)],
        "album_list": [albums[key] for key in sorted(albums)],
        "release_list": releases,
        "artist_list": [artists[key] for key in sorted(artists)],
        "genre_list": sorted(genres),
        "album_artist_list": [album_artists[key] for key in sorted(album_artists)],
        "genre_album_list": [
            {"genre_name": genre, "album_musicbrainz_id": album}
            for genre, album in sorted(genre_albums)
        ],
    }
