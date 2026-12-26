# music-db-project - DSCI 551 Fall 2026

## Overview

This project builds a MySQL music database from MusicBrainz release data.
A single Airflow pipeline acquires the release data, normalizes artists,
labels, countries, albums (release groups), releases, genres, and relationships, loads them into the
database, and generates synthetic listening history.

## Repository Structure

- `dags/` - the `music_pipeline` Airflow DAG
- `include/` - pipeline code: acquisition, schema setup, ETL, synthetic data
- `data_acquisition/` - local dump (`raw/`), staging, and audit output
- `notebooks/` - exploratory data notebooks
- `database/` - MySQL schema and migrations
- `queries/` - example SQL query workload
- `interface/` - Streamlit app (pages for browsing albums, listening history, and the library; album detail with release list and listening/library forms)
- `physical-design/` - indexing experiments: EXPLAIN output, benchmarks, and analysis
- `tests/` - unit, DAG, and MySQL integration tests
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

### Data model: albums and releases

An **`Album`** is a MusicBrainz *release group*: one row per album, however many
times it was released. A **`Release`** (quoted as `` `Release` `` in SQL, because
`RELEASE` is a reserved word) is one specific issue of an album, with its own
label, country, and date. Artists, genres, ratings, library entries, and
listening history attach to the album, so a user has one rating and one library
entry per album rather than one per issue.

- `Album.first_release_date` is the earliest known date across the album's
  releases and the source's own first-release date. The loader keeps the earliest
  date and, on a tie, the coarser precision.
- `Release.release_date` and `Album.first_release_date` store the earliest
  possible date for year-only or month-only source dates so date filters and
  ordering keep working. `release_date_precision` and
  `first_release_date_precision` record whether the source gave a year, month, or
  day; use them whenever displaying or interpreting a date. Date-window filtering
  compares the earliest possible date.
- Every release must carry a `release-group` in the source dump. Records without
  one are rejected and counted in the staging manifest.
- With a date range or `MUSIC_RELEASES_MAX_RECORDS`, only the releases that match
  are loaded, so an album's first release date reflects the loaded releases (and
  the source's own first-release date when present).

**Upgrading an existing database.** Migration `008` converts a database with the
old one-row-per-release `Album` table. It renames that table to `Release`, creates
the new `Album` table, and **deletes all user activity** (ratings, library
entries, and listening history) and the album-artist and album-genre links,
because they reference release ids that cannot be mapped to albums. User accounts
are kept. Run the pipeline afterwards: each release it reloads is linked to its
album, and synthetic data is regenerated. Converted releases that are not
reloaded keep a `NULL` `album_id` and do not appear in the app. Back up the
database first if you need the old activity:

```bash
docker exec music-mysql mysqldump -uroot -pexample music > music-backup.sql
```

The migration only runs its destructive steps while the old table is present, so
rerunning the pipeline afterwards does not reset new activity.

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

The synthetic stage can also be run on its own against a loaded database after
the schema migrations have been applied:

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

First, run the pipeline once to create or migrate the schema. Create a separate
database account for the app. Connect as a MySQL administrator (for example,
`docker exec -it music-mysql mysql -uroot -p`), replace the placeholder password
with a unique secret, and run the following for the default `music` database:

```sql
CREATE USER 'music_app'@'%' IDENTIFIED BY 'REPLACE_WITH_A_UNIQUE_PASSWORD';
GRANT SELECT ON music.Country TO 'music_app'@'%';
GRANT SELECT ON music.Label TO 'music_app'@'%';
GRANT SELECT ON music.Medium TO 'music_app'@'%';
GRANT SELECT ON music.Genre TO 'music_app'@'%';
GRANT SELECT ON music.Artist TO 'music_app'@'%';
GRANT SELECT ON music.Album TO 'music_app'@'%';
GRANT SELECT ON music.`Release` TO 'music_app'@'%';
GRANT SELECT ON music.Album_Artist TO 'music_app'@'%';
GRANT SELECT ON music.Genre_Album TO 'music_app'@'%';
GRANT SELECT, INSERT, UPDATE ON music.`User` TO 'music_app'@'%';
GRANT SELECT, INSERT, UPDATE ON music.Rating TO 'music_app'@'%';
GRANT SELECT, INSERT, UPDATE ON music.Listening_Instance TO 'music_app'@'%';
GRANT SELECT, INSERT, UPDATE, DELETE ON music.Library_Instance TO 'music_app'@'%';
```

Use the database name configured in `.env` if it differs from `music`. Store the
account name and password as `MUSIC_APP_DB_USER` and `MUSIC_APP_DB_PASSWORD` in
the untracked `.env`; avoid putting real passwords in shell history or committed
files. Account provisioning is a one-time step, including for existing MySQL
volumes. The pipeline continues using its separate Airflow connection.

```bash
docker compose --env-file .env -f interface/docker-compose.yml up -d --build streamlit
```

The Streamlit container connects to the MySQL container started by Astro
(`music-mysql`, published on `MYSQL_PORT`, default 3307).

Open `http://localhost:8501` and create an account with an email and password of
at least 12 characters. Passwords are stored as Argon2 hashes. Existing and
synthetic users have no password and cannot sign in or be claimed by registering
their email; create a new account with a different email. The `synthetic.example`
domain is reserved because the pipeline replaces users in that domain. Listening and library
entries are limited to the signed-in user, while album-level counts and average
ratings are shared. Signing out clears the app session.

The app has three pages, listed in the sidebar:

- **Browse** - text search (title or artist) and filters for genre, artist country,
  label, first release year, and minimum average rating sit at the top of the page.
  Filters apply when you press **Search**, and **Reset** clears them; they are kept
  while you visit the other pages. Each album appears once, with its type, first
  release date, release count, labels, artists, average rating, and total listens,
  25 per page. **Select a row** to open the album's detail panel below the table.
- **Album detail panel** - shows the album's artists, genres, rating and listen
  statistics, and a table of its releases (date, country, label, and a MusicBrainz
  link). It also holds the forms to **record a listen** (medium, date, optional
  rating, first-listen flag) and to **add the album to your library** or update its
  favorite flag. Your own rating, listen count, and library status are summarized
  above the forms.
- **My listening** and **My library** - your listening history (with first-listen
  flags and dates, listen numbers, and ratings) and your library, where entries can
  be removed.

The first release date and album IDs distinguish similarly named albums. Existing
accounts must be granted `SELECT` on `Release` as above.

The app binds to localhost by default. **Do not expose it publicly as-is:**
deployments still need HTTPS, login and registration rate limiting, secure account
recovery, and appropriate network restrictions on MySQL. The shared app database
account can access all users' rows; user isolation is enforced by the application,
not per-user MySQL accounts. There is no password reset or account recovery flow.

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
