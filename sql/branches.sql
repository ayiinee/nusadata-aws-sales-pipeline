SELECT branch_id, SUM(revenue_idr) AS revenue_idr
FROM sales_curated GROUP BY branch_id ORDER BY branch_id;
