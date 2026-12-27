-- Q11: How many raw rows have timestamps stamped in UTC?
-- UTC rows carry a 'Z' suffix on created_at; every one of them comes from
-- source_system = 'legacy_pos'. Naive timestamps (source_system = 'app') are IST.
SELECT COUNT(*) AS utc_stamped_rows,
       SUM(CASE WHEN source_system = 'legacy_pos' THEN 1 ELSE 0 END) AS from_legacy_pos,
       SUM(CASE WHEN source_system <> 'legacy_pos' THEN 1 ELSE 0 END) AS utc_from_other_sources
FROM orders_raw
WHERE created_at LIKE '%Z';
