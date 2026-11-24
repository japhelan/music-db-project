
# Query Analysis

## Q1: albums by The Beatles

**Execution**:

-> Nested loop inner join  (cost=105004 rows=135589) (actual time=0.107..39.9 rows=754 loops=1)
    -> Nested loop inner join  (cost=57548 rows=135589) (actual time=0.0885..38.2 rows=754 loops=1)
        -> Filter: (ar.`name` = 'The Beatles')  (cost=24439 rows=24143) (actual time=0.0761..38 rows=1 loops=1)
            -> Table scan on ar  (cost=24439 rows=241425) (actual time=0.0378..27.9 rows=242167 loops=1)
        -> Covering index lookup on aa using PRIMARY (artist_id=ar.id)  (cost=0.81 rows=5.62) (actual time=0.0113..0.157 rows=754 loops=1)
    -> Single-row index lookup on al using PRIMARY (id=aa.album_id)  (cost=0.25 rows=1) (actual time=0.00198..0.002 rows=1 loops=754)

**Interpretation**:

- runs 2 nested loop inner joins for album_artist and artist
- filters on name then table scan
- uses primary key index for album artist and then album.

**Change**:

- Create view(s) that pre-join bridge tables to save time. Will be useful for all queries involving direct searching for albums/artists/genres/etc.

# Q3: albums on same label as elliot smith

**Execution**:

-> Left hash join (ar.id = aa.artist_id)  (cost=40.5e+9 rows=405e+9) (actual time=57.8..135 rows=1991 loops=1)
    -> Nested loop left join  (cost=727842 rows=1.68e+6) (actual time=26..88.6 rows=1991 loops=1)
        -> Nested loop inner join  (cost=560030 rows=1.6e+6) (actual time=25.5..28.5 rows=1928 loops=1)
            -> Filter: (`<subquery2>`.label_id is not null)  (cost=123357..0.00908 rows=135588) (actual time=25.2..25.2 rows=9 loops=1)
                -> Table scan on <subquery2></subquery2>  (cost=123358..125055 rows=135589) (actual time=25.2..25.2 rows=9 loops=1)
                    -> Materialize with deduplication  (cost=123358..123358 rows=135589) (actual time=25.2..25.2 rows=9 loops=1)
                        -> Filter: (al.label_id is not null)  (cost=109799 rows=135589) (actual time=0.139..25.2 rows=53 loops=1)
                            -> Nested loop inner join  (cost=109799 rows=135589) (actual time=0.138..25.1 rows=130 loops=1)
                                -> Nested loop inner join  (cost=62343 rows=135589) (actual time=0.133..25 rows=130 loops=1)
                                    -> Filter: (ar.`name` = 'Elliott Smith')  (cost=24439 rows=24143) (actual time=0.0475..24.9 rows=1 loops=1)
                                        -> Table scan on ar  (cost=24439 rows=241425) (actual time=0.0457..18.1 rows=242167 loops=1)
                                    -> Filter: (aa.album_id is not null)  (cost=1.01 rows=5.62) (actual time=0.0852..0.108 rows=130 loops=1)
                                        -> Covering index lookup on aa using PRIMARY (artist_id=ar.id)  (cost=1.01 rows=5.62) (actual time=0.0849..0.103 rows=130 loops=1)
                                -> Single-row index lookup on al using PRIMARY (id=aa.album_id)  (cost=0.25 rows=1) (actual time=0.00119..0.0012 rows=1 loops=130)
            -> Index lookup on Album using label_id (label_id=`<subquery2>`.label_id)  (cost=400023 rows=11.8) (actual time=0.0727..0.365 rows=214 loops=9)
        -> Covering index lookup on aa using album_id (album_id=Album.id)  (cost=1.01 rows=1.05) (actual time=0.0309..0.031 rows=1.03 loops=1928)
    -> Hash
        -> Table scan on ar  (cost=1976 rows=241425) (actual time=0.0361..18.7 rows=242167 loops=1)

**Interpretation**

- uses hash join for artist and album artist

Fields to consider making indexes on

- Release Date?
- Artist Name
- composite indexes involving user_id
  - date_added for recent things,
