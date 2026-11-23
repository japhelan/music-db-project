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
