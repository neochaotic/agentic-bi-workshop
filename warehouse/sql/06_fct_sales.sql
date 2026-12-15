-- One row per order line, about 17.5 million rows. Returns are kept on the line
-- (returned_quantity, refund_amount) so return rates need no second fact.
--
-- Stories planted in the data, for the agent to find:
--   * seasonality: Black Friday, Christmas, Mother's Day, Back to School;
--   * online grows much faster than stores, the app has the highest ticket;
--   * Fashion bought online is returned three times more often (sizing);
--   * Home Mega Sale (August 2026): shoppers stock up, so Home revenue jumps, but
--     at 45% off almost every line sells below cost and the month's margin is negative;
--   * from June 2026 the Recife stores run out of Electronics and sell less of it.
CREATE OR REPLACE TABLE `${dataset}.fct_sales`
PARTITION BY date_key
CLUSTER BY store_id, product_id AS
WITH cat_weights AS (
  SELECT * FROM UNNEST([
    STRUCT(0 AS ci, 0.17 AS w, 1.4 AS online_boost), (1, 0.20, 0.9), (2, 0.27, 1.1), (3, 0.13, 1.0), (4, 0.12, 0.9), (5, 0.11, 1.0)
  ])
),
-- Category weights per month and channel kind, turned into [lo, hi) ranges.
month_cat AS (
  SELECT m, online, ci,
    w * IF(online, online_boost, 1.0)
      * CASE WHEN ci = 5 AND m = 12 THEN 3.0 WHEN ci = 5 AND m = 10 THEN 1.6
             WHEN ci = 3 AND m = 5 THEN 2.0 WHEN ci = 0 AND m = 11 THEN 1.8
             WHEN ci = 4 AND m IN (1, 2) THEN 1.5 WHEN ci = 2 AND m IN (6, 7) THEN 1.3 ELSE 1.0 END AS weight
  FROM cat_weights, UNNEST(GENERATE_ARRAY(1, 12)) AS m, UNNEST([TRUE, FALSE]) AS online
),
cat_ranges AS (
  SELECT m, online, ci,
    -- the first category starts at 0 (a window over no rows is NULL, not 0)
    IFNULL(SUM(weight) OVER (PARTITION BY m, online ORDER BY ci ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0) / SUM(weight) OVER (PARTITION BY m, online) AS lo,
    SUM(weight) OVER (PARTITION BY m, online ORDER BY ci) / SUM(weight) OVER (PARTITION BY m, online) AS hi
  FROM month_cat
),
store_days AS (
  SELECT
    d.date_key, d.month, d.season_event, s.store_id, s.channel, s.region,
    s.channel != 'Store' AS online,
    CAST(ROUND(
      CASE s.channel WHEN 'Website' THEN 520 WHEN 'App' THEN 260 ELSE 105 * s.traffic_factor END
      -- yearly growth: online grows faster
      * POW(IF(s.channel = 'Store', 1.04, IF(s.channel = 'App', 1.38, 1.22)), DATE_DIFF(d.date_key, DATE '${start}', DAY) / 365.0)
      -- weekly pattern: stores sell more on weekends
      * IF(d.is_weekend, IF(s.channel = 'Store', 1.35, 0.9), 1.0)
      * CASE d.season_event WHEN 'Black Friday' THEN IF(s.channel = 'Store', 2.6, 4.0) WHEN 'Christmas' THEN 1.8
                            WHEN "Mother's Day" THEN 1.5 WHEN 'Back to School' THEN 1.15 ELSE 1.0 END
      -- a new store ramps up over its first six months
      * LEAST(1.0, 0.4 + DATE_DIFF(d.date_key, s.opened_date, DAY) / 300.0)
      * (0.85 + 0.3 * u(CAST(s.store_id AS STRING) || CAST(d.date_key AS STRING)))
    ) AS INT64) AS n_orders
  FROM `${dataset}.dim_date` d
  JOIN `${dataset}.dim_store` s ON d.date_key >= s.opened_date
),
orders AS (
  SELECT
    sd.*, o,
    FORMAT('%d-%s-%d', store_id, FORMAT_DATE('%Y%m%d', date_key), o) AS ok
  FROM store_days sd, UNNEST(GENERATE_ARRAY(1, n_orders)) AS o
),
lines AS (
  SELECT
    od.*,
    -- text, not a number: ids this long get rounded by JSON, JavaScript and LLMs
    CAST(ABS(FARM_FINGERPRINT(od.ok)) AS STRING) AS order_id,
    line_number,
    od.ok || '-' || line_number AS lk
  FROM (
    SELECT *,
      -- the app basket is bigger
      1 + CAST(FLOOR(POW(u(ok || 'n'), IF(channel = 'App', 1.0, 1.6)) * 4) AS INT64) AS n_lines0,
      -- every online order has a customer; 60% of store orders use the loyalty card.
      -- The app skews young: half the time an older customer's app order goes to another customer.
      IF(online OR u(ok || 'c') < 0.6,
         IF(channel = 'App' AND age_band(1 + skewed(ok || 'cust', 400000, 1.3)) IN ('45-59', '60+') AND u(ok || 'young') < 0.5,
            1 + skewed(ok || 'cust2', 400000, 1.3), 1 + skewed(ok || 'cust', 400000, 1.3)),
         NULL) AS customer_id,
      TIMESTAMP_ADD(TIMESTAMP(date_key, 'America/Sao_Paulo'),
        INTERVAL CAST(IF(online, u(ok || 'h') * 86399, 36000 + bell(ok || 'h') * 39600) AS INT64) SECOND) AS sold_at
    FROM orders
  ) od,
  -- better tiers fill bigger baskets: one more line, more often the higher the tier
  UNNEST(GENERATE_ARRAY(1, n_lines0 + IF(u(ok || 'tier') < CASE loyalty_tier(customer_id)
      WHEN 'Platinum' THEN 0.45 WHEN 'Gold' THEN 0.3 WHEN 'Silver' THEN 0.12 ELSE 0 END, 1, 0))) AS line_number
),
picked AS (
  SELECT l.*, cr.ci, 1 + cr.ci * 250 + skewed(l.lk || 'p', 250, 1.8) AS product_id
  FROM lines l
  JOIN cat_ranges cr ON cr.m = l.month AND cr.online = l.online AND u(l.lk || 'cat') >= cr.lo AND u(l.lk || 'cat') < cr.hi
),
-- The best active promotion for each day and category (BigQuery cannot run
-- this as a correlated subquery per line).
promo_day AS (
  SELECT d.date_key, c.category,
    ARRAY_AGG(STRUCT(pr.promotion_id, pr.promotion_name, pr.discount_pct) ORDER BY pr.discount_pct DESC LIMIT 1)[OFFSET(0)] AS promo
  FROM `${dataset}.dim_date` d
  CROSS JOIN (SELECT DISTINCT category FROM `${dataset}.dim_product`) c
  CROSS JOIN `${dataset}.dim_promotion` pr
  WHERE d.date_key BETWEEN pr.start_date AND pr.end_date AND (pr.category IS NULL OR pr.category = c.category)
  GROUP BY 1, 2
),
priced AS (
  SELECT
    pk.*, p.category, p.list_price, p.unit_cost, pd.promo,
    IFNULL(pd.promo.promotion_name LIKE 'Home Mega Sale%', FALSE) AS mega_sale,
    1 + IF(u(pk.lk || 'q') < 0.14, 1, 0) + IF(u(pk.lk || 'q') < 0.04, 1, 0) AS quantity
  FROM picked pk
  JOIN `${dataset}.dim_product` p USING (product_id)
  LEFT JOIN promo_day pd ON pd.date_key = pk.date_key AND pd.category = p.category
  -- the Recife stockout: most Electronics sales there simply do not happen
  WHERE NOT (pk.store_id IN (132, 133) AND p.category = 'Electronics' AND pk.date_key >= DATE '2026-06-01'
             AND u(pk.lk || 'stockout') < 0.7)
),
final AS (
  SELECT
    -- in the Home Mega Sale shoppers stock up: two or three units per line
    * REPLACE (quantity + IF(mega_sale, 1 + IF(u(lk || 'mega') < 0.5, 1, 0), 0) AS quantity),
    -- most shoppers use an active promotion; in the Mega Sale nearly everyone does
    IF(promo.promotion_id IS NOT NULL AND u(lk || 'promo') < IF(mega_sale, 0.97, 0.65), promo, NULL) AS used_promo,
    u(lk || 'ret') < CASE WHEN category = 'Fashion' AND online THEN 0.19 WHEN category = 'Fashion' THEN 0.06
                          WHEN category = 'Electronics' THEN 0.05 ELSE 0.03 END
      -- a return is only recorded if it happened by the last day of the data
      AND DATE_ADD(date_key, INTERVAL 2 + CAST(u(lk || 'rd') * 20 AS INT64) DAY) <= DATE '${end}' AS returned,
    -- payment mix by age: Pix for the young, credit card for the older (anonymous: the average)
    CASE age_band(customer_id) WHEN '18-24' THEN 0.30 WHEN '25-34' THEN 0.40 WHEN '35-44' THEN 0.52
         WHEN '45-59' THEN 0.62 WHEN '60+' THEN 0.70 ELSE 0.52 END AS pay_credit,
    CASE age_band(customer_id) WHEN '18-24' THEN 0.55 WHEN '25-34' THEN 0.44 WHEN '35-44' THEN 0.32
         WHEN '45-59' THEN 0.22 WHEN '60+' THEN 0.15 ELSE 0.32 END AS pay_pix
  FROM priced
)
SELECT
  order_id,
  line_number,
  date_key,
  sold_at,
  -- the local hour, so nobody has to remember that a TIMESTAMP is in UTC
  EXTRACT(HOUR FROM sold_at AT TIME ZONE 'America/Sao_Paulo') AS sold_hour_local,
  store_id,
  customer_id,
  product_id,
  used_promo.promotion_id AS promotion_id,
  -- one payment method per order, not per line
  -- younger customers pay with Pix far more often; older ones with a credit card
  CASE WHEN u(ok || 'pay') < pay_credit THEN 'Credit card' WHEN u(ok || 'pay') < pay_credit + pay_pix THEN 'Pix'
       WHEN u(ok || 'pay') < 0.95 THEN 'Debit card' ELSE 'Gift card' END AS payment_method,
  quantity,
  list_price AS unit_price,
  ROUND(quantity * list_price, 2) AS gross_amount,
  ROUND(quantity * list_price * IFNULL(used_promo.discount_pct, 0), 2) AS discount_amount,
  ROUND(quantity * list_price * (1 - IFNULL(used_promo.discount_pct, 0)), 2) AS net_amount,
  ROUND(quantity * unit_cost, 2) AS cost_amount,
  IF(returned, quantity, 0) AS returned_quantity,
  IF(returned, ROUND(quantity * list_price * (1 - IFNULL(used_promo.discount_pct, 0)), 2), 0) AS refund_amount,
  IF(returned, CASE WHEN category = 'Fashion' THEN IF(u(lk || 'why') < 0.7, 'Wrong size', 'Changed mind')
                    WHEN u(lk || 'why') < 0.5 THEN 'Defective' ELSE 'Changed mind' END, NULL) AS return_reason,
  IF(returned, DATE_ADD(date_key, INTERVAL 2 + CAST(u(lk || 'rd') * 20 AS INT64) DAY), NULL) AS return_date
FROM final;
