-- Q8: Night repeat rate - of customers with at least one night order since launch,
-- what % placed 2 or more night orders since launch?
WITH night_cust AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM delivered_clean
    WHERE hour_ist < 4
      AND CAST(ts_ist AS TIMESTAMPTZ) >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
    GROUP BY customer_id
)
SELECT COUNT(*)                                                AS customers_with_night_order,
       SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END)      AS repeat_customers,
       ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2)
           AS night_repeat_rate_pct
FROM night_cust;
