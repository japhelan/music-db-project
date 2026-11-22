"""
MusicBrainz 2018 Release Data Collector
==========================================

Pulls release data for records released in 2018 (2018-01-01 to 2018-12-31)
from the MusicBrainz API, using the official musicbrainzngs client library,
which automatically respects MusicBrainz's 1-request-per-second rate limit.

Setup:
    pip install musicbrainzngs --break-system-packages

Before running:
    - Fill in CONTACT below with your real email or a GitHub repo URL.
      MusicBrainz requires a meaningful User-Agent identifying your app.
    - Optionally set GENRE_FILTER to scope the dataset (recommended --
      see note at the bottom of this file).

Output:
    releases_2018.jsonl   - one full JSON record per line, one per release
    releases_2018.csv     - flattened summary table for quick inspection

The script is resumable: if interrupted (e.g. overnight run cut short),
re-running it skips releases already saved in the JSONL file.
"""

import musicbrainzngs
import json
import csv
import time
import os
from pathlib import Path

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

APP_NAME = "DSCI551-CourseProject"
APP_VERSION = "0.1"
CONTACT = os.environ.get(
    "MUSICBRAINZ_CONTACT",
    "https://github.com/japhelan/music-db-project",
)

musicbrainzngs.set_useragent(APP_NAME, APP_VERSION, CONTACT)

# Restrict to a genre/tag to keep the dataset a manageable, meaningful size.
# Set to None to pull across all genres in the date range (NOT recommended --
# see note at bottom of file).
GENRE_FILTER = None  # e.g. "rock", "hip hop", "electronic"

DATE_START = "2018-01-01"
DATE_END = "2018-12-31"

PAGE_SIZE = 100  # max page size allowed by the MusicBrainz search API
MAX_RESULTS = 20000  # safety cap on total releases pulled in one run
MAX_SEARCH_RESULTS = 500  # MusicBrainz rejects offsets that retrieve >500 results
DATA_DIR = Path(__file__).resolve().parent / "raw"
JSONL_PATH = str(DATA_DIR / "releases_2018.jsonl")
CSV_PATH = str(DATA_DIR / "releases_2018.csv")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def load_seen_mbids(path):
    """Read MBIDs already saved so re-runs don't re-fetch or duplicate them."""
    seen = set()
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    seen.add(json.loads(line)["id"])
                except (json.JSONDecodeError, KeyError):
                    continue
    return seen


def build_query():
    """Build a Lucene-syntax query string for the MusicBrainz search API."""
    query = f"date:[{DATE_START} TO {DATE_END}]"
    if GENRE_FILTER:
        query += f' AND tag:"{GENRE_FILTER}"'
    return query


def fetch_page(query, offset):
    """
    Fetch one page of release search results. musicbrainzngs already
    throttles to 1 req/sec internally; we add retry-with-backoff on
    top in case of transient 503s under load.
    """
    for attempt in range(5):
        try:
            return musicbrainzngs.search_releases(
                query=query, limit=PAGE_SIZE, offset=offset
            )
        except musicbrainzngs.WebServiceError as exc:
            wait = 2**attempt
            print(f"  [warn] request failed ({exc}); retrying in {wait}s...")
            time.sleep(wait)
    raise RuntimeError(f"Failed to fetch offset={offset} after 5 attempts")


def flatten_release(release):
    """Extract the fields most useful for a relational load into a flat dict."""
    artist_credit = release.get("artist-credit", [])
    artist_names = "; ".join(
        c["artist"]["name"]
        for c in artist_credit
        if isinstance(c, dict) and "artist" in c
    )
    # API results use "label-info-list"; database dump records use "label-info".
    label_info = release.get("label-info-list") or release.get("label-info") or []
    label_name = (label_info[0].get("label") or {}).get("name") if label_info else None
    track_count = release.get("medium-track-count") or release.get("track-count")
    if track_count is None and release.get("media"):
        track_count = sum(m.get("track-count") or 0 for m in release["media"])

    return {
        "mbid": release.get("id"),
        "title": release.get("title"),
        "date": release.get("date"),
        "country": release.get("country"),
        "status": release.get("status"),
        "artist_names": artist_names,
        "label": label_name,
        "track_count": track_count,
    }


def write_csv_from_jsonl():
    """Rebuild the CSV summary from the full JSONL history (idempotent)."""
    if not os.path.exists(JSONL_PATH):
        return
    rows = []
    with open(JSONL_PATH, "r", encoding="utf-8") as f:
        for line in f:
            try:
                rows.append(flatten_release(json.loads(line)))
            except json.JSONDecodeError:
                continue
    if not rows:
        return
    with open(CSV_PATH, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


# ---------------------------------------------------------------------------
# Main collection loop
# ---------------------------------------------------------------------------


def main():
    query = build_query()
    print(f"Query: {query}")

    seen_mbids = load_seen_mbids(JSONL_PATH)
    if seen_mbids:
        print(f"Resuming: {len(seen_mbids)} releases already saved")
    else:
        print("Starting fresh")

    # First request just to learn the total result count.
    first_page = fetch_page(query, offset=0)
    total_available = first_page.get("release-count", 0)
    total_to_fetch = min(total_available, MAX_RESULTS, MAX_SEARCH_RESULTS)
    print(
        f"MusicBrainz reports {total_available} matching releases; "
        f"fetching up to {total_to_fetch}"
    )
    if total_available > total_to_fetch and total_to_fetch == MAX_SEARCH_RESULTS:
        print(
            "  [warn] MusicBrainz limits each search query to 500 results; "
            "use a narrower filter to collect a different subset."
        )

    jsonl_file = open(JSONL_PATH, "a", encoding="utf-8")
    fetched = 0
    offset = 0

    while offset < total_to_fetch:
        page = first_page if offset == 0 else fetch_page(query, offset)
        releases = page.get("release-list", [])
        if not releases:
            break

        for release in releases:
            mbid = release.get("id")
            if mbid in seen_mbids:
                continue
            jsonl_file.write(json.dumps(release) + "\n")
            jsonl_file.flush()
            seen_mbids.add(mbid)
            fetched += 1

        offset += PAGE_SIZE
        print(
            f"  fetched {fetched} new releases so far (offset {offset}/{total_to_fetch})"
        )
        time.sleep(0.1)  # small extra buffer on top of musicbrainzngs's own throttling

    jsonl_file.close()
    write_csv_from_jsonl()
    print(f"Done. {fetched} new releases saved to {JSONL_PATH} and {CSV_PATH}")


if __name__ == "__main__":
    main()
