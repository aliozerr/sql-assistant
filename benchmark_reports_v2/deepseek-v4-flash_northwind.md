# Text-to-SQL Benchmark — deepseek-v4-flash on northwind

Provider `openai_compatible` · dialect `sqlite` · 1 run(s)/case

## Summary

- **Cases:** 150 · **Execution accuracy:** 95.3%
- **By difficulty:** easy 98% · medium 98% · hard 90%
- **Median latency:** 3460 ms · **Failures:** 7
- **Efficiency:** no PostgreSQL plan data (dialect without EXPLAIN accounting).

## Failures (7)

### ❌ `easy_count_orders` — How many orders have been placed in total?

- **Difficulty:** easy · **Pass rate:** 0% (1 runs) · **Tags:** aggregation
- **Outcome:** no_sql — model produced no SQL
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT COUNT(*) AS order_count FROM Orders
```

**Model SQL**
```sql
-- (model produced no SQL)
```

**Gold result** (? rows)
_(no rows)_

**Model result** (? rows)
_(no rows)_

### ❌ `medium_top3_categories_by_products` — Show the top 3 categories by number of products, highest first, with the category name and product count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — row 1 differs from the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT cat.CategoryName, COUNT(*) AS product_count FROM Products p JOIN Categories cat ON p.CategoryID = cat.CategoryID GROUP BY cat.CategoryID, cat.CategoryName ORDER BY product_count DESC LIMIT 3
```

**Model SQL**
```sql
SELECT Categories.CategoryName, COUNT(Products.ProductID) AS ProductCount FROM Products JOIN Categories ON Products.CategoryID = Categories.CategoryID GROUP BY Categories.CategoryName ORDER BY ProductCount DESC LIMIT 3
```

**Gold result** (3 rows)
| CategoryName | product_count |
| --- | --- |
| Confections | 13 |
| Beverages | 12 |
| Condiments | 12 |

**Model result** (3 rows)
| CategoryName | ProductCount |
| --- | --- |
| Confections | 13 |
| Seafood | 12 |
| Condiments | 12 |

### ❌ `hard_percentage_orders_to_germany` — What percentage of all orders were shipped to Germany?

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, conditional
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT 100.0 * SUM(CASE WHEN ShipCountry = 'Germany' THEN 1 ELSE 0 END) / COUNT(*) AS germany_percentage FROM Orders
```

**Model SQL**
```sql
SELECT ROUND(100.0 * SUM(CASE WHEN ShipCountry = 'Germany' THEN 1 ELSE 0 END) / COUNT(*), 2) AS percentage FROM Orders;
```

**Gold result** (1 rows)
| germany_percentage |
| --- |
| 13.46886131924825 |

**Model result** (1 rows)
| percentage |
| --- |
| 13.47 |

### ❌ `hard_orders_above_average_freight` — List the order ids and freight of orders whose freight is above the average freight of all orders.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** subquery, filter
- **Outcome:** no_sql — model produced no SQL
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT OrderID, Freight FROM Orders WHERE Freight > (SELECT AVG(Freight) FROM Orders)
```

**Model SQL**
```sql
-- (model produced no SQL)
```

**Gold result** (? rows)
_(no rows)_

**Model result** (? rows)
_(no rows)_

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
SELECT strftime('%m', o.OrderDate) AS month, ROUND(SUM(SUM(od.UnitPrice * od.Quantity * (1 - od.Discount))) OVER (ORDER BY strftime('%m', o.OrderDate)), 2) AS cumulative_revenue FROM Orders o INNER JOIN "Order Details" od ON o.OrderID = od.OrderID WHERE strftime('%Y', o.OrderDate) = '2016' GROUP BY strftime('%m', o.OrderDate) ORDER BY month;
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
| 01 | 3658051.75 |
| 02 | 6844956.24 |
| 03 | 10507648.31 |
| 04 | 13483351.58 |
| 05 | 16921274.05 |

### ❌ `hard_month_over_month_orders_2016` — For 2016, show each month, its order count, and the order count of the previous month.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, date
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
WITH m AS (SELECT strftime('%m', OrderDate) AS month, COUNT(*) AS n FROM Orders WHERE strftime('%Y', OrderDate)='2016' GROUP BY month) SELECT month, n, LAG(n) OVER (ORDER BY month) AS prev_n FROM m
```

**Model SQL**
```sql
WITH RECURSIVE dates(month_start) AS (
    SELECT '2015-12-01'
    UNION ALL
    SELECT date(month_start, '+1 month')
    FROM dates
    WHERE month_start < '2016-12-01'
),
monthly_counts AS (
    SELECT d.month_start,
           COALESCE(COUNT(o.OrderID), 0) AS order_count
    FROM dates d
    LEFT JOIN Orders o ON o.OrderDate >= d.month_start 
                       AND o.OrderDate < date(d.month_start, '+1 month')
    GROUP BY d.month_start
)
SELECT CAST(strftime('%m', d.month_start) AS INTEGER) AS month,
       mc.order_count,
       LAG(mc.order_count, 1, 0) OVER (ORDER BY d.month_start) AS prev_month_order_count
FROM dates d
LEFT JOIN monthly_counts mc ON d.month_start = mc.month_start
WHERE d.month_start >= '2016-01-01'
ORDER BY d.month_start;
```

**Gold result** (12 rows)
| month | n | prev_n |
| --- | --- | --- |
| 01 | 113 |  |
| 02 | 109 | 113 |
| 03 | 135 | 109 |
| 04 | 113 | 135 |
| 05 | 111 | 113 |

**Model result** (12 rows)
| month | order_count | prev_month_order_count |
| --- | --- | --- |
| 1 | 113 | 0 |
| 2 | 109 | 113 |
| 3 | 135 | 109 |
| 4 | 113 | 135 |
| 5 | 111 | 113 |

### ❌ `hard_pct_revenue_per_category` — For each category, show its name and its percentage share of total revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
WITH c AS (SELECT cat.CategoryName, SUM(od.UnitPrice*od.Quantity*(1-od.Discount)) AS rev FROM `Order Details` od JOIN Products p ON od.ProductID=p.ProductID JOIN Categories cat ON p.CategoryID=cat.CategoryID GROUP BY cat.CategoryID, cat.CategoryName) SELECT CategoryName, 100.0*rev/SUM(rev) OVER () AS pct FROM c
```

**Model SQL**
```sql
WITH total_revenue AS (
  SELECT SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS total
  FROM "Order Details" od
)
SELECT c.CategoryName,
       COALESCE(ROUND(SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) * 100.0 / tr.total, 2), 0) AS percentage_share
FROM Categories c
LEFT JOIN Products p ON c.CategoryID = p.CategoryID
LEFT JOIN "Order Details" od ON p.ProductID = od.ProductID
CROSS JOIN total_revenue tr
GROUP BY c.CategoryName, tr.total
ORDER BY c.CategoryName;
```

**Gold result** (8 rows)
| CategoryName | pct |
| --- | --- |
| Beverages | 20.554400457598007 |
| Condiments | 12.44353035026988 |
| Confections | 14.794777131530335 |
| Dairy Products | 12.93930561107246 |
| Grains/Cereals | 6.371405439889745 |

**Model result** (8 rows)
| CategoryName | percentage_share |
| --- | --- |
| Beverages | 20.55 |
| Condiments | 12.44 |
| Confections | 14.79 |
| Dairy Products | 12.94 |
| Grains/Cereals | 6.37 |

## Passes (showing 8 of 143)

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
SELECT COUNT(CustomerID) AS total_customers FROM Customers;
```

**Gold result** (1 rows)
| customer_count |
| --- |
| 93 |

**Model result** (1 rows)
| total_customers |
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
SELECT COUNT(*) FROM Products;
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
SELECT COUNT(*) FROM Employees
```

**Gold result** (1 rows)
| employee_count |
| --- |
| 9 |

**Model result** (1 rows)
| COUNT(*) |
| --- |
| 9 |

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
SELECT COUNT(*) FROM Categories;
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
SELECT COUNT(*) FROM Shippers;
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
SELECT COUNT(*) AS discontinued_count FROM Products WHERE Discontinued = '1'
```

**Gold result** (1 rows)
| discontinued_count |
| --- |
| 8 |

**Model result** (1 rows)
| discontinued_count |
| --- |
| 8 |

### ✅ `easy_customers_in_germany` — List the company names of all customers based in Germany.

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** filter
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT CompanyName FROM Customers WHERE Country = 'Germany'
```

**Model SQL**
```sql
SELECT CompanyName FROM Customers WHERE Country = 'Germany'
```

**Gold result** (11 rows)
| CompanyName |
| --- |
| Alfreds Futterkiste |
| Blauer See Delikatessen |
| Drachenblut Delikatessen |
| Frankenversand |
| Königlich Essen |

**Model result** (11 rows)
| CompanyName |
| --- |
| Alfreds Futterkiste |
| Blauer See Delikatessen |
| Drachenblut Delikatessen |
| Frankenversand |
| Königlich Essen |
