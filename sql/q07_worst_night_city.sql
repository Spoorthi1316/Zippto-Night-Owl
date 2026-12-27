-- Q7: Which city has the most negative contribution margin per night order?
-- Same build-up as Q6, computed per city for night orders since launch.
-- Each city's night store cost pool = 4 night-enabled stores x 56 nights x Rs 2,300 = Rs 515,200.
WITH night AS (
    SELECT city,
           COUNT(*)                                          AS night_orders,
           SUM(net_revenue - rider_cost - packaging_cost)    AS variable_margin
    FROM delivered_clean
    WHERE hour_ist < 4
      AND CAST(ts_ist AS TIMESTAMPTZ) >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
    GROUP BY city
)
SELECT n.city,
       n.night_orders,
       ROUND(s.night_store_cost, 0)                              AS night_store_cost_pool,
       ROUND(n.variable_margin / n.night_orders, 2)              AS margin_before_store_cost,
       ROUND((n.variable_margin - s.night_store_cost) / n.night_orders, 2)
           AS contribution_margin_per_night_order,
       RANK() OVER (ORDER BY (n.variable_margin - s.night_store_cost) / n.night_orders ASC) AS worst_rank
FROM night n
JOIN night_store_nights s USING (city)
ORDER BY contribution_margin_per_night_order ASC;
