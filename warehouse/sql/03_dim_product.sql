-- 1,500 products: 250 per category. Low ids are the best sellers.
CREATE OR REPLACE TABLE `${dataset}.dim_product`
CLUSTER BY category AS
WITH cats AS (
  SELECT * FROM UNNEST([
    STRUCT(0 AS ci, 'Electronics' AS category, ['Phones', 'Audio', 'TV & Video', 'Accessories'] AS subs,
           ['Voltix', 'Sonora', 'Pixelle', 'Kairo', 'Nexo'] AS brands, 60.0 AS min_price, 4500.0 AS max_price, 0.80 AS cost_ratio),
    (1, 'Home', ['Kitchen', 'Bedding', 'Decor', 'Furniture'], ['Lar Doce', 'Cozi', 'Aldeia', 'Moradia', 'Brisa'], 25.0, 2800.0, 0.60),
    (2, 'Fashion', ['Women', 'Men', 'Kids', 'Shoes'], ['Linho & Co', 'Urbe', 'Cais', 'Pé Leve', 'Tramo'], 35.0, 650.0, 0.45),
    (3, 'Beauty', ['Skincare', 'Makeup', 'Fragrance', 'Hair'], ['Flor de Sal', 'Viço', 'Aurum', 'Pétala', 'Brilho'], 18.0, 480.0, 0.52),
    (4, 'Sports', ['Fitness', 'Outdoor', 'Cycling', 'Team Sports'], ['Fôlego', 'Trilha', 'Pedal', 'Arena', 'Ritmo'], 30.0, 3200.0, 0.64),
    (5, 'Toys', ['Games', 'Dolls', 'Building', 'Baby'], ['Brincar', 'Pião', 'Tijolinho', 'Ciranda', 'Nino'], 20.0, 900.0, 0.58)
  ])
),
products AS (
  SELECT id AS product_id, c.*, MOD(id - 1, 250) AS rank_in_category
  FROM UNNEST(GENERATE_ARRAY(1, 1500)) AS id
  JOIN cats c ON c.ci = DIV(id - 1, 250)
)
SELECT
  product_id,
  FORMAT('SKU-%05d', product_id) AS sku,
  category,
  subs[OFFSET(MOD(product_id * 7, 4))] AS subcategory,
  brands[OFFSET(skewed(CAST(product_id AS STRING) || 'b', 5, 1.4))] AS brand,
  FORMAT('%s %s %d', brands[OFFSET(skewed(CAST(product_id AS STRING) || 'b', 5, 1.4))],
         subs[OFFSET(MOD(product_id * 7, 4))], 100 + rank_in_category) AS product_name,
  ROUND(min_price + (max_price - min_price) * POW(u(CAST(product_id AS STRING) || 'p'), 3), 2) AS list_price,
  ROUND((min_price + (max_price - min_price) * POW(u(CAST(product_id AS STRING) || 'p'), 3))
        * (cost_ratio + 0.08 * (u(CAST(product_id AS STRING) || 'c') - 0.5)), 2) AS unit_cost,
  rank_in_category < 35 AS is_top_seller
FROM products;
