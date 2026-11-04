SELECT COUNT(*) AS row_count, SUM(quantity) AS units,
       SUM(revenue_idr) AS revenue_idr
FROM sales_curated;
