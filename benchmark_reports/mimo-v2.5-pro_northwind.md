# Text-to-SQL Benchmark — mimo-v2.5-pro on northwind

Provider `openai_compatible` · dialect `sqlite` · 1 run(s)/case

## Summary

- **Cases:** 150 · **Execution accuracy:** 92.0%
- **By difficulty:** easy 100% · medium 96% · hard 80%
- **Median latency:** 3348 ms · **Failures:** 12
- **Efficiency:** no PostgreSQL plan data (dialect without EXPLAIN accounting).

## Failures (12)

### ❌ `medium_top5_customers_by_orders` — Show the top 5 customers by number of orders, highest first, with their company name and order count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — row 0 differs from the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT c.CompanyName, COUNT(o.OrderID) AS order_count FROM Customers c JOIN Orders o ON c.CustomerID = o.CustomerID GROUP BY c.CustomerID, c.CompanyName ORDER BY order_count DESC LIMIT 5
```

**Model SQL**
```sql
SELECT c.CompanyName, COUNT(DISTINCT o.OrderID) AS order_count FROM Customers c JOIN Orders o ON c.CustomerID = o.CustomerID GROUP BY c.CompanyName ORDER BY order_count DESC LIMIT 5
```

**Gold result** (5 rows)
| CompanyName | order_count |
| --- | --- |
| B's Beverages | 210 |
| LILA-Supermercado | 203 |
| Ricardo Adocicados | 203 |
| Gourmet Lanchonetes | 202 |
| Princesa Isabel Vinhos | 200 |

**Model result** (5 rows)
| CompanyName | order_count |
| --- | --- |
| IT | 335 |
| B's Beverages | 210 |
| Ricardo Adocicados | 203 |
| LILA-Supermercado | 203 |
| Gourmet Lanchonetes | 202 |

### ❌ `medium_revenue_per_product` — What is the total revenue per product? Show the product name and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT p.ProductName, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS revenue FROM `Order Details` od JOIN Products p ON od.ProductID = p.ProductID GROUP BY p.ProductID, p.ProductName
```

**Model SQL**
```sql
SELECT p.ProductName, ROUND(SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)), 2) AS revenue FROM Products p JOIN "Order Details" od ON p.ProductID = od.ProductID GROUP BY p.ProductID, p.ProductName ORDER BY revenue DESC
```

**Gold result** (77 rows)
| ProductName | revenue |
| --- | --- |
| Chai | 3632174.1 |
| Chang | 3830510.96 |
| Aniseed Syrup | 2021624.0 |
| Chef Anton's Cajun Seasoning | 4370573.9 |
| Chef Anton's Gumbo Mix | 4261021.350000001 |

**Model result** (77 rows)
| ProductName | revenue |
| --- | --- |
| Côte de Blaye | 53265895.23 |
| Thüringer Rostbratwurst | 24623469.23 |
| Mishi Kobe Niku | 19423037.5 |
| Sir Rodney's Marmalade | 16653807.36 |
| Carnarvon Tigers | 12604671.88 |

### ❌ `hard_customer_with_most_orders` — Which single customer has placed the most orders? Show the company name and the order count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT c.CompanyName, COUNT(*) AS order_count FROM Customers c JOIN Orders o ON c.CustomerID = o.CustomerID GROUP BY c.CustomerID, c.CompanyName ORDER BY order_count DESC LIMIT 1
```

**Model SQL**
```sql
SELECT c.CompanyName, COUNT(o.OrderID) AS order_count FROM Customers c JOIN Orders o ON c.CustomerID = o.CustomerID GROUP BY c.CompanyName ORDER BY order_count DESC LIMIT 1;
```

**Gold result** (1 rows)
| CompanyName | order_count |
| --- | --- |
| B's Beverages | 210 |

**Model result** (1 rows)
| CompanyName | order_count |
| --- | --- |
| IT | 335 |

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
SELECT ROUND(100.0 * COUNT(CASE WHEN ShipCountry = 'Germany' THEN 1 END) / COUNT(*), 2) AS percentage FROM Orders
```

**Gold result** (1 rows)
| germany_percentage |
| --- |
| 13.46886131924825 |

**Model result** (1 rows)
| percentage |
| --- |
| 13.47 |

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
SELECT ROUND(100.0 * COUNT(CASE WHEN Discontinued = '1' THEN 1 END) / COUNT(*), 2) AS discontinued_percentage FROM Products
```

**Gold result** (1 rows)
| discontinued_percentage |
| --- |
| 10.38961038961039 |

**Model result** (1 rows)
| discontinued_percentage |
| --- |
| 10.39 |

### ❌ `hard_revenue_share_per_category` — For each category, show the category name, its total revenue, and that revenue as a percentage of overall revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT cat.CategoryName, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS revenue, 100.0 * SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) / SUM(SUM(od.UnitPrice * od.Quantity * (1 - od.Discount))) OVER () AS revenue_percentage FROM `Order Details` od JOIN Products p ON od.ProductID = p.ProductID JOIN Categories cat ON p.CategoryID = cat.CategoryID GROUP BY cat.CategoryID, cat.CategoryName
```

**Model SQL**
```sql
WITH CategoryRevenue AS (SELECT c.CategoryID, c.CategoryName, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS total_revenue FROM Categories c JOIN Products p ON c.CategoryID = p.CategoryID JOIN "Order Details" od ON p.ProductID = od.ProductID GROUP BY c.CategoryID, c.CategoryName), OverallRevenue AS (SELECT SUM(UnitPrice * Quantity * (1 - Discount)) AS total FROM "Order Details") SELECT cr.CategoryName, cr.total_revenue, ROUND(cr.total_revenue / (SELECT total FROM OverallRevenue) * 100, 2) AS revenue_percentage FROM CategoryRevenue cr ORDER BY cr.total_revenue DESC
```

**Gold result** (8 rows)
| CategoryName | revenue | revenue_percentage |
| --- | --- | --- |
| Beverages | 92163184.18 | 20.554400457598007 |
| Condiments | 55795126.785 | 12.44353035026988 |
| Confections | 66337803.065 | 14.794777131530335 |
| Dairy Products | 58018116.785 | 12.93930561107246 |
| Grains/Cereals | 28568530.3375 | 6.371405439889745 |

**Model result** (8 rows)
| CategoryName | total_revenue | revenue_percentage |
| --- | --- | --- |
| Beverages | 92163184.18 | 20.55 |
| Confections | 66337803.065 | 14.79 |
| Meat/Poultry | 64881147.9695 | 14.47 |
| Dairy Products | 58018116.785 | 12.94 |
| Condiments | 55795126.785 | 12.44 |

### ❌ `hard_orders_revenue_per_country` — For each ship country, show the country, the number of orders, and the total revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, distinct, group_by
- **Outcome:** exec_error — generated SQL failed: Read-only SQL execution failed: OperationalError
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT o.ShipCountry, COUNT(DISTINCT o.OrderID) AS order_count, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS revenue FROM Orders o JOIN `Order Details` od ON o.OrderID = od.OrderID GROUP BY o.ShipCountry
```

**Model SQL**
```sql
SELECT ShipCountry, COUNT(DISTINCT OrderID) AS NumberOfOrders, SUM(UnitPrice * Quantity * (1 - Discount)) AS TotalRevenue FROM Orders JOIN "Order Details" ON Orders.OrderID = "Order Details".OrderID GROUP BY ShipCountry ORDER BY ShipCountry
```

**Gold result** (? rows)
_(no rows)_

**Model result** (? rows)
_(no rows)_

### ❌ `hard_last_order_per_customer` — For each customer, show the company name and the date of their most recent order.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by, date
- **Outcome:** wrong_result — row count mismatch: expected 93, got 92
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT c.CompanyName, MAX(o.OrderDate) AS last_order_date FROM Customers c JOIN Orders o ON c.CustomerID = o.CustomerID GROUP BY c.CustomerID, c.CompanyName
```

**Model SQL**
```sql
SELECT c.CompanyName, MAX(o.OrderDate) AS MostRecentOrderDate FROM Customers c LEFT JOIN Orders o ON c.CustomerID = o.CustomerID GROUP BY c.CompanyName ORDER BY c.CompanyName;
```

**Gold result** (93 rows)
| CompanyName | last_order_date |
| --- | --- |
| Alfreds Futterkiste | 2023-10-15 09:15:19 |
| Ana Trujillo Emparedados y helados | 2023-10-23 11:35:41 |
| Antonio Moreno Taquería | 2023-10-22 08:20:18 |
| Around the Horn | 2023-09-04 03:43:14 |
| Berglunds snabbköp | 2023-10-22 23:01:39 |

**Model result** (92 rows)
| CompanyName | MostRecentOrderDate |
| --- | --- |
| Alfreds Futterkiste | 2023-10-15 09:15:19 |
| Ana Trujillo Emparedados y helados | 2023-10-23 11:35:41 |
| Antonio Moreno Taquería | 2023-10-22 08:20:18 |
| Around the Horn | 2023-09-04 03:43:14 |
| B's Beverages | 2023-10-18 17:27:12 |

### ❌ `hard_product_price_bands` — Group products into price bands (low under 20, mid 20-50, high 50+) and show how many products are in each band.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** conditional, aggregation, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT CASE WHEN UnitPrice < 20 THEN 'low' WHEN UnitPrice < 50 THEN 'mid' ELSE 'high' END AS price_band, COUNT(*) AS product_count FROM Products GROUP BY price_band
```

**Model SQL**
```sql
SELECT CASE WHEN UnitPrice < 20 THEN 'low (under 20)' WHEN UnitPrice >= 20 AND UnitPrice <= 50 THEN 'mid (20-50)' ELSE 'high (50+)' END AS price_band, COUNT(*) AS product_count FROM Products GROUP BY price_band ORDER BY CASE WHEN UnitPrice < 20 THEN 1 WHEN UnitPrice >= 20 AND UnitPrice <= 50 THEN 2 ELSE 3 END
```

**Gold result** (3 rows)
| price_band | product_count |
| --- | --- |
| high | 7 |
| low | 39 |
| mid | 31 |

**Model result** (3 rows)
| price_band | product_count |
| --- | --- |
| low (under 20) | 39 |
| mid (20-50) | 31 |
| high (50+) | 7 |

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
SELECT STRFTIME('%Y-%m', OrderDate) AS month, SUM(SUM(UnitPrice * Quantity * (1 - Discount))) OVER (ORDER BY STRFTIME('%Y-%m', OrderDate)) AS cumulative_revenue FROM Orders JOIN "Order Details" ON Orders.OrderID = "Order Details".OrderID WHERE STRFTIME('%Y', OrderDate) = '2016' GROUP BY STRFTIME('%Y-%m', OrderDate) ORDER BY month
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
| 2016-01 | 3658051.75 |
| 2016-02 | 6844956.24 |
| 2016-03 | 10507648.31 |
| 2016-04 | 13483351.58 |
| 2016-05 | 16921274.05 |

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
WITH monthly_orders AS (
    SELECT
        strftime('%Y-%m', OrderDate) AS order_month,
        COUNT(DISTINCT OrderID) AS order_count
    FROM Orders
    WHERE strftime('%Y', OrderDate) = '2016'
    GROUP BY strftime('%Y-%m', OrderDate)
)
SELECT
    m.order_month,
    m.order_count,
    COALESCE(p.order_count, 0) AS previous_month_order_count
FROM monthly_orders m
LEFT JOIN monthly_orders p
    ON m.order_month = strftime('%Y-%m', datetime(p.order_month || '-01', '+1 month'))
ORDER BY m.order_month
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
| order_month | order_count | previous_month_order_count |
| --- | --- | --- |
| 2016-01 | 113 | 0 |
| 2016-02 | 109 | 113 |
| 2016-03 | 135 | 109 |
| 2016-04 | 113 | 135 |
| 2016-05 | 111 | 113 |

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
SELECT c.CategoryName, ROUND(SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) * 100.0 / (SELECT SUM(UnitPrice * Quantity * (1 - Discount)) FROM "Order Details"), 2) AS percentage_share FROM Categories c JOIN Products p ON c.CategoryID = p.CategoryID JOIN "Order Details" od ON p.ProductID = od.ProductID GROUP BY c.CategoryID, c.CategoryName ORDER BY percentage_share DESC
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
| Confections | 14.79 |
| Meat/Poultry | 14.47 |
| Dairy Products | 12.94 |
| Condiments | 12.44 |

## Passes (showing 8 of 138)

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
SELECT COUNT(*) AS total_customers FROM Customers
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
SELECT COUNT(*) AS total_products FROM Products
```

**Gold result** (1 rows)
| product_count |
| --- |
| 77 |

**Model result** (1 rows)
| total_products |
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
SELECT COUNT(*) FROM Orders
```

**Gold result** (1 rows)
| order_count |
| --- |
| 16282 |

**Model result** (1 rows)
| COUNT(*) |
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
SELECT COUNT(*) AS CategoryCount FROM Categories
```

**Gold result** (1 rows)
| category_count |
| --- |
| 8 |

**Model result** (1 rows)
| CategoryCount |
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
