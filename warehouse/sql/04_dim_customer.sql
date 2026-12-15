-- 400,000 loyalty-program customers.
CREATE OR REPLACE TABLE `${dataset}.dim_customer`
CLUSTER BY region AS
WITH geo AS (
  SELECT state, region, city, ROW_NUMBER() OVER (ORDER BY store_id) - 1 AS gi
  FROM `${dataset}.dim_store` WHERE channel = 'Store' AND store_format = 'Street'
),
base AS (
  SELECT id AS customer_id, CAST(id AS STRING) AS k FROM UNNEST(GENERATE_ARRAY(1, 400000)) AS id
)
SELECT
  customer_id,
  g.city, g.state, g.region,
  age_band(customer_id) AS age_band,
  loyalty_tier(customer_id) AS loyalty_tier,
  -- members joined before the data starts, so no purchase comes before its signup
  DATE_SUB(DATE '${start}', INTERVAL 1 + CAST(u(k || 's') * 1460 AS INT64) DAY) AS signup_date,
  CASE WHEN u(k || 'a') < 0.40 THEN 'In store' WHEN u(k || 'a') < 0.65 THEN 'Search' WHEN u(k || 'a') < 0.80 THEN 'Social'
       WHEN u(k || 'a') < 0.92 THEN 'Referral' ELSE 'Marketplace' END AS acquisition_channel
FROM base
JOIN geo g ON g.gi = skewed(k || 'g', 24, 1.6);
