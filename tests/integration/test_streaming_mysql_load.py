import json
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import text

from include.streaming_etl import load_chunk
from interface.formatting import format_release_date
from interface.queries import build_album_lookup_query, build_search_query


@pytest.mark.integration
def test_load_chunk_is_idempotent_across_overlapping_chunks(mysql_engine, tmp_path):
    def record(album, label="label-1"):
        return {
            "id": album,
            "title": album,
            "date": "2018",
            "country": "US",
            "country_name": "United States",
            "artist_credits": [{"artist": {"id": "artist-1", "name": "Artist"}}],
            "labels": [{"id": label, "name": "Sub Pop"}],
            "genres": ["rock"],
        }

    chunks = []
    for name, albums in {"a": ["album-1", "album-2"], "b": ["album-2", "album-3"]}.items():
        path = tmp_path / f"chunk-{name}.jsonl"
        path.write_text("\n".join(json.dumps(record(a)) for a in albums) + "\n")
        chunks.append(path)

    for path in chunks + chunks:
        result = load_chunk(mysql_engine, path)
        assert result["expected"] == result["found"] == 2

    with mysql_engine.connect() as conn:

        def count(table):
            return conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar_one()

        assert count("Album") == 3
        assert count("Artist") == 1
        assert count("Album_Artist") == 3
        assert count("Genre_Album") == 3
        assert (
            conn.execute(
                text("SELECT COUNT(*) FROM Album WHERE label_id IS NOT NULL")
            ).scalar_one()
            == 3
        )


@pytest.mark.integration
def test_release_precision_is_loaded_updated_and_visible_in_search(mysql_engine, tmp_path):
    chunk = tmp_path / "dates.jsonl"

    def load(values):
        chunk.write_text(
            "\n".join(
                json.dumps({"id": f"precision-{i}", "title": f"Precision {i}", "date": value})
                for i, value in enumerate(values)
            ),
            encoding="utf-8",
        )
        load_chunk(mysql_engine, chunk)

    load(["2018", "2018-05", "2018-05-20", None, "2018-13"])
    with mysql_engine.connect() as conn:
        rows = conn.exec_driver_sql(
            "SELECT release_date, release_date_precision FROM Album "
            "WHERE musicbrainz_id LIKE %s ORDER BY musicbrainz_id",
            ("precision-%",),
        ).all()
    assert rows == [
        (date(2018, 1, 1), "year"),
        (date(2018, 5, 1), "month"),
        (date(2018, 5, 20), "day"),
        (None, None),
        (None, None),
    ]

    load(["2018-01-01", "2018-05", "2018-05-20", None, "2018-13"])
    with mysql_engine.connect() as conn:
        for builder in (build_search_query, build_album_lookup_query):
            sql, params = builder(search_text="Precision")
            results = conn.exec_driver_sql(sql, tuple(params)).mappings().all()
            assert {format_release_date(r["release_date"], r["release_date_precision"])
                    for r in results} == {
                        "2018-01-01", "2018-05", "2018-05-20", "date unknown",
                    }


@pytest.mark.integration
def test_workload_exposes_precision_with_release_dates(mysql_engine):
    statements = Path("queries/queries.sql").read_text(encoding="utf-8").split(";")
    with mysql_engine.connect() as conn:
        for index in (1, 2, 7, 8):
            assert "release_date_precision" in conn.exec_driver_sql(statements[index]).keys()
