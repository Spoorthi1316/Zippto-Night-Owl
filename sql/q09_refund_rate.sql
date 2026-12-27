-- Q9: Refund rate (refunded GMV as % of GMV) for night and for day orders since launch.
-- Refunds are linked back to the original delivered order; the night/day band of the
-- ORIGINAL order decides which bucket the refund belongs to.
WITH g AS (
    SELECT CASE WHEN hour_ist < 4 THEN 'night' ELSE 'day' END AS band,
           SUM(gmv_n) AS gmv
    FROM delivered_clean
    WHERE CAST(ts_ist AS TIMESTAMPTZ) >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
    GROUP BY 1
),
r AS (
    SELECT CASE WHEN d.hour_ist < 4 THEN 'night' ELSE 'day' END AS band,
           SUM(f.refund_amount) AS refunded_gmv
    FROM refunds_clean f
    JOIN delivered_clean d ON d.order_id = f.orig_order_id
    WHERE CAST(d.ts_ist AS TIMESTAMPTZ) >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
    GROUP BY 1
)
SELECT g.band,
       ROUND(g.gmv, 2)                          AS gmv,
       ROUND(COALESCE(r.refunded_gmv, 0), 2)    AS refunded_gmv,
       ROUND(100.0 * COALESCE(r.refunded_gmv, 0) / g.gmv, 2) AS refund_rate_pct
FROM g
LEFT JOIN r USING (band)
ORDER BY band;
