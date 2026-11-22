"""
MusicBrainz 2018 Release Collector (database dump)
==================================================

The search API caps every query at 500 results, so it cannot return all
~189k releases from 2018. This script instead streams the official JSON dump
of the release table (https://data.metabrainz.org/pub/musicbrainz/data/json-dumps/),
decompresses it on the fly, and keeps only releases whose date is in 2018.
Nothing large is written to disk: the ~24 GB download is read as a stream and
only matching records are appended to releases_2018.jsonl (same file and format
used by musicbrainz_collector.py; MBIDs already saved are skipped).

Usage:
    python musicbrainz_dump_collector.py                 # full pass (hours)
    python musicbrainz_dump_collector.py --max-lines 200000   # quick test
"""

import argparse
import json
import re
import tarfile
import time
import urllib.request

try:
    from .musicbrainz_collector import (
        APP_NAME,
        APP_VERSION,
        CONTACT,
        DATE_END,
        DATE_START,
        JSONL_PATH,
        load_seen_mbids,
        write_csv_from_jsonl,
    )
except ImportError:
    from musicbrainz_collector import (
        APP_NAME,
        APP_VERSION,
        CONTACT,
        DATE_END,
        DATE_START,
        JSONL_PATH,
        load_seen_mbids,
        write_csv_from_jsonl,
    )

DUMP_BASE = "https://data.metabrainz.org/pub/musicbrainz/data/json-dumps"
RELEASE_MEMBER = "mbdump/release"

# Cheap byte-level prefilter so we only json-parse lines that mention a 2018 date.
YEAR_PATTERN = re.compile(rb'"date": ?"' + DATE_START[:4].encode())


class CountingReader:
    """Wrap a response to track compressed bytes read for progress output."""

    def __init__(self, raw):
        self.raw = raw
        self.count = 0

    def read(self, size=-1):
        data = self.raw.read(size)
        self.count += len(data)
        return data


def http_get(url):
    request = urllib.request.Request(
        url, headers={"User-Agent": f"{APP_NAME}/{APP_VERSION} ({CONTACT})"}
    )
    return urllib.request.urlopen(request, timeout=120)


def latest_dump_url():
    with http_get(f"{DUMP_BASE}/LATEST") as resp:
        folder = resp.read().decode().strip()
    return f"{DUMP_BASE}/{folder}/release.tar.xz"


def in_range(date):
    """True when a MusicBrainz date ('2018', '2018-06', '2018-06-08') is in range."""
    if not date:
        return False
    padded = date + DATE_START[len(date) :]
    return DATE_START <= padded <= DATE_END


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--max-lines", type=int, default=None, help="stop after N lines")
    args = parser.parse_args()

    seen = load_seen_mbids(JSONL_PATH)
    print(f"Already saved: {len(seen)} releases")

    url = latest_dump_url()
    print(f"Streaming {url}")

    scanned = saved = 0
    start = time.time()
    with http_get(url) as resp:
        counter = CountingReader(resp)
        total = int(resp.headers.get("Content-Length", 0))
        with tarfile.open(fileobj=counter, mode="r|xz") as tar, open(
            JSONL_PATH, "a", encoding="utf-8"
        ) as out:
            for member in tar:
                if member.name != RELEASE_MEMBER:
                    continue
                for line in tar.extractfile(member):
                    scanned += 1
                    if YEAR_PATTERN.search(line):
                        release = json.loads(line)
                        if in_range(release.get("date")) and release["id"] not in seen:
                            out.write(json.dumps(release) + "\n")
                            seen.add(release["id"])
                            saved += 1
                    if scanned % 100000 == 0:
                        out.flush()
                        pct = 100 * counter.count / total if total else 0
                        print(
                            f"  scanned {scanned:,} releases, saved {saved:,} new "
                            f"({pct:.1f}% downloaded, {time.time() - start:.0f}s)"
                        )
                    if args.max_lines and scanned >= args.max_lines:
                        break
                break

    write_csv_from_jsonl()
    print(f"Done. Scanned {scanned:,} releases, saved {saved:,} new to {JSONL_PATH}")


if __name__ == "__main__":
    main()
