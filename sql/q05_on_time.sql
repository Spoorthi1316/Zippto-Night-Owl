-- Q5: On-time % (delivered within promised minutes) for night and day orders since launch.
-- On-time = delivered_minutes <= promised_minutes (both present on every delivered row).
SELECT CASE WHEN hour_ist < 4 THEN 'night' ELSE 'day' END AS band,
       COUNT(*) AS orders,
       ROUND(100.0 * SUM(CASE WHEN delivered_n <= promised_n THEN 1 ELSE 0 END) / COUNT(*), 2) AS on_time_pct,
       ROUND(AVG(delivered_n - promised_n), 2) AS avg_delay_minutes
FROM delivered_clean
WHERE CAST(ts_ist AS TIMESTAMPTZ) >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
GROUP BY 1
ORDER BY band;
