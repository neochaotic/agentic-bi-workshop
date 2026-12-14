-- Shared helpers, prepended to every script. Everything is deterministic:
-- u(key) maps a text key to a stable number in [0, 1), so a rebuild gives the
-- same data every time (no RAND()).
CREATE TEMP FUNCTION u(key STRING) AS (MOD(ABS(FARM_FINGERPRINT(key)), 1000000) / 1000000.0);
-- A bell-shaped number in [0, 1) (mean 0.5).
CREATE TEMP FUNCTION bell(key STRING) AS ((u(key || 'a') + u(key || 'b') + u(key || 'c')) / 3);
-- Pick an index 0..n-1 with small indexes more likely (power > 1 skews more).
CREATE TEMP FUNCTION skewed(key STRING, n INT64, power FLOAT64) AS (CAST(FLOOR(POW(u(key), power) * n) AS INT64));
