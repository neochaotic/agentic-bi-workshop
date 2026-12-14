-- Promotions. One of them (Home Mega Sale, August 2026) sells a lot but at a loss.
CREATE OR REPLACE TABLE `${dataset}.dim_promotion` AS
WITH yearly AS (
  SELECT y FROM UNNEST(GENERATE_ARRAY(EXTRACT(YEAR FROM DATE '${start}'), EXTRACT(YEAR FROM DATE '${end}'))) AS y
),
events AS (
  SELECT
    FORMAT('Black Friday %d', y) AS promotion_name, 'Percent off' AS promotion_type, CAST(NULL AS STRING) AS category, 0.25 AS discount_pct,
    MIN(date_key) AS start_date, MAX(date_key) AS end_date
  FROM yearly JOIN `${dataset}.dim_date` ON year = y AND season_event = 'Black Friday' GROUP BY y
  UNION ALL
  SELECT FORMAT('Christmas Toys %d', y), 'Percent off', 'Toys', 0.15, DATE(y, 12, 10), DATE(y, 12, 24) FROM yearly
  UNION ALL
  SELECT FORMAT('Mother''s Day Beauty %d', y), 'Percent off', 'Beauty', 0.20, MIN(date_key), MAX(date_key)
  FROM yearly JOIN `${dataset}.dim_date` ON year = y AND season_event = 'Mother''s Day' GROUP BY y
  UNION ALL
  SELECT FORMAT('Back to School %d', y), 'Bundle', 'Sports', 0.10, DATE(y, 1, 20), DATE(y, 2, 10) FROM yearly
  UNION ALL
  SELECT FORMAT('Fashion Season Sale %d', y), 'Percent off', 'Fashion', 0.30, DATE(y, 7, 1), DATE(y, 7, 21) FROM yearly
  UNION ALL
  SELECT FORMAT('Tech Week %d', y), 'Coupon', 'Electronics', 0.12, DATE(y, 9, 10), DATE(y, 9, 16) FROM yearly
  UNION ALL
  SELECT 'Home Mega Sale 2026', 'Percent off', 'Home', 0.45, DATE '2026-08-01', DATE '2026-08-31'
)
SELECT
  ROW_NUMBER() OVER (ORDER BY start_date, promotion_name) AS promotion_id,
  promotion_name, promotion_type, category, discount_pct, start_date, end_date
FROM events
WHERE start_date <= DATE '${end}' AND end_date >= DATE '${start}';
