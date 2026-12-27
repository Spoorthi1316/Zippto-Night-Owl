-- M2 support query: contribution margin per order by hour band (every IST hour)
-- and by city x band, since launch. Used for the unit-economics deep-dive.
-- Day hours carry no night store cost; the full night store pool
-- (Rs 2,060,800) is allocated to night orders city-by-city.
WITH base AS (
    SELECT city, hour_ist,
           net_revenue, rider_cost, packaging_cost
    FROM delivered_clean
    WHERE CAST(ts_ist AS TIMESTAMPTZ) >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
),
hourly AS (
    SELECT hour_ist,
           CASE WHEN hour_ist < 4 THEN 'night' ELSE 'day' END AS band,
           COUNT(*) AS orders,
           ROUND(SUM(net_revenue - rider_cost - packaging_cost) / COUNT(*), 4) AS margin_before_store_cost_per_order
    FROM base
    GROUP BY hour_ist, 2
)
SELECT * FROM hourly ORDER BY hour_ist;

-- city x band version:
WITH base AS (
    SELECT city,
           CASE WHEN hour_ist < 4 THEN 'night' ELSE 'day' END AS band,
           net_revenue, rider_cost, packaging_cost
    FROM delivered_clean
    WHERE CAST(ts_ist AS TIMESTAMPTZ) >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
),
agg AS (
    SELECT city, band, COUNT(*) AS orders,
           SUM(net_revenue - rider_cost - packaging_cost) AS variable_margin
    FROM base GROUP BY city, band
),
pool AS (SELECT city, night_store_cost FROM night_store_nights)
SELECT a.city, a.band, a.orders,
       ROUND(a.variable_margin / a.orders, 4) AS margin_before_store_cost_per_order,
       ROUND(COALESCE(p.night_store_cost, 0) / a.orders, 4) AS store_cost_per_order,
       ROUND((a.variable_margin - COALESCE(p.night_store_cost, 0)) / a.orders, 4) AS contribution_margin_per_order
FROM agg a
LEFT JOIN pool p ON p.city = a.city AND a.band = 'night'
ORDER BY a.city, a.band;
