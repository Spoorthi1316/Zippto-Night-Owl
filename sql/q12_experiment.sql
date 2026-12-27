-- Q12: Experiment - night orders per assigned user since launch, free-delivery vs control,
-- and the % lift. Every customer in customers.csv is assigned exactly once (2026-09-28).
-- A left join keeps assigned users with zero night orders in the denominator.
WITH per_user AS (
    SELECT e.customer_id,
           e.experiment_group,
           COUNT(d.order_id) AS night_orders
    FROM experiment_assignment e
    LEFT JOIN delivered_clean d
           ON d.customer_id = e.customer_id
          AND d.hour_ist < 4
          AND CAST(d.ts_ist AS TIMESTAMPTZ) >= TIMESTAMPTZ '2026-09-28 00:00:00+05:30'
    GROUP BY e.customer_id, e.experiment_group
)
SELECT experiment_group,
       COUNT(*)                                            AS assigned_users,
       SUM(night_orders)                                   AS night_orders,
       ROUND(1.0 * SUM(night_orders) / COUNT(*), 4)        AS night_orders_per_user
FROM per_user
GROUP BY experiment_group;
-- % lift = (free_delivery_rate - control_rate) / control_rate * 100, computed on the two rates above.
