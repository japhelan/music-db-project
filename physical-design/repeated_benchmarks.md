# Repeated Query Benchmarks

This document records the repeated `EXPLAIN ANALYZE` tests used in the Query-Processing and Performance Analysis section of [`report/jp_report.tex`](../report/jp_report.tex). Earlier single-run plans and notes remain in [`baseline.txt`](./baseline.txt), [`after.txt`](./after.txt), and [`query_analysis.md`](./query_analysis.md).

## Test Setup

- Run date: 2026-12-09
- Database: project MySQL database, with 1,000,326 rows in `Album`
- Timing source: the root operator's elapsed time from MySQL `EXPLAIN ANALYZE`, in milliseconds
- Repetitions: five timed samples for each condition
- Warm-up: each timed sample was preceded by one execution of the same query condition
- Ordering: paired conditions were alternated to reduce ordering bias
- The MySQL container was started for these tests and stopped afterward.

For Q1--Q3, the unindexed access path was simulated using `IGNORE INDEX` hints for the index being evaluated. The indexed condition used the normal optimizer plan. This did not change the schema or drop indexes; it approximates the access path of the original design, but is not identical to running on a separate database that never had those indexes. Q4 was measured using the current indexes. Q5 and Q5.5 are two different query formulations, not equivalent before-and-after index conditions.

## Results

| Query | Test condition | Median root time (range), ms |
| --- | --- | ---: |
| Q1 | `idx_artist_name` ignored | 27.8 (27.5--28.5) |
| Q1 | `idx_artist_name` available | 0.856 (0.821--0.912) |
| Q2 | `idx_album_release_date` and `idx_album_release_title` ignored | 147 (147--149) |
| Q2 | Composite release-date/title index available | 0.0143 (0.0127--0.0174) |
| Q3 | `idx_artist_name` ignored | 31.8 (31.6--32.6) |
| Q3 | `idx_artist_name` available | 5.50 (5.21--5.62) |
| Q4 | Ambient-techno aggregation, current indexes | 0.191 (0.189--0.200) |
| Q5 | Original multi-listen query | 686 (686--688) |
| Q5.5 | Listen-count CTE formulation | 13.3 (12.7--13.5) |

### Individual Timed Samples

The following samples are the five measured root-plan elapsed times for each condition; the warm-up runs are excluded.

| Condition | Samples, ms |
| --- | --- |
| Q1, artist-name index ignored | 28.5, 27.5, 28.0, 27.5, 27.8 |
| Q1, artist-name index available | 0.873, 0.912, 0.856, 0.834, 0.821 |
| Q2, release-order indexes ignored | 147, 149, 147, 147, 148 |
| Q2, composite release-date/title index available | 0.015, 0.0127, 0.0135, 0.0174, 0.0143 |
| Q3, artist-name index ignored | 32.6, 31.8, 31.7, 31.6, 32.4 |
| Q3, artist-name index available | 5.50, 5.55, 5.37, 5.21, 5.62 |
| Q4, current indexes | 0.200, 0.195, 0.189, 0.191, 0.190 |
| Q5, original multi-listen query | 686, 688, 686, 686, 687 |
| Q5.5, listen-count CTE | 13.3, 12.7, 13.4, 13.5, 13.0 |

## SQL Tested

### Q1: Artist Lookup

The baseline condition adds `IGNORE INDEX (idx_artist_name)` after `Artist AS ar`; the indexed condition uses the same query without that hint.

```sql
SELECT al.title, al.release_date
FROM Artist AS ar
JOIN Album_Artist AS aa ON aa.artist_id = ar.id
JOIN Album AS al ON al.id = aa.album_id
WHERE ar.name = 'The Beatles';
```

### Q2: Ten Most Recent Releases

The baseline condition adds `IGNORE INDEX (idx_album_release_date, idx_album_release_title)` after `Album`; the indexed condition uses the same query without the hint.

```sql
SELECT id, title, release_date
FROM Album
ORDER BY release_date DESC, title
LIMIT 10;
```

### Q3: Releases on Elliott Smith's Labels

For the baseline condition, `IGNORE INDEX (idx_artist_name)` was added to both `Artist` references. The indexed condition uses the same query without those hints.

```sql
WITH elliott_smith_labels AS (
    SELECT DISTINCT al.label_id
    FROM Album AS al
    JOIN Album_Artist AS aa ON aa.album_id = al.id
    JOIN Artist AS ar ON ar.id = aa.artist_id
    WHERE ar.name = 'Elliott Smith'
      AND al.label_id IS NOT NULL
)
SELECT al.id AS album_id, ar.name AS artist_name,
       al.title, al.release_date, al.label_id
FROM Album AS al
LEFT JOIN Album_Artist AS aa ON aa.album_id = al.id
LEFT JOIN Artist AS ar ON ar.id = aa.artist_id
WHERE al.label_id IN (SELECT label_id FROM elliott_smith_labels);
```

### Q4: Ambient-Techno Artists

This query was measured with the current index set; no before-and-after index comparison was run.

```sql
WITH ambient_techno_albums AS (
    SELECT DISTINCT al.id AS album_id
    FROM Album AS al
    JOIN Genre_Album AS ga ON ga.album_id = al.id
    JOIN Genre AS g ON g.id = ga.genre_id
    WHERE g.genre_name = 'ambient techno'
)
SELECT ar.name AS artist_name,
       COUNT(DISTINCT ata.album_id) AS ambient_techno_album_count
FROM ambient_techno_albums AS ata
JOIN Album_Artist AS aa ON aa.album_id = ata.album_id
JOIN Artist AS ar ON ar.id = aa.artist_id
GROUP BY ar.name;
```

### Q5: Original Multi-Listen Query

```sql
WITH multi_listen_albums AS (
    SELECT Album.id AS album_id, Album.title, Album.release_date
    FROM Album
    LEFT JOIN Listening_Instance AS li ON li.album_id = Album.id
    GROUP BY Album.id
    HAVING COUNT(li.user_id) > 1
)
SELECT mla.album_id, mla.title, mla.release_date,
       ar.name AS artist_name, AVG(r.score) AS average_rating,
       COUNT(li.user_id) AS listen_count
FROM multi_listen_albums AS mla
LEFT JOIN Album_Artist AS aa ON aa.album_id = mla.album_id
LEFT JOIN Artist AS ar ON ar.id = aa.artist_id
LEFT JOIN Rating AS r ON r.album_id = mla.album_id
LEFT JOIN Listening_Instance AS li ON li.album_id = mla.album_id
GROUP BY mla.album_id, mla.title, mla.release_date, ar.name
ORDER BY AVG(r.score) DESC, COUNT(li.user_id) DESC
LIMIT 5;
```

### Q5.5: Listen-Count CTE Formulation

```sql
WITH listen_counts AS (
    SELECT album_id, COUNT(*) AS listen_count
    FROM Listening_Instance
    GROUP BY album_id
    HAVING COUNT(*) > 1
)
SELECT lc.album_id, lc.listen_count, al.title,
       ar.name AS artist_name, AVG(r.score) AS average_rating
FROM listen_counts AS lc
JOIN Album AS al ON al.id = lc.album_id
JOIN Album_Artist AS aa ON aa.album_id = lc.album_id
JOIN Artist AS ar ON ar.id = aa.artist_id
JOIN Rating AS r ON r.album_id = lc.album_id
GROUP BY lc.album_id, lc.listen_count, al.title, ar.name
LIMIT 5;
```

## Preliminary Runs and Run-Order Effects

Two earlier passes were run before the final procedure above. They are **not** used for the report's timing table, but they show that results depended on what ran immediately beforehand, which is why the final procedure runs a same-condition warm-up before every timed sample.

Preliminary procedure: one warm-up per condition, then seven interleaved samples. For paired conditions (baseline/indexed), the order alternated each iteration, and the Q1, Q2, and Q3 pairs ran back to back within each iteration. Times are root `EXPLAIN ANALYZE` elapsed milliseconds, in run order.

| Condition | Samples, ms | Median |
|---|---|---:|
| Q1, artist-name index ignored | 41.2, 38.6, 33.0, 42.0, 33.3, 42.2, 34.4 | 38.6 |
| Q1, artist-name index available | 0.855, 6.34, 0.831, 6.38, 0.814, 5.99, 0.833 | 0.855 |
| Q2, release-order indexes ignored | 255, 231, 248, 245, 232, 245, 250 | 245 |
| Q2, composite release-date/title index available | 0.239, 0.014, 0.236, 0.0249, 0.217, 0.0144, 0.208 | 0.208 |
| Q3, artist-name index ignored | 76.8, 50.0, 71.0, 46.4, 71.5, 47.6, 70.9 | 70.9 |
| Q3, artist-name index available | 8.59, 43.1, 6.42, 43.7, 6.14, 44.1, 5.95 | 8.59 |
| Q4, current indexes (separate pass) | 0.321, 0.348, 0.324, 0.331, 0.312, 0.278, 0.274 | 0.321 |
| Q5, original multi-listen query (separate pass) | 878, 844, 845, 844, 807, 810, 805 | 844 |
| Q5.5, listen-count CTE (separate pass) | 20.9, 14.1, 19.4, 13.4, 22.0, 12.8, 22.1 | 19.4 |

Observations:

- The indexed Q1 and Q3 conditions alternated between a fast and a slow cluster (Q1: about 0.8 ms vs. about 6 ms; Q3: about 6 ms vs. about 44 ms). The slow samples occurred when the indexed query ran immediately after a different query's pair; the fast samples occurred when it ran right after its own unindexed variant. This pattern is consistent with cache or buffer-pool state, such as pages touched by the preceding query, but the cause was not confirmed.
- The Q2 indexed condition varied about 17-fold (0.014--0.239 ms), also alternating by position in the run.
- Absolute times also differed between passes (for example, Q2 unindexed: median 245 ms in the preliminary pass vs. 147 ms in the final one; Q5: 844 ms vs. 686 ms), so only comparisons made under the same procedure are meaningful.
- These effects likely explain why the earlier single-run plans in [`after.txt`](./after.txt) (for example, Q1 at 7.48 ms) and the notes in [`query_analysis.md`](./query_analysis.md) (Q1 at 2.3 ms) differ from the warm medians above.
- Sub-millisecond queries such as Q4 (0.758 ms and 0.451 ms in the single-run plans, 0.191--0.321 ms in repeated passes) vary by more than any plausible index effect, so differences between single runs should not be attributed to indexing.

## Interpretation and Limitations

- The artist-name index reduced Q1's median from 27.8 ms to 0.856 ms; the composite release-date/title index reduced Q2's median from 147 ms to 0.0143 ms by supporting ordered, covering access to the first 10 rows.
- The artist-name index reduced Q3's median from 31.8 ms to 5.50 ms. The CTE and subsequent joins remain in the plan.
- Q4 is already very fast on this dataset (0.191 ms median); these runs do not establish an index-related speedup.
- Q5.5's median is much lower than Q5's, but it does not return the same result set: it requires a rating, has no `ORDER BY`, and may return an arbitrary five rows. Do not treat this as a like-for-like benchmark until the rewritten query is made semantically equivalent and validated.
- These are warm-cache MySQL plan timings on one local dataset. The `IGNORE INDEX` baseline simulates access paths without mutating the database; it does not reproduce every optimizer decision or storage condition of a physically index-free schema. The results should not be generalized to other data sizes or workloads.
