SELECT COUNT(*) AS row_count, SUM(quantity) AS units,
       SUM(revenue_idr) AS revenue_idr
FROM sales_curated WHERE sale_date = '2026-11-01';
