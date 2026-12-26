import json
import re
from datetime import date
from pathlib import Path

import pytest

from include.streaming_etl import load_chunk
from interface.formatting import format_release_date
from interface.queries import (
    ALBUM_DETAIL,
    ALBUM_RELEASES,
    USER_ALBUM_ACTIVITY,
    build_search_query,
)


def release(release_id, group_id=None, **fields):
    group_id = group_id or f"group-{release_id}"
    return {
        "id": release_id,
        "title": release_id,
        "date": "2018",
        "country": "US",
        "country_name": "United States",
        "release_group": {"id": group_id, "title": group_id, "primary_type": "Album"},
        "artist_credits": [{"artist": {"id": "artist-1", "name": "Artist"}}],
        "labels": [{"id": "label-1", "name": "Sub Pop"}],
        "genres": ["rock"],
        **fields,
    }


def write_chunk(path, records):
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    return path


def scalar(engine, sql, params=()):
    with engine.connect() as conn:
        return conn.exec_driver_sql(sql, tuple(params)).scalar_one()


@pytest.mark.integration
def test_load_chunk_is_idempotent_across_overlapping_chunks(mysql_engine, tmp_path):
    chunks = [
        write_chunk(tmp_path / "chunk-a.jsonl", [release("overlap-1"), release("overlap-2")]),
        write_chunk(tmp_path / "chunk-b.jsonl", [release("overlap-2"), release("overlap-3")]),
    ]

    for path in chunks + chunks:
        result = load_chunk(mysql_engine, path)
        assert result["expected"] == result["found"] == 2
        assert result["albums_expected"] == result["albums_found"] == 2

    groups = "('group-overlap-1', 'group-overlap-2', 'group-overlap-3')"
    releases = "('overlap-1', 'overlap-2', 'overlap-3')"
    assert scalar(
        mysql_engine, f"SELECT COUNT(*) FROM Album WHERE musicbrainz_id IN {groups}"
    ) == 3
    assert scalar(
        mysql_engine,
        f"SELECT COUNT(*) FROM `Release` WHERE musicbrainz_id IN {releases} "
        "AND album_id IS NOT NULL AND label_id IS NOT NULL AND country_id = 'US'",
    ) == 3
    assert scalar(
        mysql_engine,
        "SELECT COUNT(*) FROM Album_Artist aa JOIN Album al ON al.id = aa.album_id "
        f"WHERE al.musicbrainz_id IN {groups}",
    ) == 3
    assert scalar(
        mysql_engine,
        "SELECT COUNT(*) FROM Genre_Album ga JOIN Album al ON al.id = ga.album_id "
        f"WHERE al.musicbrainz_id IN {groups}",
    ) == 3


@pytest.mark.integration
def test_releases_of_one_group_share_an_album_regardless_of_chunk_order(
    mysql_engine, tmp_path
):
    group = "group-revolver"
    us = release(
        "rev-us", group, title="Revolver (US)", date="1966-08-08", country="US",
        labels=[{"id": "label-capitol", "name": "Capitol"}],
        artist_credits=[
            {"artist": {"id": "artist-lead", "name": "Lead"}},
            {"artist": {"id": "artist-guest", "name": "Guest"}},
        ],
    )
    uk = release(
        "rev-uk", group, date="1966-08-05", country="GB", country_name="United Kingdom",
        labels=[{"id": "label-parlophone", "name": "Parlophone"}],
        artist_credits=[
            {"artist": {"id": "artist-guest", "name": "Guest"}},
            {"artist": {"id": "artist-lead", "name": "Lead"}},
        ],
    )
    first = write_chunk(tmp_path / "first.jsonl", [us])
    second = write_chunk(tmp_path / "second.jsonl", [uk])
    for path in (first, second, second, first):
        load_chunk(mysql_engine, path)

    with mysql_engine.connect() as conn:
        album = conn.exec_driver_sql(
            "SELECT id, title, primary_type, first_release_date, first_release_date_precision "
            "FROM Album WHERE musicbrainz_id = %s",
            (group,),
        ).mappings().one()
        releases = conn.exec_driver_sql(
            "SELECT musicbrainz_id, album_id, country_id, release_date "
            "FROM `Release` WHERE album_id = %s ORDER BY musicbrainz_id",
            (album["id"],),
        ).mappings().all()
        primary = dict(
            conn.exec_driver_sql(
                "SELECT ar.musicbrainz_id, aa.is_primary FROM Album_Artist aa "
                "JOIN Artist ar ON ar.id = aa.artist_id WHERE aa.album_id = %s",
                (album["id"],),
            ).all()
        )

        sql, params = build_search_query(search_text="Revolver")
        search = conn.exec_driver_sql(sql, tuple(params)).mappings().all()
        by_label = {}
        for label in ("Capitol", "Parlophone"):
            label_id = conn.exec_driver_sql(
                "SELECT id FROM Label WHERE name = %s", (label,)
            ).scalar_one()
            sql, params = build_search_query(label_ids=[label_id], search_text="Revolver")
            by_label[label] = conn.exec_driver_sql(sql, tuple(params)).mappings().all()

    assert album["primary_type"] == "Album"
    assert (album["first_release_date"], album["first_release_date_precision"]) == (
        date(1966, 8, 5), "day",
    )
    assert [(r["musicbrainz_id"], r["country_id"]) for r in releases] == [
        ("rev-uk", "GB"),
        ("rev-us", "US"),
    ]
    assert primary == {"artist-lead": 1, "artist-guest": 1}
    assert len(search) == 1
    assert search[0]["release_count"] == 2
    assert search[0]["labels"] == "Capitol, Parlophone"
    assert [row["album_id"] for row in by_label["Capitol"]] == [album["id"]]
    assert [row["album_id"] for row in by_label["Parlophone"]] == [album["id"]]


@pytest.mark.integration
def test_album_first_release_keeps_the_earliest_and_coarsest_date(mysql_engine, tmp_path):
    group = "group-dates"

    def load(release_id, value):
        path = write_chunk(tmp_path / f"{release_id}.jsonl", [release(release_id, group, date=value)])
        load_chunk(mysql_engine, path)
        with mysql_engine.connect() as conn:
            return conn.exec_driver_sql(
                "SELECT first_release_date, first_release_date_precision FROM Album "
                "WHERE musicbrainz_id = %s",
                (group,),
            ).one()

    assert load("dates-1", "2001-06-15") == (date(2001, 6, 15), "day")
    assert load("dates-2", "2002") == (date(2001, 6, 15), "day")
    assert load("dates-3", None) == (date(2001, 6, 15), "day")
    assert load("dates-4", "2001-06") == (date(2001, 6, 1), "month")
    assert load("dates-5", "2001-06-01") == (date(2001, 6, 1), "month")
    assert load("dates-6", "2001") == (date(2001, 1, 1), "year")


@pytest.mark.integration
def test_release_precision_is_loaded_updated_and_visible_in_search(mysql_engine, tmp_path):
    chunk = tmp_path / "dates.jsonl"

    def load(values):
        write_chunk(
            chunk,
            [
                release(
                    f"precision-{i}",
                    f"precision-group-{i}",
                    date=value,
                    release_group={
                        "id": f"precision-group-{i}",
                        "title": f"Precision {i}",
                    },
                )
                for i, value in enumerate(values)
            ],
        )
        load_chunk(mysql_engine, chunk)

    load(["2018", "2018-05", "2018-05-20", None, "2018-13"])
    with mysql_engine.connect() as conn:
        albums = conn.exec_driver_sql(
            "SELECT first_release_date, first_release_date_precision FROM Album "
            "WHERE musicbrainz_id LIKE %s ORDER BY musicbrainz_id",
            ("precision-group-%",),
        ).all()
        releases = conn.exec_driver_sql(
            "SELECT release_date, release_date_precision FROM `Release` "
            "WHERE musicbrainz_id LIKE %s ORDER BY musicbrainz_id",
            ("precision-%",),
        ).all()
    expected = [
        (date(2018, 1, 1), "year"),
        (date(2018, 5, 1), "month"),
        (date(2018, 5, 20), "day"),
        (None, None),
        (None, None),
    ]
    assert albums == releases == expected

    # A reload that narrows the release date must not narrow the album's date.
    load(["2018-01-01", "2018-05", "2018-05-20", None, "2018-13"])
    assert scalar(
        mysql_engine,
        "SELECT release_date_precision FROM `Release` WHERE musicbrainz_id = 'precision-0'",
    ) == "day"
    with mysql_engine.connect() as conn:
        for builder in (build_search_query,):
            sql, params = builder(search_text="Precision")
            results = conn.exec_driver_sql(sql, tuple(params)).mappings().all()
            assert {
                format_release_date(
                    r["first_release_date"], r["first_release_date_precision"]
                )
                for r in results
            } == {"2018", "2018-05", "2018-05-20", "date unknown"}


@pytest.mark.integration
def test_album_detail_queries_return_releases_and_user_activity(mysql_engine, tmp_path):
    uk = release(
        "detail-uk", "group-detail", title="Detail", date="1966-08-05", country="GB",
        country_name="United Kingdom", labels=[{"id": "label-detail", "name": "Parlophone"}],
        artist_credits=[{"artist": {"id": "artist-detail", "name": "Detail Artist"}}],
        genres=["psychedelia", "rock"],
    )
    undated = release("detail-undated", "group-detail", date=None, country=None, labels=[])
    load_chunk(mysql_engine, write_chunk(tmp_path / "detail.jsonl", [undated, uk]))

    with mysql_engine.begin() as conn:
        album_id = conn.exec_driver_sql(
            "SELECT id FROM Album WHERE musicbrainz_id = 'group-detail'"
        ).scalar_one()
        conn.exec_driver_sql(
            "INSERT INTO `User` (id, name, email) VALUES (900, 'Detail', 'detail@example.com'), "
            "(901, 'Other', 'other@example.com')"
        )
        conn.exec_driver_sql(
            "INSERT INTO Rating (score, user_id, album_id, date_rated) VALUES "
            "(4, 900, %s, '2026-01-01'), (2, 901, %s, '2026-01-01')",
            (album_id, album_id),
        )
        conn.exec_driver_sql(
            "INSERT INTO Listening_Instance (user_id, album_id, listened_at) VALUES "
            "(900, %s, '2026-01-01'), (900, %s, '2026-01-02'), (901, %s, '2026-01-03')",
            (album_id, album_id, album_id),
        )
        conn.exec_driver_sql(
            "INSERT INTO Library_Instance (user_id, album_id, date_added, is_favorite) "
            "VALUES (900, %s, '2026-01-01', TRUE)",
            (album_id,),
        )
        detail = conn.exec_driver_sql(ALBUM_DETAIL, (album_id,)).mappings().one()
        releases = conn.exec_driver_sql(ALBUM_RELEASES, (album_id,)).mappings().all()
        mine = conn.exec_driver_sql(USER_ALBUM_ACTIVITY, (900, album_id) * 4).mappings().one()
        theirs = conn.exec_driver_sql(USER_ALBUM_ACTIVITY, (901, album_id) * 4).mappings().one()
        missing = conn.exec_driver_sql(ALBUM_DETAIL, (0,)).all()

    # Artists and genres are the union across the album's releases.
    assert detail["artists"] == "Artist, Detail Artist"
    assert detail["genres"] == "psychedelia, rock"
    assert (detail["primary_type"], detail["first_release_date"]) == ("Album", date(1966, 8, 5))
    assert (float(detail["average_rating"]), detail["rating_count"]) == (3.0, 2)
    assert (detail["listen_count"], detail["library_count"]) == (3, 1)
    # Dated releases sort first; the undated one is kept rather than dropped.
    assert [(r["musicbrainz_id"], r["country"], r["label"]) for r in releases] == [
        ("detail-uk", "United Kingdom", "Parlophone"),
        ("detail-undated", None, None),
    ]
    assert (mine["rating"], mine["listen_count"], mine["is_favorite"], mine["in_library"]) == (
        4, 2, 1, 1,
    )
    assert (theirs["rating"], theirs["listen_count"], theirs["is_favorite"], theirs["in_library"]) == (
        2, 1, None, 0,
    )
    assert missing == []


@pytest.mark.integration
def test_release_without_release_group_is_rejected_before_any_load(mysql_engine, tmp_path):
    records = [release("rejected-1"), release("rejected-2")]
    del records[1]["release_group"]
    path = write_chunk(tmp_path / "rejected.jsonl", records)

    with pytest.raises(ValueError, match="release_group is required"):
        load_chunk(mysql_engine, path)

    assert scalar(
        mysql_engine, "SELECT COUNT(*) FROM `Release` WHERE musicbrainz_id LIKE 'rejected-%%'"
    ) == 0


@pytest.mark.integration
def test_example_workload_runs_against_the_album_and_release_schema(mysql_engine):
    sql = Path("queries/queries.sql").read_text(encoding="utf-8")
    statements = [s.strip() for s in sql.split(";")]
    statements = [s for s in statements if re.sub(r"--.*", "", s).strip()]
    columns = {}
    with mysql_engine.connect() as conn:
        for statement in statements:
            result = conn.exec_driver_sql(statement)
            columns[statement] = set(result.keys())
            result.fetchall()

    dream_pop = next(s for s in statements if "dream pop" in s)
    assert "first_release_date_precision" in columns[dream_pop]
