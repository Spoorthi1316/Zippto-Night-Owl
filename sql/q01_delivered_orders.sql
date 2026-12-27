-- Q1: How many delivered orders are there after cleaning (all 16 weeks)?
-- Cleaning applied: duplicate rows removed, duplicate order_id re-ingestions collapsed,
-- test orders dropped, city spellings normalised, timestamps normalised to IST.
-- Refund rows (status REFUNDED) and cancellations are not delivered orders.
SELECT COUNT(*) AS delivered_orders_after_cleaning
FROM delivered_clean;
