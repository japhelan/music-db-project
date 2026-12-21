import io
import json
import tarfile

import pytest

from include.streaming_etl import finalize_run, stage_chunks, write_atomic


def make_archive(path, lines, extra_files=None):
    members = {**(extra_files or {}), "releases.jsonl": "\n".join(lines)}
    with tarfile.open(path, "w:xz") as archive:
        for name, text in members.items():
            payload = text.encode("utf-8")
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))


def release(index, **overrides):
    return json.dumps(
        {
            "id": f"album-{index}",
            "title": f"T{index}",
            "release-group": {"id": f"group-{index}", "title": f"T{index}"},
            **overrides,
        }
    )


def test_stage_chunks_ignores_archive_metadata_files(tmp_path):
    archive = tmp_path / "releases.tar.xz"
    make_archive(
        archive,
        [release(1), release(2)],
        extra_files={"TIMESTAMP": "2026-11-07 10:52:24+00\n", "README": "not json\n"},
    )

    manifest = stage_chunks(archive, tmp_path / "run", chunk_size=10)

    assert manifest["records_staged"] == 2
    assert manifest["invalid_json_lines"] == 0


def test_stage_chunks_splits_rejects_bad_records_and_leaves_no_temp_files(tmp_path):
    archive = tmp_path / "releases.tar.xz"
    make_archive(
        archive,
        [release(1), release(2), "{broken", release(3, title=""), release(4), release(5)],
    )
    run_dir = tmp_path / "run"

    manifest = stage_chunks(archive, run_dir, chunk_size=2)

    assert [c["records"] for c in manifest["chunks"]] == [2, 1, 1]
    assert manifest["records_staged"] == 4
    assert manifest["records_rejected"] == 1
    assert manifest["invalid_json_lines"] == 1
    assert not list(run_dir.glob(".*.tmp"))
    assert (run_dir / "manifest.json").exists()


def test_stage_chunks_respects_max_records_and_clears_stale_chunks(tmp_path):
    archive = tmp_path / "releases.tar.xz"
    make_archive(archive, [release(i) for i in range(5)])
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "chunk-9999999.jsonl").write_text("stale")

    manifest = stage_chunks(archive, run_dir, chunk_size=2, max_records=3)

    assert manifest["records_staged"] == 3
    assert not (run_dir / "chunk-9999999.jsonl").exists()


def test_write_atomic_removes_temp_file_on_failure(tmp_path):
    target = tmp_path / "out.json"

    def fail(handle):
        handle.write("partial")
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        write_atomic(target, fail)

    assert not target.exists()
    assert list(tmp_path.iterdir()) == []


def test_finalize_run_keeps_audit_and_removes_staging(tmp_path):
    archive = tmp_path / "releases.tar.xz"
    make_archive(archive, [release(1), release(2)])
    run_dir = tmp_path / "run"
    stage_chunks(archive, run_dir, chunk_size=1)
    results = [
        {"chunk": "chunk-0000001.jsonl", "expected": 1, "found": 1, "skipped": {}},
        {"chunk": "chunk-0000002.jsonl", "expected": 1, "found": 1, "skipped": {}},
    ]

    audit_path = finalize_run(run_dir, tmp_path / "audit", "manual__1", results)

    assert not run_dir.exists()
    assert json.loads(audit_path.read_text())["releases_found"] == 2


def test_finalize_run_fails_when_albums_are_missing(tmp_path):
    archive = tmp_path / "releases.tar.xz"
    make_archive(archive, [release(1)])
    run_dir = tmp_path / "run"
    stage_chunks(archive, run_dir, chunk_size=1)
    results = [
        {
            "chunk": "chunk-0000001.jsonl", "expected": 1, "found": 1,
            "albums_expected": 1, "albums_found": 0,
        }
    ]

    with pytest.raises(RuntimeError, match="chunk-0000001"):
        finalize_run(run_dir, tmp_path / "audit", "manual__1", results)

    assert run_dir.exists()


def test_finalize_run_keeps_staging_when_verification_fails(tmp_path):
    archive = tmp_path / "releases.tar.xz"
    make_archive(archive, [release(1)])
    run_dir = tmp_path / "run"
    stage_chunks(archive, run_dir, chunk_size=1)
    results = [{"chunk": "chunk-0000001.jsonl", "expected": 1, "found": 0}]

    with pytest.raises(RuntimeError):
        finalize_run(run_dir, tmp_path / "audit", "manual__1", results)

    assert run_dir.exists()
