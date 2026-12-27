-- Q4: Average order value (GMV) of night orders and of day orders since launch.
SELECT CASE WHEN hour_ist < 4 THEN 'night' ELSE 'day' END AS band,
       COUNT(*)                     AS orders,
       ROUND(AVG(gmv_n), 2)         AS aov_gmv,
       ROUND(AVG(gmv_n - discount_n), 2) AS avg_net_basket
FROM delivered_clean
WHERE CAST(ts_ist AS TIMESTAMPTZ) >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
GROUP BY 1
ORDER BY band;
