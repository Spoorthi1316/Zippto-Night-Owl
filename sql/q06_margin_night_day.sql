-- Q6: Contribution margin per order for night and for day orders since launch.
--
-- Build-up (all per cost_sheet.json / cost_rider_by_hour.csv):
--   net revenue      = 0.22 * (gmv - discount - refunds) + delivery_fee
--                      (refund reversal: the 22% goods margin is earned on
--                       net-of-refund merchandise, consistent with Q2's net GMV;
--                       the no-reversal sensitivity is disclosed in the report)
--   rider cost       = rider_cost_per_order for the IST hour of the order
--                      (Rs 58 for hours 00-03, Rs 34-42 otherwise)
--   packaging        = Rs 7.00 per order
--   night store cost = Rs 2,300 per night-enabled store per night (00:00-04:00 IST)
--                      since launch. 16 night-enabled stores x 56 nights = Rs 2,060,800,
--                      allocated over night orders. Store-nights with zero orders are
--                      included in the cost pool (this dataset happens to have none,
--                      every store-night got at least one order - the pool formula is
--                      written so that zero-order store-nights would still be included).
--   day orders carry no night store cost (the cost sheet defines no day store cost).
WITH base AS (
    SELECT CASE WHEN hour_ist < 4 THEN 'night' ELSE 'day' END AS band,
           net_revenue, rider_cost, packaging_cost
    FROM delivered_clean
    WHERE CAST(ts_ist AS TIMESTAMPTZ) >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
),
per_band AS (
    SELECT band,
           COUNT(*)                AS orders,
           SUM(net_revenue)        AS net_revenue,
           SUM(rider_cost)         AS rider_cost,
           SUM(packaging_cost)     AS packaging_cost
    FROM base
    GROUP BY band
),
store_pool AS (
    SELECT SUM(night_store_cost) AS total_night_store_cost FROM night_store_nights
)
SELECT p.band,
       p.orders,
       ROUND(p.net_revenue / p.orders, 2) AS net_revenue_per_order,
       ROUND(p.rider_cost / p.orders, 2)  AS rider_cost_per_order,
       ROUND(p.packaging_cost / p.orders, 2) AS packaging_cost_per_order,
       ROUND(CASE WHEN p.band = 'night' THEN sc.total_night_store_cost ELSE 0 END / p.orders, 2)
           AS night_store_cost_per_order,
       ROUND((p.net_revenue - p.rider_cost - p.packaging_cost
              - CASE WHEN p.band = 'night' THEN sc.total_night_store_cost ELSE 0 END)
              / p.orders, 2) AS contribution_margin_per_order
FROM per_band p
CROSS JOIN store_pool sc
ORDER BY p.band;
