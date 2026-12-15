-- Net Promoter Score surveys answered after about 3% of orders with a customer.
-- A few customers in every channel have a bad experience with the topic they
-- write about. Scores also drop after a return, in the Recife stores during the
-- stockout, and for online orders delivered to the South in Q3 2026 (a carrier
-- problem, written up as Delivery).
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
flags AS (
  SELECT
    o.*, c.region AS customer_region, CAST(o.order_id AS STRING) AS k,
    o.store_id < 100 AS online,
    o.store_id IN (132, 133) AND o.date_key >= DATE '2026-06-01' AS stockout,
    -- the carrier problem: most online orders delivered to the South in Q3 2026 arrive late
    o.store_id < 100 AND c.region = 'South' AND o.date_key BETWEEN DATE '2026-07-01' AND DATE '2026-09-30'
      AND u(CAST(o.order_id AS STRING) || 'carrier') < 0.75 AS late_south
  FROM orders o
  JOIN `${dataset}.dim_customer` c USING (customer_id)
),
scored AS (
  SELECT *,
    -- the topic the customer writes about; a bad experience on it lowers the score
    CASE
      WHEN late_south THEN 'Delivery'
      WHEN had_return THEN 'Returns'
      WHEN stockout AND u(k || 't') < 0.6 THEN 'Product availability'
      WHEN online THEN CASE WHEN u(k || 't') < 0.30 THEN 'Delivery' WHEN u(k || 't') < 0.55 THEN 'Website and app'
                            WHEN u(k || 't') < 0.75 THEN 'Price' ELSE 'Product quality' END
      ELSE CASE WHEN u(k || 't') < 0.40 THEN 'Store service' WHEN u(k || 't') < 0.70 THEN 'Price'
                ELSE 'Product quality' END
    END AS main_topic,
    u(k || 'bad') < 0.09 AS bad_experience
  FROM flags
),
rated AS (
  SELECT *,
    8.7 + 3.6 * (bell(k || 'score') - 0.5)
      - IF(had_return, 2.5, 0)
      - IF(stockout, 2.2, 0)
      - IF(late_south, 3.0, 0)
      - IF(bad_experience, 3.0, 0)
      -- the best loyalty tiers are a bit happier
      + CASE loyalty_tier(customer_id) WHEN 'Platinum' THEN 0.8 WHEN 'Gold' THEN 0.4 ELSE 0 END AS raw_score
  FROM scored
)
SELECT
  ABS(FARM_FINGERPRINT(k || 'survey')) AS survey_id,
  order_id,
  DATE_ADD(date_key, INTERVAL CAST(1 + u(k || 'lag') * 6 AS INT64) DAY) AS date_key,
  store_id,
  customer_id,
  CAST(GREATEST(0, LEAST(10, ROUND(raw_score))) AS INT64) AS score,
  main_topic
FROM rated
-- a survey answered after the last day of the data is not in the data yet
WHERE DATE_ADD(date_key, INTERVAL CAST(1 + u(k || 'lag') * 6 AS INT64) DAY) <= DATE '${end}';
