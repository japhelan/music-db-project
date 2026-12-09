# music-db-project - DSCI 551 Fall 2026

## Overview

This project builds a MySQL music database from MusicBrainz release data.
A single Airflow pipeline acquires the release data, normalizes artists,
labels, countries, albums, genres, and relationships, loads them into the
database, and generates synthetic listening history.

## Repository Structure

- `dags/` - the `music_pipeline` Airflow DAG
- `include/` - pipeline code: acquisition, schema setup, ETL, synthetic data
- `data_acquisition/` - local dump (`raw/`), staging, and audit output
- `notebooks/` - exploratory data notebooks
- `database/` - MySQL schema and migrations
- `queries/` - example SQL query workload
- `interface/` - Streamlit app (search, filters, user and listening forms)
- `physical-design/` - indexing experiments: EXPLAIN output, benchmarks, and analysis
- `tests/` - unit, DAG, and MySQL integration tests
- `docs/` - project design notes
- `proposal/` - project proposal PDF
- `report/` - final report PDF and ER diagram
- `logs/` - Airflow logs (generated, not tracked)

The project has no NoSQL component.

## Reproducing This Project

### 1. Run the Pipeline

One Airflow DAG, `music_pipeline`, builds the whole database:

1. `setup_database` - applies `database/schema.sql` and every migration
   (idempotent, safe to rerun).
2. `stage_archive` - streams the MusicBrainz release dump, keeps releases in the
   date range (default: all years), and writes JSONL chunks. It uses
   `data_acquisition/raw/release.tar.xz` when present; otherwise it streams the
   latest official dump from MusicBrainz (~23 GB, nothing saved to disk). A
   filtered pass over the whole dump takes hours; set
   `MUSIC_RELEASES_MAX_RECORDS` for a quick trial.
3. `load_chunk_task` - loads each chunk in its own idempotent transaction.
4. `cleanup_staging` - verifies the load, writes an audit manifest to
   `data_acquisition/audit/`, and removes staging.
5. `generate_synthetic_data` - replaces the seeded synthetic users and their
   library, listening, and rating history (first-listen columns included).

```bash
cp .env.example .env
python -m pip install -r requirements-dev.txt
astro dev start          # Airflow + the MySQL container (db_music connection)
astro dev run dags trigger music_pipeline
```

Configure runs with environment variables in `.env` (all optional). Astro only
reads `.env` at startup, so run `astro dev restart` after changing it:

| Variable                                           | Default                                 | Meaning                                                                  |
| -------------------------------------------------- | --------------------------------------- | ------------------------------------------------------------------------ |
| `MUSIC_RELEASES_SOURCE`                          | `data_acquisition/raw/release.tar.xz` | Local archive; downloaded when missing                                   |
| `MUSIC_RELEASES_DATE_START` / `_END`           | empty (all years)                       | Inclusive release date window, e.g. `2018-01-01` / `2018-12-31`      |
| `MUSIC_RELEASES_MAX_RECORDS`                     | `1000000`                             | Cap on matching releases (0 = no cap); the task log warns when it is hit |
| `MUSIC_RELEASES_CHUNK_SIZE`                      | `5000`                                | Releases per chunk                                                       |
| `MUSICBRAINZ_CONTACT`                            | this repo URL                           | Contact in the download User-Agent                                       |
| `MUSIC_SYNTHETIC_USERS`                          | `100`                                 | Synthetic users (0 skips the stage)                                      |
| `MUSIC_SYNTHETIC_AVG_LIBRARY` / `_AVG_LISTENS` | `40` / `200`                        | Average library size / listens per user                                  |
| `MUSIC_SYNTHETIC_RATING_RATE`                    | `0.4`                                 | Share of listened albums that get a 1-5 rating                           |
| `MUSIC_SYNTHETIC_SEED`                           | unset                                   | Seed for reproducible synthetic data                                     |

Generated users use `@synthetic.example` emails. Each run deletes and replaces
only those users and their rating/library/listening rows, so real users are
untouched.

The synthetic stage can also be run on its own against any loaded database:

```bash
MYSQL_HOST=127.0.0.1 MYSQL_PORT=3307 MYSQL_PASSWORD=example \
  python -m include.synthetic_data --users 200 --seed 42
```

### 2. Running the Query Workload

```bash
docker exec -i music-mysql mysql -uroot -pexample music \
  < queries/queries.sql
```

The `music-mysql` container is started by `astro dev start`. Adjust the
password if you changed `MYSQL_ROOT_PASSWORD` in `.env`.

### 3. Running the Streamlit Interface

```bash
docker compose -f interface/docker-compose.yml up -d --build streamlit
```

The Streamlit container connects to the MySQL container started by Astro
(`music-mysql`, published on `MYSQL_PORT`, default 3307).

Open `http://localhost:8501`. The app provides text search and filters for
genre, country, label, release year, and average rating, plus forms to create
users and record listening instances. Listening history shows first-listen
flags/dates and per-user listen counts; album search shows total listens.
Search must be submitted, and the interface loads only the selected view.
To choose an album for listening or library forms, search by title or artist;
an optional artist filter and paging help narrow or browse the matches. Release
dates and album IDs distinguish similarly named releases.

### 4. Tests

Unit and DAG tests do not require Docker or a database:

```bash
pytest -m "not integration"
```

MySQL integration tests start an isolated container:

```bash
pytest -m integration
```

Docker must be running for integration tests.

## Data Source

- Source: [MusicBrainz](https://musicbrainz.org/)
- API documentation: [MusicBrainz API](https://musicbrainz.org/doc/MusicBrainz_API)

## Notes

Never commit real passwords. Use `.env.example` as a template for local setup.
The `example` MySQL password in `.env.example` and the compose files is a
throwaway credential for local development only.
