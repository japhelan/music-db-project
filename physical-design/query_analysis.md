# Query Analysis

**NOTE: Q1 - Q5.5 were completed on a database of ~1,000,000 albums.**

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

- create index on artist name

**New Plan**:

- uses artist name index instead of table scan, going from 39.9ms to 2.3ms

## Q2: 10 most recent releases

**Execution**:

-> Limit: 10 row(s)  (cost=95310 rows=10) (actual time=199..199 rows=10 loops=1)
    -> Sort: Album.release_date DESC, Album.title, limit input to 10 row(s) per chunk  (cost=95310 rows=939398) (actual time=199..199 rows=10 loops=1)
        -> Table scan on Album  (cost=95310 rows=939398) (actual time=0.0215..138 rows=1e+6 loops=1)

**Interpretation**:

- just a table scan with limit, no index, 199ms

**Change:**

- composite index of release date and title? is this worth it overall I am not sure

**New Plan**:

- uses the composite index, 0.0175ms completion time

## Q3: albums on same label as elliot smith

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

**Interpretation:**

- Tons of joins and multiple table scans. 135ms to complete

**Change**:

- can also use artist_name index to prevent another table scan

**New** **Plan**:

- only table scans once (compared to three initially), 23.3ms

## Q4: ambient techno albums by artist

**Execution**:

Table scan on <temporary></temporary>  (actual time=0.757..0.758 rows=22 loops=1)
    -> Aggregate using temporary table  (actual time=0.756..0.756 rows=22 loops=1)
        -> Nested loop left join  (cost=111 rows=35.2) (actual time=0.0243..0.727 rows=43 loops=1)
            -> Nested loop left join  (cost=99.1 rows=35.2) (actual time=0.0227..0.651 rows=43 loops=1)
                -> Nested loop inner join  (cost=62 rows=33.6) (actual time=0.0209..0.623 rows=35 loops=1)
                    -> Nested loop inner join  (cost=50.3 rows=33.6) (actual time=0.0132..0.573 rows=35 loops=1)
                        -> Nested loop inner join  (cost=14.9 rows=32) (actual time=0.00933..0.0747 rows=32 loops=1)
                            -> Filter: (ag.album_id is not null)  (cost=3.74 rows=32) (actual time=0.00513..0.00879 rows=32 loops=1)
                                -> Covering index lookup on ag using PRIMARY (genre_id='4990')  (cost=3.74 rows=32) (actual time=0.00475..0.00675 rows=32 loops=1)
                            -> Single-row covering index lookup on al using PRIMARY (id=ag.album_id)  (cost=0.253 rows=1) (actual time=0.00195..0.00196 rows=1 loops=32)
                        -> Covering index lookup on aa using album_id (album_id=ag.album_id)  (cost=1 rows=1.05) (actual time=0.0153..0.0155 rows=1.09 loops=32)
                    -> Single-row index lookup on ar using PRIMARY (id=aa.artist_id)  (cost=0.253 rows=1) (actual time=0.00131..0.00132 rows=1 loops=35)
                -> Covering index lookup on aa using album_id (album_id=ag.album_id)  (cost=1 rows=1.05) (actual time=530e-6..686e-6 rows=1.23 loops=35)
            -> Single-row covering index lookup on ar using PRIMARY (id=aa.artist_id)  (cost=0.241 rows=1) (actual time=0.00167..0.00169 rows=1 loops=43)

**Interpretation**:

- only uses 1 table scan, joins everything and then uses most primary indexes (0.758ms)

**Change**:

- already pretty good and utilizes the auto created indexes. No direct change needed imo

## Q5: multi-listen albums

**Execution**:

-> Limit: 5 row(s)  (actual time=659..659 rows=5 loops=1)
    -> Sort: average_rating DESC, listen_count DESC, limit input to 5 row(s) per chunk  (actual time=659..659 rows=5 loops=1)
        -> Table scan on <temporary></temporary>  (actual time=659..659 rows=1651 loops=1)
            -> Aggregate using temporary table  (actual time=658..658 rows=1651 loops=1)
                -> Nested loop left join  (cost=22.1e+6 rows=7.15e+6) (actual time=531..609 rows=146242 loops=1)
                    -> Nested loop left join  (cost=11.8e+6 rows=1.33e+6) (actual time=531..553 rows=2387 loops=1)
                        -> Nested loop left join  (cost=9.06e+6 rows=984969) (actual time=531..550 rows=1651 loops=1)
                            -> Nested loop left join  (cost=7.64e+6 rows=984969) (actual time=531..547 rows=1651 loops=1)
                                -> Table scan on mla  (cost=2.47e+6..2.48e+6 rows=939231) (actual time=531..531 rows=1479 loops=1)
                                    -> Materialize CTE multi_listen_albums  (cost=2.47e+6..2.47e+6 rows=939231) (actual time=531..531 rows=1479 loops=1)
                                        -> Filter: (count(li.user_id) > 1)  (cost=2.37e+6 rows=939231) (actual time=0.0721..531 rows=1479 loops=1)
                                            -> Group aggregate: count(li.user_id)  (cost=2.37e+6 rows=939231) (actual time=0.0285..508 rows=1e+6 loops=1)
                                                -> Nested loop left join  (cost=1.87e+6 rows=5.06e+6) (actual time=0.0261..423 rows=1.02e+6 loops=1)
                                                    -> Index scan on Album using PRIMARY  (cost=95310 rows=939398) (actual time=0.0211..85.8 rows=1e+6 loops=1)
                                                    -> Index lookup on li using album_id (album_id=Album.id)  (cost=1.35 rows=5.39) (actual time=263e-6..269e-6 rows=0.0221 loops=1e+6)
                                -> Covering index lookup on aa using album_id (album_id=mla.album_id)  (cost=1 rows=1.05) (actual time=0.0108..0.0109 rows=1.11 loops=1479)
                            -> Single-row index lookup on ar using PRIMARY (id=aa.artist_id)  (cost=0.25 rows=1) (actual time=0.00134..0.00135 rows=0.995 loops=1651)
                        -> Index lookup on r using album_id (album_id=mla.album_id)  (cost=0.481 rows=1.35) (actual time=0.00127..0.00152 rows=0.962 loops=1651)
                    -> Index lookup on li using album_id (album_id=mla.album_id)  (cost=1.35 rows=5.39) (actual time=0.0024..0.0217 rows=61.3 loops=2387)

**Interpretation**:

Once it gets to the album table lots of indexes are used, however initial aggregation and joining uses multiple table scans

**Change**:

- maybe just write the query better

**New** **Plan**:

- cte has 4096 rows instead of roughly one million. now finishes in 11.4ms
