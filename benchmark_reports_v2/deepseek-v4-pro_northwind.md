# Text-to-SQL Benchmark — deepseek-v4-pro on northwind

Provider `openai_compatible` · dialect `sqlite` · 1 run(s)/case

## Summary

- **Cases:** 150 · **Execution accuracy:** 97.3%
- **By difficulty:** easy 100% · medium 100% · hard 92%
- **Median latency:** 6103 ms · **Failures:** 4
- **Efficiency:** no PostgreSQL plan data (dialect without EXPLAIN accounting).

## Failures (4)

### ❌ `hard_monthly_orders_recent_year` — How many orders were placed in each month of the most recent year present in the data? Show the month and order count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, group_by, date, subquery
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT strftime('%m', OrderDate) AS order_month, COUNT(*) AS order_count FROM Orders WHERE strftime('%Y', OrderDate) = (SELECT MAX(strftime('%Y', OrderDate)) FROM Orders) GROUP BY order_month
```

**Model SQL**
```sql
WITH max_year AS (SELECT MAX(CAST(strftime('%Y', OrderDate) AS INTEGER)) AS yr FROM Orders WHERE OrderDate IS NOT NULL) SELECT CAST(strftime('%m', OrderDate) AS INTEGER) AS month, COUNT(*) AS order_count FROM Orders WHERE CAST(strftime('%Y', OrderDate) AS INTEGER) = (SELECT yr FROM max_year) AND OrderDate IS NOT NULL GROUP BY month ORDER BY month
```

**Gold result** (10 rows)
| order_month | order_count |
| --- | --- |
| 01 | 109 |
| 02 | 100 |
| 03 | 130 |
| 04 | 124 |
| 05 | 125 |

**Model result** (10 rows)
| month | order_count |
| --- | --- |
| 1 | 109 |
| 2 | 100 |
| 3 | 130 |
| 4 | 124 |
| 5 | 125 |

### ❌ `hard_percentage_discontinued` — What percentage of products are discontinued?

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, conditional
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT 100.0 * SUM(CASE WHEN Discontinued = 1 THEN 1 ELSE 0 END) / COUNT(*) AS discontinued_percentage FROM Products
```

**Model SQL**
```sql
SELECT ROUND(100.0 * AVG(Discontinued = '1'), 2) AS discontinued_percentage FROM Products
```

**Gold result** (1 rows)
| discontinued_percentage |
| --- |
| 10.38961038961039 |

**Model result** (1 rows)
| discontinued_percentage |
| --- |
| 10.39 |

### ❌ `hard_running_total_monthly_revenue_2016` — For 2016, show each month and the running cumulative revenue through that month.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, date
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
WITH m AS (SELECT strftime('%m', o.OrderDate) AS month, SUM(od.UnitPrice*od.Quantity*(1-od.Discount)) AS rev FROM Orders o JOIN `Order Details` od ON o.OrderID=od.OrderID WHERE strftime('%Y', o.OrderDate)='2016' GROUP BY month) SELECT month, SUM(rev) OVER (ORDER BY month) AS running_rev FROM m
```

**Model SQL**
```sql
WITH monthly AS (SELECT CAST(strftime('%m', o.OrderDate) AS INTEGER) AS month, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS revenue FROM Orders o JOIN "Order Details" od ON o.OrderID = od.OrderID WHERE strftime('%Y', o.OrderDate) = '2016' GROUP BY month) SELECT month, SUM(revenue) OVER (ORDER BY month) AS cumulative_revenue FROM monthly ORDER BY month
```

**Gold result** (12 rows)
| month | running_rev |
| --- | --- |
| 01 | 3658051.75 |
| 02 | 6844956.24 |
| 03 | 10507648.31 |
| 04 | 13483351.58 |
| 05 | 16921274.05 |

**Model result** (12 rows)
| month | cumulative_revenue |
| --- | --- |
| 1 | 3658051.75 |
| 2 | 6844956.24 |
| 3 | 10507648.31 |
| 4 | 13483351.58 |
| 5 | 16921274.05 |

### ❌ `hard_yoy_revenue_growth` — Show each year, its total revenue and the previous year's total revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, date
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
WITH y AS (SELECT strftime('%Y', o.OrderDate) AS year, SUM(od.UnitPrice*od.Quantity*(1-od.Discount)) AS rev FROM Orders o JOIN `Order Details` od ON o.OrderID=od.OrderID GROUP BY year) SELECT year, rev, LAG(rev) OVER (ORDER BY year) AS prev_rev FROM y
```

**Model SQL**
```sql
WITH yearly_revenue AS (SELECT CAST(strftime('%Y', o.OrderDate) AS INTEGER) AS Year, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS TotalRevenue FROM Orders o JOIN "Order Details" od ON o.OrderID = od.OrderID GROUP BY Year) SELECT Year, TotalRevenue, LAG(TotalRevenue) OVER (ORDER BY Year) AS PreviousYearRevenue FROM yearly_revenue ORDER BY Year
```

**Gold result** (12 rows)
| year | rev | prev_rev |
| --- | --- | --- |
| 2012 | 18823201.72 |  |
| 2013 | 38633120.01 | 18823201.72 |
| 2014 | 38870148.13 | 38633120.01 |
| 2015 | 41423456.72 | 38870148.13 |
| 2016 | 40568672.36 | 41423456.72 |

**Model result** (12 rows)
| Year | TotalRevenue | PreviousYearRevenue |
| --- | --- | --- |
| 2012 | 18823201.72 |  |
| 2013 | 38633120.01 | 18823201.72 |
| 2014 | 38870148.13 | 38633120.01 |
| 2015 | 41423456.72 | 38870148.13 |
| 2016 | 40568672.36 | 41423456.72 |

## Passes (showing 8 of 146)

### ✅ `easy_count_customers` — How many customers are there in total?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT COUNT(*) AS customer_count FROM Customers
```

**Model SQL**
```sql
SELECT COUNT(*) FROM Customers
```

**Gold result** (1 rows)
| customer_count |
| --- |
| 93 |

**Model result** (1 rows)
| COUNT(*) |
| --- |
| 93 |

### ✅ `easy_count_products` — How many products are there in total?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT COUNT(*) AS product_count FROM Products
```

**Model SQL**
```sql
SELECT COUNT(*) FROM Products
```

**Gold result** (1 rows)
| product_count |
| --- |
| 77 |

**Model result** (1 rows)
| COUNT(*) |
| --- |
| 77 |

### ✅ `easy_count_employees` — How many employees are there?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT COUNT(*) AS employee_count FROM Employees
```

**Model SQL**
```sql
SELECT COUNT(*) AS employee_count FROM Employees;
```

**Gold result** (1 rows)
| employee_count |
| --- |
| 9 |

**Model result** (1 rows)
| employee_count |
| --- |
| 9 |

### ✅ `easy_count_orders` — How many orders have been placed in total?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT COUNT(*) AS order_count FROM Orders
```

**Model SQL**
```sql
SELECT COUNT(*) AS total_orders FROM Orders
```

**Gold result** (1 rows)
| order_count |
| --- |
| 16282 |

**Model result** (1 rows)
| total_orders |
| --- |
| 16282 |

### ✅ `easy_count_suppliers` — How many suppliers are there?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT COUNT(*) AS supplier_count FROM Suppliers
```

**Model SQL**
```sql
SELECT COUNT(*) AS supplier_count FROM Suppliers
```

**Gold result** (1 rows)
| supplier_count |
| --- |
| 29 |

**Model result** (1 rows)
| supplier_count |
| --- |
| 29 |

### ✅ `easy_count_categories` — How many product categories are there?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT COUNT(*) AS category_count FROM Categories
```

**Model SQL**
```sql
SELECT COUNT(*) FROM Categories
```

**Gold result** (1 rows)
| category_count |
| --- |
| 8 |

**Model result** (1 rows)
| COUNT(*) |
| --- |
| 8 |

### ✅ `easy_count_shippers` — How many shippers are there?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT COUNT(*) AS shipper_count FROM Shippers
```

**Model SQL**
```sql
SELECT COUNT(*) FROM Shippers
```

**Gold result** (1 rows)
| shipper_count |
| --- |
| 3 |

**Model result** (1 rows)
| COUNT(*) |
| --- |
| 3 |

### ✅ `easy_count_discontinued` — How many products are discontinued?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation, filter
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT COUNT(*) AS discontinued_count FROM Products WHERE Discontinued = 1
```

**Model SQL**
```sql
SELECT COUNT(*) FROM Products WHERE Discontinued = '1';
```

**Gold result** (1 rows)
| discontinued_count |
| --- |
| 8 |

**Model result** (1 rows)
| COUNT(*) |
| --- |
| 8 |
