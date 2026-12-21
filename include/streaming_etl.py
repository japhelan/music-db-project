"""Streaming, chunked helpers for ingesting very large MusicBrainz archives.

Nothing here holds more than one chunk of records in memory. Chunks are staged
as JSONL files, loaded one at a time, and removed after a successful run while
an audit manifest is preserved.
"""

import json
import logging
import os
import re
import shutil
import uuid
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

from sqlalchemy import bindparam, text

from include.acquisition import (
    DateRange,
    date_in_range,
    open_release_archive,
    resolve_source,
    year_prefilter,
)
from include.etl import is_data_member, normalize_source_record, transform_records

LOGGER = logging.getLogger(__name__)

SCAN_LOG_INTERVAL = 500_000
CHUNK_PATTERN = "chunk-*.jsonl"
MANIFEST_NAME = "manifest.json"
ID_TABLES = {
    "Label": "musicbrainz_id",
    "Artist": "musicbrainz_id",
    "Album": "musicbrainz_id",
    "Release": "musicbrainz_id",
    "Genre": "genre_name",
}


def safe_run_id(run_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", run_id)


def write_atomic(path: Path, write: Callable[[Any], None]) -> None:
    """Write via a uniquely named temp file, then atomically rename into place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with tmp_path.open("w", encoding="utf-8") as handle:
            write(handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    write_atomic(path, lambda handle: json.dump(payload, handle, indent=2))


def iter_source_records(
    source: str | Path,
    max_records: int | None = None,
    stats: dict[str, int] | None = None,
    date_range: DateRange | None = None,
) -> Iterator[dict[str, Any]]:
    """Stream normalized records from a local or remote tar.xz release dump.

    With `date_range`, only releases whose date falls inside it are yielded and
    max_records counts those matches.
    """
    stats = stats if stats is not None else {}
    stats.setdefault("invalid_json", 0)
    stats.setdefault("scanned", 0)
    prefilter = year_prefilter(date_range)
    yielded = 0
    with open_release_archive(str(source)) as tar:
        for member in tar:
            if not is_data_member(member):
                continue
            file = tar.extractfile(member)
            if not file:
                continue
            with file:
                for line in file:
                    if max_records and yielded >= max_records:
                        return
                    if not line.strip():
                        continue
                    stats["scanned"] += 1
                    if stats["scanned"] % SCAN_LOG_INTERVAL == 0:
                        LOGGER.info(
                            "Scanned %s releases, matched %s",
                            f"{stats['scanned']:,}",
                            f"{yielded:,}",
                        )
                    if prefilter and not prefilter.search(line):
                        continue
                    try:
                        raw = json.loads(line.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                        stats["invalid_json"] += 1
                        LOGGER.warning("Skipping invalid JSONL record: %s", exc)
                        continue
                    if not isinstance(raw, dict):
                        continue
                    if date_range and not date_in_range(raw.get("date"), date_range):
                        continue
                    yielded += 1
                    yield normalize_source_record(raw)


def batched(records: Iterable[dict[str, Any]], size: int) -> Iterator[list[dict]]:
    batch: list[dict] = []
    for record in records:
        batch.append(record)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch


def split_valid_records(
    batch: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    """Return records that pass transform validation and the number rejected."""
    try:
        transform_records(batch)
        return batch, 0
    except ValueError:
        pass

    valid = []
    for record in batch:
        try:
            transform_records([record])
        except ValueError as exc:
            LOGGER.warning("Skipping invalid record %s: %s", record.get("id"), exc)
        else:
            valid.append(record)
    return valid, len(batch) - len(valid)


def clear_staging(run_dir: Path) -> None:
    """Remove stale chunks and temp files so a retried extract starts clean."""
    if not run_dir.exists():
        return
    for pattern in (CHUNK_PATTERN, ".*.tmp", MANIFEST_NAME):
        for stale in run_dir.glob(pattern):
            stale.unlink(missing_ok=True)


def stage_chunks(
    source_path: Path | None,
    run_dir: Path,
    chunk_size: int,
    max_records: int | None = None,
    date_range: DateRange | None = None,
) -> dict[str, Any]:
    """Stream the dump into fixed-size JSONL chunks and write a manifest.

    Uses `source_path` when it exists, otherwise streams the latest official dump.
    """
    if chunk_size < 1:
        raise ValueError("chunk_size must be positive")

    source = resolve_source(source_path)
    clear_staging(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)

    stats: dict[str, int] = {}
    chunks = []
    rejected = 0

    for index, batch in enumerate(
        batched(
            iter_source_records(source, max_records, stats, date_range), chunk_size
        ),
        start=1,
    ):
        valid, batch_rejected = split_valid_records(batch)
        rejected += batch_rejected
        if not valid:
            continue
        chunk_path = run_dir / f"chunk-{index:07d}.jsonl"
        write_atomic(
            chunk_path,
            lambda handle, rows=valid: handle.writelines(
                json.dumps(row, ensure_ascii=False) + "\n" for row in rows
            ),
        )
        chunks.append({"path": str(chunk_path), "records": len(valid)})

    staged = sum(chunk["records"] for chunk in chunks)
    manifest = {
        "source": source,
        "date_range": list(date_range) if date_range else None,
        "chunk_size": chunk_size,
        "max_records": max_records,
        "records_scanned": stats.get("scanned", 0),
        "chunks": chunks,
        "records_staged": staged,
        "records_rejected": rejected,
        "truncated": bool(max_records) and staged + rejected >= max_records,
        "invalid_json_lines": stats.get("invalid_json", 0),
    }
    write_json_atomic(run_dir / MANIFEST_NAME, manifest)
    return manifest


def read_chunk(chunk_path: Path) -> list[dict[str, Any]]:
    with chunk_path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def fetch_ids(connection, table: str, keys: list[str]) -> dict[str, int]:
    """Resolve surrogate ids for just the keys in the current chunk."""
    key_column = ID_TABLES.get(table)
    if key_column is None:
        raise ValueError(f"Unsupported table: {table}")
    if not keys:
        return {}
    result = connection.execute(
        text(
            f"SELECT id, {key_column} FROM `{table}` WHERE {key_column} IN :keys"
        ).bindparams(bindparam("keys", expanding=True)),
        {"keys": keys},
    )
    return {row._mapping[key_column]: row._mapping["id"] for row in result}


def load_chunk(engine, chunk_path: Path) -> dict[str, Any]:
    """Transform and load one chunk in a single idempotent transaction."""
    transformed = transform_records(read_chunk(chunk_path))
    albums = transformed["album_list"]
    releases = transformed["release_list"]
    skipped = {"album_artist": 0, "genre_album": 0}

    with engine.begin() as conn:
        if transformed["country_list"]:
            conn.execute(
                text("""
                    INSERT INTO Country (id, name)
                    VALUES (:id, :name)
                    ON DUPLICATE KEY UPDATE
                        name = IF(VALUES(name) = id, name, VALUES(name))
                """),
                transformed["country_list"],
            )
        if transformed["label_list"]:
            conn.execute(
                text("""
                    INSERT INTO Label (name, musicbrainz_id)
                    VALUES (:name, :musicbrainz_id)
                    ON DUPLICATE KEY UPDATE name = VALUES(name)
                """),
                transformed["label_list"],
            )
        if transformed["artist_list"]:
            conn.execute(
                text("""
                    INSERT INTO Artist (name, musicbrainz_id, country_id)
                    VALUES (:name, :musicbrainz_id, :country_id)
                    ON DUPLICATE KEY UPDATE
                        name = VALUES(name),
                        country_id = COALESCE(VALUES(country_id), country_id)
                """),
                transformed["artist_list"],
            )
        if transformed["genre_list"]:
            conn.execute(
                text("""
                    INSERT INTO Genre (genre_name)
                    VALUES (:genre_name)
                    ON DUPLICATE KEY UPDATE genre_name = VALUES(genre_name)
                """),
                [{"genre_name": genre} for genre in transformed["genre_list"]],
            )

        label_ids = fetch_ids(
            conn,
            "Label",
            sorted(
                {
                    r["label_musicbrainz_id"]
                    for r in releases
                    if r["label_musicbrainz_id"]
                }
            ),
        )
        if albums:
            # MySQL applies the assignments left to right, so the precision must
            # be updated before first_release_date: both compare against the
            # stored date. A tie keeps the stored (possibly coarser) precision.
            conn.execute(
                text("""
                    INSERT INTO Album
                        (title, primary_type, first_release_date,
                         first_release_date_precision, musicbrainz_id)
                    VALUES
                        (:title, :primary_type, :first_release_date,
                         :first_release_date_precision, :musicbrainz_id)
                    ON DUPLICATE KEY UPDATE
                        title = VALUES(title),
                        primary_type = COALESCE(VALUES(primary_type), primary_type),
                        first_release_date_precision = IF(
                            VALUES(first_release_date) IS NOT NULL
                                AND (first_release_date IS NULL
                                     OR VALUES(first_release_date) < first_release_date),
                            VALUES(first_release_date_precision),
                            first_release_date_precision),
                        first_release_date = IF(
                            VALUES(first_release_date) IS NOT NULL
                                AND (first_release_date IS NULL
                                     OR VALUES(first_release_date) < first_release_date),
                            VALUES(first_release_date),
                            first_release_date)
                """),
                albums,
            )

        album_mbids = [album["musicbrainz_id"] for album in albums]
        album_ids = fetch_ids(conn, "Album", album_mbids)

        if releases:
            conn.execute(
                text("""
                    INSERT INTO `Release`
                        (album_id, title, label_id, country_id, release_date,
                         release_date_precision, musicbrainz_id)
                    VALUES
                        (:album_id, :title, :label_id, :country_id, :release_date,
                         :release_date_precision, :musicbrainz_id)
                    ON DUPLICATE KEY UPDATE
                        album_id = VALUES(album_id),
                        title = VALUES(title),
                        label_id = VALUES(label_id),
                        country_id = VALUES(country_id),
                        release_date = VALUES(release_date),
                        release_date_precision = VALUES(release_date_precision)
                """),
                [
                    {
                        "album_id": album_ids[release["album_musicbrainz_id"]],
                        "title": release["title"],
                        "label_id": label_ids.get(release["label_musicbrainz_id"]),
                        "country_id": release["country_id"],
                        "release_date": release["release_date"],
                        "release_date_precision": release["release_date_precision"],
                        "musicbrainz_id": release["musicbrainz_id"],
                    }
                    for release in releases
                ],
            )

        release_mbids = [release["musicbrainz_id"] for release in releases]
        release_ids = fetch_ids(conn, "Release", release_mbids)

        artist_ids = fetch_ids(
            conn,
            "Artist",
            sorted(
                {i["artist_musicbrainz_id"] for i in transformed["album_artist_list"]}
            ),
        )
        album_artist_rows = []
        for item in transformed["album_artist_list"]:
            artist_id = artist_ids.get(item["artist_musicbrainz_id"])
            album_id = album_ids.get(item["album_musicbrainz_id"])
            if artist_id is None or album_id is None:
                skipped["album_artist"] += 1
                continue
            album_artist_rows.append(
                {
                    "artist_id": artist_id,
                    "album_id": album_id,
                    "is_primary": item["is_primary"],
                }
            )
        if album_artist_rows:
            conn.execute(
                text("""
                    INSERT INTO Album_Artist (artist_id, album_id, is_primary)
                    VALUES (:artist_id, :album_id, :is_primary)
                    ON DUPLICATE KEY UPDATE is_primary = (is_primary OR VALUES(is_primary))
                """),
                album_artist_rows,
            )

        genre_ids = fetch_ids(conn, "Genre", transformed["genre_list"])
        genre_album_rows = []
        for item in transformed["genre_album_list"]:
            genre_id = genre_ids.get(item["genre_name"])
            album_id = album_ids.get(item["album_musicbrainz_id"])
            if genre_id is None or album_id is None:
                skipped["genre_album"] += 1
                continue
            genre_album_rows.append({"genre_id": genre_id, "album_id": album_id})
        if genre_album_rows:
            conn.execute(
                text("""
                    INSERT INTO Genre_Album (genre_id, album_id, is_primary)
                    VALUES (:genre_id, :album_id, false)
                    ON DUPLICATE KEY UPDATE is_primary = VALUES(is_primary)
                """),
                genre_album_rows,
            )

    if any(skipped.values()):
        LOGGER.warning(
            "Skipped unresolved relationships in %s: %s", chunk_path, skipped
        )

    return {
        "chunk": chunk_path.name,
        "expected": len(set(release_mbids)),
        "found": len(release_ids),
        "albums_expected": len(set(album_mbids)),
        "albums_found": len(album_ids),
        "skipped": skipped,
    }


def finalize_run(
    run_dir: Path,
    audit_dir: Path,
    run_id: str,
    load_results: list[dict[str, Any]],
) -> Path:
    """Fail on any load mismatch, then keep an audit manifest and drop staging."""
    manifest = json.loads((run_dir / MANIFEST_NAME).read_text(encoding="utf-8"))
    mismatched = [
        r["chunk"]
        for r in load_results
        if r["expected"] != r["found"]
        or r.get("albums_expected", 0) != r.get("albums_found", 0)
    ]

    audit = {
        "run_id": run_id,
        **{k: v for k, v in manifest.items() if k != "chunks"},
        "chunk_count": len(manifest["chunks"]),
        "chunks": [
            {"name": Path(chunk["path"]).name, "records": chunk["records"]}
            for chunk in manifest["chunks"]
        ],
        "load_results": load_results,
        "releases_expected": sum(r["expected"] for r in load_results),
        "releases_found": sum(r["found"] for r in load_results),
    }
    audit_path = audit_dir / f"{safe_run_id(run_id)}.json"
    write_json_atomic(audit_path, audit)

    if mismatched or len(load_results) != len(manifest["chunks"]):
        raise RuntimeError(
            f"Load verification failed; staging kept. Mismatched chunks: {mismatched}"
        )

    shutil.rmtree(run_dir)
    return audit_path
