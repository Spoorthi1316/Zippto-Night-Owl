-- Q3: Share of orders since launch that are night orders (%).
-- Night = order created 00:00-04:00 IST (hour_ist < 4).
-- Since launch = created_at >= 2026-09-28 00:00 IST.
SELECT ROUND(100.0 * SUM(CASE WHEN hour_ist < 4 THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_share_pct,
       SUM(CASE WHEN hour_ist < 4 THEN 1 ELSE 0 END)  AS night_orders,
       SUM(CASE WHEN hour_ist < 4 THEN 0 ELSE 1 END)  AS day_orders,
       COUNT(*)                                       AS total_orders
FROM delivered_clean
WHERE CAST(ts_ist AS TIMESTAMPTZ) >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30';
