-- Q10: How many duplicate order rows did you remove?
-- Two kinds of duplicates existed in orders.csv:
--   (a) byte-identical duplicate rows;
--   (b) the same order_id ingested twice via different source systems
--       (city spelling and/or timestamp format differ, but after timezone
--       normalisation it is the same instant and all business fields match).
-- Total removed = (rows - distinct order_id). The query also splits the two kinds.
WITH distinct_rows AS (
    SELECT DISTINCT * FROM orders_raw
),
per_id AS (
    SELECT COUNT(*) AS distinct_rows_cnt, COUNT(DISTINCT order_id) AS distinct_ids
    FROM distinct_rows
),
raw AS (
    SELECT COUNT(*) AS raw_cnt, COUNT(DISTINCT order_id) AS raw_ids FROM orders_raw
)
-- duplicate_rows_removed = raw rows - distinct order_ids (rows dropped to reach one row per order)
-- exact_duplicate_rows   = byte-identical copies = total removed - rows that differ from their twin
-- reingested_extra_rows  = rows of the same order whose city spelling / timestamp format differ
SELECT raw.raw_cnt - raw.raw_ids                                        AS duplicate_rows_removed,
       (raw.raw_cnt - raw.raw_ids) - (per.distinct_rows_cnt - per.distinct_ids)
                                                                        AS exact_duplicate_rows,
       (per.distinct_rows_cnt - per.distinct_ids)                       AS reingested_extra_rows
FROM raw, per_id per;
