
import pytest

from include.etl import (
    normalize_release_date,
    normalize_source_record,
    transform_records,
)


def group(index, **fields):
    return {"id": f"group-{index}", "title": f"Group {index}", **fields}


@pytest.fixture
def records():
    return [
        {
            "id": "album-1",
            "title": "A",
            "date": "2018-01-01",
            "country": "US",
            "country_name": "United States",
            "release_group": group(1),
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
            "release_group": group(2),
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
            "release_group": group(3),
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
        ("0000", None),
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
        "release-group": {
            "id": "group-1",
            "title": "Group",
            "primary-type": "Album",
            "first-release-date": "2017-05",
            "secondary-types": ["Live"],
        },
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
        "release_group": {
            "id": "group-1",
            "title": "Group",
            "primary_type": "Album",
            "first_release_date": "2017-05",
        },
        "artist_credits": [
            {"artist": {"id": "artist-1", "name": "Artist One"}},
        ],
        "labels": [{"id": "label-1", "name": "Sub Pop"}],
        "genres": ["rock"],
    }


def test_normalize_source_record_falls_back_to_release_group_type():
    raw = {"release-group": {"id": "group-1", "title": "G", "type": "EP"}}

    assert normalize_source_record(raw)["release_group"]["primary_type"] == "EP"
    assert normalize_source_record({"release-group": {"title": "no id"}})[
        "release_group"
    ] is None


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
        "release_group": group(1),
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
            "release_group": group(album_id),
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
        {"id": "r1", "title": "R1", "release_group": group(1), "artist_credits": credits[:1]},
        {"id": "r2", "title": "R2", "release_group": group(2), "artist_credits": credits[1:]},
    ]

    result = transform_records(records)

    assert result["artist_list"][0]["country_id"] == "SE"


def test_transform_normalizes_partial_release_dates(records):
    records.append(
        {"id": "album-4", "title": "D", "date": "2018-05", "release_group": group(4)}
    )
    releases = transform_records(records)["release_list"]

    assert releases[0]["release_date"] == "2018-01-01"
    assert releases[1]["release_date"] == "2018-01-01"
    assert releases[2]["release_date"] is None
    assert releases[3]["release_date"] == "2018-05-01"
    assert [release["release_date_precision"] for release in releases] == [
        "day", "year", None, "month",
    ]


def test_invalid_release_date_does_not_get_a_precision():
    result = transform_records(
        [{"id": "invalid", "title": "Invalid", "date": "2018-13", "release_group": group(1)}]
    )
    release, album = result["release_list"][0], result["album_list"][0]
    assert release["release_date"] is None
    assert release["release_date_precision"] is None
    assert album["first_release_date"] is None
    assert album["first_release_date_precision"] is None


def test_transform_groups_releases_into_one_album():
    shared = group(1, primary_type="Album", first_release_date="1966")
    records = [
        {
            "id": "r-us", "title": "Revolver (US)", "date": "1966-08-08", "country": "US",
            "release_group": shared,
            "artist_credits": [
                {"artist": {"id": "a-1", "name": "Lead"}},
                {"artist": {"id": "a-2", "name": "Guest"}},
            ],
            "labels": [{"id": "l-1", "name": "Capitol"}],
            "genres": ["rock"],
        },
        {
            "id": "r-uk", "title": "Revolver", "date": "1966-08-05", "country": "GB",
            "release_group": {**shared, "first_release_date": None},
            "artist_credits": [
                {"artist": {"id": "a-2", "name": "Guest"}},
                {"artist": {"id": "a-1", "name": "Lead"}},
            ],
            "labels": [{"id": "l-2", "name": "Parlophone"}],
            "genres": ["rock", "psychedelia"],
        },
    ]

    result = transform_records(records)

    assert result["album_list"] == [
        {
            "title": "Group 1",
            "primary_type": "Album",
            "first_release_date": "1966-01-01",
            "first_release_date_precision": "year",
            "musicbrainz_id": "group-1",
        }
    ]
    assert [r["musicbrainz_id"] for r in result["release_list"]] == ["r-us", "r-uk"]
    assert {r["album_musicbrainz_id"] for r in result["release_list"]} == {"group-1"}
    assert [(r["label_musicbrainz_id"], r["country_id"]) for r in result["release_list"]] == [
        ("l-1", "US"),
        ("l-2", "GB"),
    ]
    assert {
        (item["artist_musicbrainz_id"], item["is_primary"])
        for item in result["album_artist_list"]
    } == {("a-1", True), ("a-2", True)}
    assert result["genre_album_list"] == [
        {"genre_name": "psychedelia", "album_musicbrainz_id": "group-1"},
        {"genre_name": "rock", "album_musicbrainz_id": "group-1"},
    ]


def test_album_first_release_date_is_the_earliest_known_date():
    def record(index, date, first=None):
        return {
            "id": f"r{index}", "title": "T", "date": date,
            "release_group": group(1, first_release_date=first),
        }

    album = transform_records(
        [record(1, "2001-06"), record(2, "2000-03-04"), record(3, None), record(4, "2000")]
    )["album_list"][0]

    assert (album["first_release_date"], album["first_release_date_precision"]) == (
        "2000-01-01", "year",
    )
    album = transform_records([record(1, "2001-06", first="1999-12-31")])["album_list"][0]
    assert (album["first_release_date"], album["first_release_date_precision"]) == (
        "1999-12-31", "day",
    )


def test_transform_requires_a_release_group():
    with pytest.raises(ValueError, match="release_group is required"):
        transform_records([{"id": "r1", "title": "No group"}])
    with pytest.raises(ValueError, match="release group musicbrainz_id"):
        transform_records([{"id": "r1", "title": "T", "release_group": {"title": "T"}}])


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("title", ""),
        ("title", "x" * 256),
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
        "release_group": group(1),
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
