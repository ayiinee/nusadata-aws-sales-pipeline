SELECT sale_date, SUM(revenue_idr) AS revenue_idr
FROM sales_curated GROUP BY sale_date ORDER BY sale_date;
