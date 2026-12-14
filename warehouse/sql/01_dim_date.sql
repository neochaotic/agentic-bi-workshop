CREATE OR REPLACE TABLE `${dataset}.dim_date`
CLUSTER BY year AS
WITH days AS (
  SELECT d FROM UNNEST(GENERATE_DATE_ARRAY(DATE '${start}', DATE '${end}')) AS d
),
-- Black Friday is the fourth Friday of November.
bf AS (
  SELECT y, DATE_ADD(DATE_TRUNC(DATE(y, 11, 1), WEEK(FRIDAY)), INTERVAL IF(EXTRACT(DAYOFWEEK FROM DATE(y, 11, 1)) = 6, 21, 28) DAY) AS black_friday
  FROM UNNEST(GENERATE_ARRAY(EXTRACT(YEAR FROM DATE '${start}'), EXTRACT(YEAR FROM DATE '${end}'))) AS y
),
-- Mother's Day in Brazil is the second Sunday of May.
md AS (
  SELECT y, DATE_ADD(DATE_TRUNC(DATE(y, 5, 1), WEEK(SUNDAY)), INTERVAL IF(EXTRACT(DAYOFWEEK FROM DATE(y, 5, 1)) = 1, 7, 14) DAY) AS mothers_day
  FROM UNNEST(GENERATE_ARRAY(EXTRACT(YEAR FROM DATE '${start}'), EXTRACT(YEAR FROM DATE '${end}'))) AS y
)
SELECT
  d AS date_key,
  EXTRACT(YEAR FROM d) AS year,
  EXTRACT(QUARTER FROM d) AS quarter,
  EXTRACT(MONTH FROM d) AS month,
  FORMAT_DATE('%Y-%m', d) AS year_month,
  FORMAT_DATE('%B', d) AS month_name,
  DATE_TRUNC(d, WEEK(MONDAY)) AS week_start,
  FORMAT_DATE('%A', d) AS day_name,
  EXTRACT(DAYOFWEEK FROM d) IN (1, 7) AS is_weekend,
  CASE
    WHEN d BETWEEN bf.black_friday AND DATE_ADD(bf.black_friday, INTERVAL 3 DAY) THEN 'Black Friday'
    WHEN EXTRACT(MONTH FROM d) = 12 AND EXTRACT(DAY FROM d) BETWEEN 10 AND 24 THEN 'Christmas'
    WHEN d BETWEEN DATE_SUB(md.mothers_day, INTERVAL 7 DAY) AND md.mothers_day THEN 'Mother''s Day'
    WHEN (EXTRACT(MONTH FROM d) = 1 AND EXTRACT(DAY FROM d) >= 20) OR (EXTRACT(MONTH FROM d) = 2 AND EXTRACT(DAY FROM d) <= 10) THEN 'Back to School'
    ELSE NULL
  END AS season_event
FROM days
JOIN bf ON bf.y = EXTRACT(YEAR FROM d)
JOIN md ON md.y = EXTRACT(YEAR FROM d);
