-- 48 physical stores in 24 cities, plus the website and the app.
CREATE OR REPLACE TABLE `${dataset}.dim_store` AS
WITH cities AS (
  SELECT * FROM UNNEST([
    STRUCT('São Paulo' AS city, 'SP' AS state, 'Southeast' AS region, 3.0 AS size_factor),
    ('Campinas', 'SP', 'Southeast', 1.2), ('Santos', 'SP', 'Southeast', 1.0), ('Ribeirão Preto', 'SP', 'Southeast', 0.9),
    ('Rio de Janeiro', 'RJ', 'Southeast', 2.4), ('Niterói', 'RJ', 'Southeast', 0.9),
    ('Belo Horizonte', 'MG', 'Southeast', 1.6), ('Uberlândia', 'MG', 'Southeast', 0.8), ('Vitória', 'ES', 'Southeast', 0.8),
    ('Curitiba', 'PR', 'South', 1.4), ('Londrina', 'PR', 'South', 0.7), ('Porto Alegre', 'RS', 'South', 1.4),
    ('Caxias do Sul', 'RS', 'South', 0.7), ('Florianópolis', 'SC', 'South', 1.0), ('Joinville', 'SC', 'South', 0.7),
    ('Salvador', 'BA', 'Northeast', 1.4), ('Recife', 'PE', 'Northeast', 1.3), ('Fortaleza', 'CE', 'Northeast', 1.3),
    ('Natal', 'RN', 'Northeast', 0.7), ('São Luís', 'MA', 'Northeast', 0.7),
    ('Brasília', 'DF', 'Center-West', 1.5), ('Goiânia', 'GO', 'Center-West', 1.0),
    ('Manaus', 'AM', 'North', 1.0), ('Belém', 'PA', 'North', 0.9)
  ]) WITH OFFSET AS city_index
),
physical AS (
  SELECT
    100 + city_index * 2 + n AS store_id,
    FORMAT('Maré %s %s', city, IF(n = 0, 'Center', 'Mall')) AS store_name,
    'Store' AS channel,
    IF(n = 0, 'Street', 'Mall') AS store_format,
    city, state, region,
    CAST(ROUND(size_factor * IF(n = 0, 1.0, 0.8) * (0.85 + 0.3 * u(city || n)) * 1800) AS INT64) AS size_m2,
    -- one new store opens in the period
    IF(city = 'Goiânia' AND n = 1, DATE '2025-03-15',
       DATE_SUB(DATE '${start}', INTERVAL CAST(365 + u(city || n || 'o') * 3000 AS INT64) DAY)) AS opened_date,
    size_factor * IF(n = 0, 1.0, 0.8) AS traffic_factor
  FROM cities, UNNEST([0, 1]) AS n
)
SELECT * FROM physical
UNION ALL
SELECT 1, 'Maré Online', 'Website', 'Online', NULL, NULL, 'Online', NULL, DATE '2019-01-01', 1.0
UNION ALL
SELECT 2, 'Maré App', 'App', 'Online', NULL, NULL, 'Online', NULL, DATE '2021-06-01', 1.0;
