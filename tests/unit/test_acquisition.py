import io
import json
import tarfile

import pytest

from include import acquisition
from include.acquisition import date_in_range, parse_date_range
from include.streaming_etl import stage_chunks


def archive_bytes(releases):
    payload = "\n".join(json.dumps(r) for r in releases).encode("utf-8")
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:xz") as archive:
        info = tarfile.TarInfo("mbdump/release")
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))
    return buffer.getvalue()


def release(index, date):
    return {
        "id": f"album-{index}",
        "title": f"T{index}",
        "date": date,
        "release-group": {"id": f"group-{index}", "title": f"T{index}"},
    }


RELEASES = [
    release(1, "2017-12-31"),
    release(2, "2018"),
    release(3, "2018-06"),
    release(4, "2018-12-31"),
    release(5, "2019-01-01"),
    release(6, None),
    release(7, "2018-13-45"),
]


def test_parse_date_range_validates_and_normalizes():
    assert parse_date_range("2018-01-01", "2018-12-31") == ("2018-01-01", "2018-12-31")
    assert parse_date_range("2018", "2019") == ("2018-01-01", "2019-01-01")
    assert parse_date_range("", "") is None
    assert parse_date_range("2018", None) == ("2018-01-01", "9999-12-31")
    with pytest.raises(ValueError):
        parse_date_range("2019", "2018")
    with pytest.raises(ValueError):
        parse_date_range("last year", "2018")


def test_date_in_range_handles_partial_and_missing_dates():
    window = ("2018-01-01", "2018-12-31")
    assert date_in_range("2018", window)
    assert date_in_range("2018-06", window)
    assert not date_in_range("2019-01-01", window)
    assert not date_in_range(None, window)
    assert not date_in_range("garbage", window)


def test_stage_chunks_keeps_only_releases_in_date_range(tmp_path):
    archive = tmp_path / "release.tar.xz"
    archive.write_bytes(archive_bytes(RELEASES))

    manifest = stage_chunks(
        archive,
        tmp_path / "run",
        chunk_size=10,
        date_range=("2018-01-01", "2018-12-31"),
    )

    staged = [
        json.loads(line)["id"]
        for chunk in manifest["chunks"]
        for line in open(chunk["path"], encoding="utf-8")
    ]
    assert staged == ["album-2", "album-3", "album-4"]
    assert manifest["truncated"] is False
    assert manifest["date_range"] == ["2018-01-01", "2018-12-31"]


def test_max_records_counts_only_matching_releases(tmp_path):
    archive = tmp_path / "release.tar.xz"
    archive.write_bytes(archive_bytes(RELEASES))

    manifest = stage_chunks(
        archive,
        tmp_path / "run",
        chunk_size=10,
        max_records=2,
        date_range=("2018-01-01", "2018-12-31"),
    )

    assert manifest["records_staged"] == 2
    assert manifest["truncated"] is True


def test_stage_chunks_downloads_latest_dump_when_local_archive_is_missing(
    tmp_path, monkeypatch
):
    requested = []
    payload = archive_bytes(RELEASES)

    def fake_http_get(url):
        requested.append(url)
        if url.endswith("/LATEST"):
            return io.BytesIO(b"20260101-001001\n")
        return io.BytesIO(payload)

    monkeypatch.setattr(acquisition, "http_get", fake_http_get)

    manifest = stage_chunks(
        tmp_path / "missing.tar.xz",
        tmp_path / "run",
        chunk_size=10,
        date_range=("2018-01-01", "2018-12-31"),
    )

    assert requested[-1].endswith("/20260101-001001/release.tar.xz")
    assert manifest["source"] == requested[-1]
    assert manifest["records_staged"] == 3
