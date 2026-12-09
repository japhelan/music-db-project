import json

import pytest
from sqlalchemy import text

from include.streaming_etl import load_chunk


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
