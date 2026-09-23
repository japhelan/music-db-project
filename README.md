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

    mysql -u <user></user> -p < database/schema.sql
    python data-cleaning/transform_and_load.py

### 3. Running the Query Workload

    mysql -u <user></user> -p <dbname></dbname> < queries/workload_queries.sql

### 4. Interface

    streamlit run interface/app.py

## Data Source

- Source: MusicBrainz API
- Docs: <https://musicbrainz.org/doc/MusicBrainz_API>
- Scope: [genres/date range/etc.]

## Notes

Any environment quirks, credentials setup (never commit real passwords —
use a `.env.example` file), known limitations.
