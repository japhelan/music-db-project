# music-db-project - DSCI 551 Fall 2026

## Overview

This project builds a MySQL music database from MusicBrainz release data.
Airflow extracts release records, normalizes artists, labels, countries,
albums, genres, and relationships, and loads them into the database.

## Repository Structure

- `dags/` - Airflow DAG definitions
- `include/` - shared ETL Python functions
- `data-acquisition/` - MusicBrainz collectors and source data
- `database/` - MySQL schema and migrations
- `queries/` - SQL query exercises
- `tests/` - unit, DAG, and MySQL integration tests
- `docs/` - project design notes
- `proposal/` - course proposal sources and PDF
- `interface/`, `nosql/`, `physical-design/`, `report/`, `plugins/`, and `logs/` -
  reserved project directories

## Reproducing This Project

### 1. Data Acquisition

```bash
python -m pip install -r requirements.txt
python data-acquisition/musicbrainz_collector.py
```

### 2. Database Setup

Use the same credentials in `docker-compose.override.yml`,
`airflow_settings.yaml`, and `init_airflow.sh`.

```bash
docker compose up -d mysql
docker compose exec -T mysql mysql -uroot -pexample music \
  < database/schema.sql
```

### 3. Airflow ETL

The `music_releases_test_etl` DAG reads `data-acquisition/raw/release.tar.xz`,
normalizes up to `MAX_RECORDS`, and loads countries, labels, artists, albums,
genres, and relationships. Mount the raw data directory into the Airflow
container and configure the `db_music` MySQL connection before triggering the
DAG.

### 4. Running the Query Workload

```bash
docker compose exec -T mysql mysql -uroot -pexample music \
  < queries/test_basics.sql
```

### 5. Tests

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
