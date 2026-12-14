-- Net Promoter Score surveys answered after about 3% of orders with a customer.
-- Scores drop after a return, in the Recife stores during the stockout, and for
-- online orders delivered to the South in Q3 2026 (a carrier problem).
CREATE OR REPLACE TABLE `${dataset}.fct_nps`
PARTITION BY date_key
CLUSTER BY store_id AS
WITH orders AS (
  SELECT
    order_id, ANY_VALUE(date_key) AS date_key, ANY_VALUE(store_id) AS store_id, ANY_VALUE(customer_id) AS customer_id,
    LOGICAL_OR(returned_quantity > 0) AS had_return
  FROM `${dataset}.fct_sales`
  WHERE customer_id IS NOT NULL AND u(CAST(order_id AS STRING) || 'nps') < 0.03
  GROUP BY order_id
),
scored AS (
  SELECT
    o.*, c.region AS customer_region, CAST(o.order_id AS STRING) AS k,
    8.6 + 3.2 * (bell(CAST(o.order_id AS STRING) || 'score') - 0.5)
      - IF(had_return, 2.5, 0)
      - IF(o.store_id IN (132, 133) AND o.date_key >= DATE '2026-06-01', 2.2, 0)
      - IF(o.store_id < 100 AND c.region = 'South' AND o.date_key BETWEEN DATE '2026-07-01' AND DATE '2026-09-30', 3.0, 0) AS raw_score
  FROM orders o
  JOIN `${dataset}.dim_customer` c USING (customer_id)
)
SELECT
  ABS(FARM_FINGERPRINT(k || 'survey')) AS survey_id,
  order_id,
  DATE_ADD(date_key, INTERVAL CAST(1 + u(k || 'lag') * 6 AS INT64) DAY) AS date_key,
  store_id,
  customer_id,
  CAST(GREATEST(0, LEAST(10, ROUND(raw_score))) AS INT64) AS score,
  CASE
    WHEN had_return THEN 'Returns'
    WHEN store_id < 100 AND u(k || 't') < 0.45 THEN 'Delivery'
    WHEN store_id IN (132, 133) AND date_key >= DATE '2026-06-01' AND u(k || 't') < 0.6 THEN 'Product availability'
    WHEN u(k || 't') < 0.35 THEN 'Price'
    WHEN u(k || 't') < 0.7 THEN IF(store_id < 100, 'Website and app', 'Store service')
    ELSE 'Product quality'
  END AS main_topic
FROM scored;
