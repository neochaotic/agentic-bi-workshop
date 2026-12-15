-- Shared helpers, prepended to every script. Everything is deterministic:
-- u(key) maps a text key to a stable number in [0, 1), so a rebuild gives the
-- same data every time (no RAND()).
CREATE TEMP FUNCTION u(key STRING) AS (MOD(ABS(FARM_FINGERPRINT(key)), 1000000) / 1000000.0);
-- A bell-shaped number in [0, 1) (mean 0.5).
CREATE TEMP FUNCTION bell(key STRING) AS ((u(key || 'a') + u(key || 'b') + u(key || 'c')) / 3);
-- Pick an index 0..n-1 with small indexes more likely (power > 1 skews more).
CREATE TEMP FUNCTION skewed(key STRING, n INT64, power FLOAT64) AS (CAST(FLOOR(POW(u(key), power) * n) AS INT64));
-- A customer's loyalty tier and age band, from the id alone, so dim_customer and
-- the facts agree without a join. Low ids buy most often (see fct_sales), and the
-- tier leans on that: frequent buyers climb to Gold and Platinum.
CREATE TEMP FUNCTION loyalty_tier(id INT64) AS (
  CASE WHEN id IS NULL THEN NULL
       -- the heaviest buyers (the lowest ids) are the program's top tiers
       WHEN id <= 400 THEN 'Platinum' WHEN id <= 2000 THEN 'Gold'
       WHEN 0.6 * u(CAST(id AS STRING) || 't') + 0.4 * (1 - id / 400000) < 0.53 THEN 'Basic'
       WHEN 0.6 * u(CAST(id AS STRING) || 't') + 0.4 * (1 - id / 400000) < 0.732 THEN 'Silver'
       WHEN 0.6 * u(CAST(id AS STRING) || 't') + 0.4 * (1 - id / 400000) < 0.881 THEN 'Gold'
       ELSE 'Platinum' END);
CREATE TEMP FUNCTION age_band(id INT64) AS (
  CASE WHEN id IS NULL THEN NULL
       WHEN u(CAST(id AS STRING) || 'age') < 0.18 THEN '18-24' WHEN u(CAST(id AS STRING) || 'age') < 0.45 THEN '25-34'
       WHEN u(CAST(id AS STRING) || 'age') < 0.70 THEN '35-44' WHEN u(CAST(id AS STRING) || 'age') < 0.88 THEN '45-59'
       ELSE '60+' END);
