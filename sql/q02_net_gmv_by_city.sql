-- Q2: Net GMV (GMV minus refunds) by city since launch (>= 28 Sep 2026 00:00 IST), ranked.
-- GMV = sum of gmv over cleaned delivered orders.
-- Refunds = sum of refund amounts from the refund ledger, linked to the original
-- delivered order by order_id (refund rows carry order_id '<orig>-R').
WITH g AS (
    SELECT city, SUM(gmv_n) AS gmv
    FROM delivered_clean
    WHERE CAST(ts_ist AS TIMESTAMPTZ) >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
    GROUP BY city
),
r AS (
    SELECT d.city, SUM(f.refund_amount) AS refunded_gmv
    FROM refunds_clean f
    JOIN delivered_clean d ON d.order_id = f.orig_order_id
    WHERE CAST(d.ts_ist AS TIMESTAMPTZ) >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
    GROUP BY d.city
)
SELECT g.city,
       ROUND(g.gmv, 2)                             AS gmv,
       ROUND(COALESCE(r.refunded_gmv, 0), 2)       AS refunds,
       ROUND(g.gmv - COALESCE(r.refunded_gmv, 0), 2) AS net_gmv,
       RANK() OVER (ORDER BY g.gmv - COALESCE(r.refunded_gmv, 0) DESC) AS rank
FROM g
LEFT JOIN r ON r.city = g.city
ORDER BY net_gmv DESC;
