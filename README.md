# [music-db-project]— DSCI 551 Fall 2026

todo

## Overview

One paragraph: application domain, problem, data source(s).

## Repository Structure

(brief description of each folder above)

## Reproducing This Project

### 1. Data Acquisition

    pip install -r data-acquisition/requirements.txt
    python data-acquisition/musicbrainz_2010s_collector.py

### 2. Database Setup

    docker compose up -d mysql
    mysql -h 127.0.0.1 -P 3307 -u root -pexample music < database/schema.sql
    mysql -h 127.0.0.1 -P 3307 -u root -pexample music < database/migrations/001_add_artist_musicbrainz_id.sql

### 3. Airflow ETL

The `music_releases_test_etl` DAG streams
`data-acquisition/raw/release.tar.xz`, normalizes up to `MAX_RECORDS`, and
loads countries, labels, artists, albums, genres, and their relationships.
The load is split into dimension, album, relationship, and verification tasks.
It is safe to run repeatedly. Mount the raw data directory into the scheduler
and configure the `db_music` MySQL Airflow connection before triggering the DAG.

### 4. Running the Query Workload

    mysql -u <user></user> -p <dbname></dbname> < queries/workload_queries.sql

### 5. Tests

Unit and DAG tests do not require Docker or a database:

    pytest -m "not integration"

MySQL integration tests start an isolated container and exercise the real load
SQL, including idempotency and transaction rollback:

    pytest -m integration

Docker must be running for integration tests.

### 6. Interface

    streamlit run interface/app.py

## Data Source

- Source: MusicBrainz API
- Docs: [https://musicbrainz.org/doc/MusicBrainz_API](https://musicbrainz.org/doc/MusicBrainz_API)
- Scope: [genres/date range/etc.]

## Notes

Any environment quirks, credentials setup (never commit real passwords —
use a `.env.example` file), known limitations.
