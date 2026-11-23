import io
import json
import tarfile

import pytest

from include.etl import (
    extract_records,
    normalize_release_date,
    normalize_source_record,
    transform_records,
)


@pytest.fixture
def records():
    return [
        {
            "id": "album-1",
            "title": "A",
            "date": "2018-01-01",
            "country": "US",
            "country_name": "United States",
            "artist_credits": [
                {"artist": {"id": "artist-1", "name": "Artist One"}},
                {"artist": {"id": "artist-2", "name": "Artist Two"}},
            ],
            "labels": [{"id": "label-1", "name": "Sub Pop"}],
            "genres": ["rock", "pop"],
        },
        {
            "id": "album-2",
            "title": "B",
            "date": "2018",
            "country": "GB",
            "country_name": "United Kingdom",
            "artist_credits": [
                {"artist": {"id": "artist-1", "name": "Artist One"}},
            ],
            "labels": [{"id": "label-1", "name": "Sub Pop"}],
            "genres": ["rock"],
        },
        {
            "id": "album-3",
            "title": "C",
            "date": None,
            "country": None,
            "country_name": None,
            "artist_credits": [],
            "labels": [],
            "genres": [],
        },
    ]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2018", "2018-01-01"),
        ("2018-05", "2018-05-01"),
        ("2018-05-20", "2018-05-20"),
        ("2018-13", None),
        ("2018-02-30", None),
        ("", None),
        (None, None),
    ],
)
def test_normalize_release_date(value, expected):
    assert normalize_release_date(value) == expected


def test_normalize_source_record():
    raw = {
        "id": "album-1",
        "title": "A",
        "date": "2018",
        "country": "US",
        "release-event-list": [
            {"area": {"name": "United States"}},
        ],
        "artist-credit": [
            {"artist": {"id": "artist-1", "name": "Artist One"}},
            None,
        ],
        "label-info-list": [
            {"label": {"id": "label-1", "name": "Sub Pop"}},
            {"label": None},
        ],
        "tag-list": [{"name": "rock"}, None, {"name": ""}],
    }

    assert normalize_source_record(raw) == {
        "id": "album-1",
        "title": "A",
        "date": "2018",
        "country": "US",
        "country_name": "United States",
        "artist_credits": [
            {"artist": {"id": "artist-1", "name": "Artist One"}},
        ],
        "labels": [{"id": "label-1", "name": "Sub Pop"}],
        "genres": ["rock"],
    }


def test_normalize_source_record_reads_dump_labels_and_release_events():
    raw = {
        "country": "GB",
        "release-events": [
            {"area": {"name": "France", "iso-3166-1-codes": ["FR"]}},
            {"area": {"name": "United Kingdom", "iso-3166-1-codes": ["GB"]}},
        ],
        "label-info": [
            {
                "catalog-number": "V1",
                "label": {
                    "id": "label-1",
                    "name": "Virgin",
                    "aliases": [{"name": "Vigin"}],
                    "tags": [{"name": "uk"}],
                },
            },
            {"label": None},
        ],
    }

    normalized = normalize_source_record(raw)

    assert normalized["country_name"] == "United Kingdom"
    assert normalized["labels"] == [{"id": "label-1", "name": "Virgin"}]


def test_normalize_source_record_country_name_falls_back_to_first_area():
    raw = {
        "country": "XW",
        "release-events": [{"area": {"name": "[Worldwide]"}}],
    }

    assert normalize_source_record(raw)["country_name"] == "[Worldwide]"


def test_normalize_source_record_preserves_normalized_genres():
    raw = {
        "genres": [" rock ", "", "jazz", "rock"],
        "tag-list": [{"name": "ignored"}],
    }

    normalized = normalize_source_record(raw)

    assert normalized["genres"] == ["jazz", "rock"]


def test_normalize_source_record_reads_dump_genre_objects():
    raw = {
        "genres": [{"name": "electronic", "count": 1}, {"name": "pop rock"}],
        "tags": [{"name": "ignored"}],
    }

    assert normalize_source_record(raw)["genres"] == ["electronic", "pop rock"]


def test_normalize_source_record_falls_back_to_dump_tags():
    raw = {"genres": [], "tags": [{"name": "shoegaze"}, {"name": ""}]}

    assert normalize_source_record(raw)["genres"] == ["shoegaze"]


def test_extract_records_respects_limit_and_skips_blank_lines(tmp_path):
    lines = [
        json.dumps({"id": "1", "title": "One"}),
        "",
        json.dumps(["not", "a", "record"]),
        json.dumps({"id": "2", "title": "Two"}),
    ]
    archive_path = tmp_path / "releases.tar.xz"
    payload = b"\n".join(line.encode("utf-8") for line in lines)

    with tarfile.open(archive_path, "w:xz") as archive:
        info = tarfile.TarInfo("releases.jsonl")
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))

    result = extract_records(archive_path, max_records=2)

    assert [record["id"] for record in result] == ["1", "2"]


def test_extract_records_skips_invalid_json_lines(tmp_path, caplog):
    payload = b'{"id":"1","title":"One"}\n{invalid json}\n{"id":"2","title":"Two"}\n'
    archive_path = tmp_path / "releases.tar.xz"

    with tarfile.open(archive_path, "w:xz") as archive:
        info = tarfile.TarInfo("releases.jsonl")
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))

    result = extract_records(archive_path, max_records=2)

    assert [record["id"] for record in result] == ["1", "2"]
    assert "Skipping invalid JSONL record" in caplog.text


def test_transform_normalizes_dimensions_and_relationships(records):
    result = transform_records(records)

    assert result["genre_list"] == ["pop", "rock"]
    assert result["country_list"] == [
        {"id": "GB", "name": "United Kingdom"},
        {"id": "US", "name": "United States"},
    ]
    assert result["label_list"] == [{"name": "Sub Pop", "musicbrainz_id": "label-1"}]
    assert len(result["album_artist_list"]) == 3
    assert len(result["genre_album_list"]) == 3


def test_transform_sets_artist_country_and_registers_country_rows():
    record = {
        "id": "album-1",
        "title": "A",
        "country": "JP",
        "country_name": "Japan",
        "artist_credits": [
            {"artist": {"id": "artist-1", "name": "One", "country": "gb"}},
            {"artist": {"id": "artist-2", "name": "Two", "country": "JP"}},
            {"artist": {"id": "artist-3", "name": "Three", "country": "bad"}},
            {"artist": {"id": "artist-4", "name": "Four"}},
        ],
    }

    result = transform_records([record])

    assert {a["musicbrainz_id"]: a["country_id"] for a in result["artist_list"]} == {
        "artist-1": "GB",
        "artist-2": "JP",
        "artist-3": None,
        "artist-4": None,
    }
    assert result["country_list"] == [
        {"id": "GB", "name": "United Kingdom"},
        {"id": "JP", "name": "Japan"},
    ]


def test_country_names_use_lookup_then_source_name_then_code():
    def release(album_id, country, country_name=None, artist_country=None):
        artist = {"id": "a", "name": "A"}
        if artist_country:
            artist["country"] = artist_country
        return {
            "id": album_id,
            "title": album_id,
            "country": country,
            "country_name": country_name,
            "artist_credits": [{"artist": artist}],
        }

    result = transform_records(
        [
            release("r1", "AR"),
            release("r2", "XW", artist_country="XK"),
            release("r3", "ZZ", artist_country="ZZ"),
            release("r4", "ZZ", country_name="Nowhere"),
        ]
    )

    assert {c["id"]: c["name"] for c in result["country_list"]} == {
        "AR": "Argentina",
        "XK": "Kosovo",
        "XW": "[Worldwide]",
        "ZZ": "Nowhere",
    }


def test_transform_keeps_first_known_artist_country():
    credits = [
        {"artist": {"id": "a", "name": "A"}},
        {"artist": {"id": "a", "name": "A", "country": "SE"}},
    ]
    records = [
        {"id": "r1", "title": "R1", "artist_credits": credits[:1]},
        {"id": "r2", "title": "R2", "artist_credits": credits[1:]},
    ]

    result = transform_records(records)

    assert result["artist_list"][0]["country_id"] == "SE"


def test_transform_normalizes_partial_release_dates(records):
    albums = transform_records(records)["album_list"]

    assert albums[0]["release_date"] == "2018-01-01"
    assert albums[1]["release_date"] == "2018-01-01"
    assert albums[2]["release_date"] is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("title", ""),
        ("title", "x" * 101),
        ("id", ""),
        ("id", "x" * 37),
    ],
)
def test_transform_rejects_invalid_required_values(field, value):
    record = {
        "id": "album-1",
        "title": "Valid",
        "date": "2018",
        "country": "US",
        "country_name": "United States",
        "artist_credits": [],
        "labels": [],
        "genres": [],
    }
    record[field] = value

    with pytest.raises(ValueError):
        transform_records([record])


def test_transform_rejects_invalid_country_code(records):
    records[0]["country"] = "USA"

    with pytest.raises(ValueError, match="exactly 2"):
        transform_records(records)
