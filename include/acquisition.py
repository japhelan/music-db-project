"""Open MusicBrainz release dumps, either a local archive or the official download.

Both sources are read as a forward-only xz stream, so the ~23 GB dump is never
written to disk when it has to be downloaded.
"""

import os
import re
import tarfile
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from include.etl import normalize_release_date

DUMP_BASE = "https://data.metabrainz.org/pub/musicbrainz/data/json-dumps"
USER_AGENT = "DSCI551-CourseProject/0.1 ({})".format(
    os.getenv("MUSICBRAINZ_CONTACT", "https://github.com/japhelan/music-db-project")
)

# Inclusive (start, end) ISO dates.
DateRange = tuple[str, str]


def parse_date_range(start: str | None, end: str | None) -> DateRange | None:
    """Return a validated range, or None when neither bound is set."""
    start, end = (start or "").strip(), (end or "").strip()
    if not start and not end:
        return None
    start = normalize_release_date(start or "0001")
    end = normalize_release_date(end or "9999-12-31")
    if start is None or end is None:
        raise ValueError("date range bounds must be YYYY, YYYY-MM or YYYY-MM-DD")
    if start > end:
        raise ValueError("date range start must not be after its end")
    return start, end


def date_in_range(value: str | None, date_range: DateRange) -> bool:
    normalized = normalize_release_date(value)
    return normalized is not None and date_range[0] <= normalized <= date_range[1]


def year_prefilter(date_range: DateRange | None) -> re.Pattern[bytes] | None:
    """Cheap byte-level test so only plausible lines are parsed as JSON."""
    if date_range is None:
        return None
    years = "|".join(
        str(year) for year in range(int(date_range[0][:4]), int(date_range[1][:4]) + 1)
    )
    return re.compile(rb'"date": ?"(?:' + years.encode() + rb")")


def http_get(url: str):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(request, timeout=120)


def latest_dump_url() -> str:
    with http_get(f"{DUMP_BASE}/LATEST") as response:
        folder = response.read().decode().strip()
    return f"{DUMP_BASE}/{folder}/release.tar.xz"


def resolve_source(local_path: Path | None) -> str:
    """Prefer an existing local archive; otherwise use the latest official dump."""
    if local_path is not None and local_path.exists():
        return str(local_path)
    return latest_dump_url()


@contextmanager
def open_release_archive(source: str) -> Iterator[tarfile.TarFile]:
    if source.startswith(("http://", "https://")):
        with http_get(source) as response:
            with tarfile.open(fileobj=response, mode="r|xz") as tar:
                yield tar
    else:
        with tarfile.open(source, "r|xz") as tar:
            yield tar
