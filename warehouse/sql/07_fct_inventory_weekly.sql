-- Weekly stock of the top sellers in every physical store (about 1.5 million rows).
-- Stockouts are rare, except Electronics in Recife from June 2026 and the Christmas peak.
CREATE OR REPLACE TABLE `${dataset}.fct_inventory_weekly`
PARTITION BY week_start
CLUSTER BY store_id, product_id AS
WITH weeks AS (
  SELECT DISTINCT week_start FROM `${dataset}.dim_date` WHERE week_start >= DATE '${start}'
),
sold AS (
  SELECT DATE_TRUNC(date_key, WEEK(MONDAY)) AS week_start, store_id, product_id, SUM(quantity) AS units_sold
  FROM `${dataset}.fct_sales`
  WHERE store_id >= 100
  GROUP BY 1, 2, 3
),
grid AS (
  SELECT w.week_start, s.store_id, p.product_id, p.category,
         CONCAT(CAST(s.store_id AS STRING), '-', CAST(p.product_id AS STRING), '-', CAST(w.week_start AS STRING)) AS k
  FROM weeks w
  JOIN `${dataset}.dim_store` s ON s.channel = 'Store' AND w.week_start >= DATE_TRUNC(s.opened_date, WEEK(MONDAY))
  JOIN `${dataset}.dim_product` p ON p.is_top_seller
)
SELECT
  g.week_start,
  g.store_id,
  g.product_id,
  IFNULL(sd.units_sold, 0) AS units_sold,
  stockout_days,
  CAST(ROUND(IF(stockout_days >= 5, 0, (IFNULL(sd.units_sold, 0) + 2) * (1.5 + 2.5 * u(g.k || 'oh')))) AS INT64) AS on_hand_units
FROM (
  SELECT *,
    CASE
      WHEN store_id IN (132, 133) AND category = 'Electronics' AND week_start >= DATE '2026-06-01'
        THEN 3 + CAST(FLOOR(u(k || 's') * 5) AS INT64)  -- 3 to 7 days: CAST rounds, FLOOR keeps it inside the week
      WHEN EXTRACT(MONTH FROM week_start) = 12 AND u(k || 's') < 0.25 THEN 1 + CAST(u(k || 'd') * 3 AS INT64)
      WHEN u(k || 's') < 0.05 THEN 1 + CAST(u(k || 'd') * 2 AS INT64)
      ELSE 0
    END AS stockout_days
  FROM grid
) g
LEFT JOIN sold sd USING (week_start, store_id, product_id);
