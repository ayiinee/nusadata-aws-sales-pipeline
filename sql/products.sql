SELECT product_id, SUM(quantity) AS units, SUM(revenue_idr) AS revenue_idr
FROM sales_curated GROUP BY product_id ORDER BY product_id;
