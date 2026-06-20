# Text-to-SQL Benchmark — deepseek-v4-pro on northwind

Provider `openai_compatible` · dialect `sqlite` · 1 run(s)/case

## Summary

- **Cases:** 150 · **Execution accuracy:** 94.0%
- **By difficulty:** easy 98% · medium 94% · hard 90%
- **Median latency:** 8156 ms · **Failures:** 9
- **Efficiency:** no PostgreSQL plan data (dialect without EXPLAIN accounting).

## Failures (9)

### ❌ `easy_distinct_customer_countries` — List the distinct countries that customers come from.

- **Difficulty:** easy · **Pass rate:** 0% (1 runs) · **Tags:** distinct
- **Outcome:** wrong_result — row count mismatch: expected 22, got 21
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT DISTINCT Country FROM Customers
```

**Model SQL**
```sql
SELECT DISTINCT Country FROM Customers WHERE Country IS NOT NULL;
```

**Gold result** (22 rows)
| Country |
| --- |
| Germany |
| Mexico |
| UK |
| Sweden |
| France |

**Model result** (21 rows)
| Country |
| --- |
| Germany |
| Mexico |
| UK |
| Sweden |
| France |

### ❌ `medium_orders_per_shipper` — How many orders did each shipper deliver? Show the shipper company name and order count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT sh.CompanyName, COUNT(*) AS order_count FROM Orders o JOIN Shippers sh ON o.ShipVia = sh.ShipperID GROUP BY sh.ShipperID, sh.CompanyName
```

**Model SQL**
```sql
SELECT s.CompanyName, COUNT(o.OrderID) AS OrderCount
FROM Shippers s
LEFT JOIN Orders o ON s.ShipperID = o.ShipVia AND o.ShippedDate IS NOT NULL
GROUP BY s.ShipperID, s.CompanyName
ORDER BY s.ShipperID;
```

**Gold result** (3 rows)
| CompanyName | order_count |
| --- | --- |
| Speedy Express | 5335 |
| United Package | 5486 |
| Federal Shipping | 5461 |

**Model result** (3 rows)
| CompanyName | OrderCount |
| --- | --- |
| Speedy Express | 5331 |
| United Package | 5475 |
| Federal Shipping | 5455 |

### ❌ `medium_customers_min_10_orders` — Which customers have placed at least 10 orders? Show the company name and order count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, having
- **Outcome:** wrong_result — row count mismatch: expected 93, got 92
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT c.CompanyName, COUNT(*) AS order_count FROM Customers c JOIN Orders o ON c.CustomerID = o.CustomerID GROUP BY c.CustomerID, c.CompanyName HAVING COUNT(*) >= 10
```

**Model SQL**
```sql
SELECT c.CompanyName, COUNT(o.OrderID) AS OrderCount FROM Customers c JOIN Orders o ON c.CustomerID = o.CustomerID GROUP BY c.CompanyName HAVING COUNT(o.OrderID) >= 10 ORDER BY OrderCount DESC, c.CompanyName
```

**Gold result** (93 rows)
| CompanyName | order_count |
| --- | --- |
| Alfreds Futterkiste | 163 |
| Ana Trujillo Emparedados y helados | 195 |
| Antonio Moreno Taquería | 163 |
| Around the Horn | 156 |
| Berglunds snabbköp | 178 |

**Model result** (92 rows)
| CompanyName | OrderCount |
| --- | --- |
| IT | 335 |
| B's Beverages | 210 |
| LILA-Supermercado | 203 |
| Ricardo Adocicados | 203 |
| Gourmet Lanchonetes | 202 |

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
SELECT (SUM(CASE WHEN Discontinued = 'yes' THEN 1 ELSE 0 END) * 100.0 / COUNT(*)) AS percentage_discontinued FROM Products;
```

**Gold result** (1 rows)
| discontinued_percentage |
| --- |
| 10.38961038961039 |

**Model result** (1 rows)
| percentage_discontinued |
| --- |
| 0.0 |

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
SELECT CASE WHEN UnitPrice < 20 THEN 'Low (under 20)' WHEN UnitPrice >= 20 AND UnitPrice < 50 THEN 'Mid (20-50)' WHEN UnitPrice >= 50 THEN 'High (50+)' END AS PriceBand, COUNT(*) AS NumberOfProducts FROM Products GROUP BY PriceBand;
```

**Gold result** (3 rows)
| price_band | product_count |
| --- | --- |
| high | 7 |
| low | 39 |
| mid | 31 |

**Model result** (3 rows)
| PriceBand | NumberOfProducts |
| --- | --- |
| High (50+) | 7 |
| Low (under 20) | 39 |
| Mid (20-50) | 31 |

### ❌ `medium_revenue_per_shipper` — What is the total revenue (unit price times quantity times 1 minus discount) shipped by each shipper company?

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT s.CompanyName, SUM(od.UnitPrice*od.Quantity*(1-od.Discount)) AS revenue FROM Orders o JOIN `Order Details` od ON o.OrderID=od.OrderID JOIN Shippers s ON o.ShipVia=s.ShipperID GROUP BY s.ShipperID, s.CompanyName
```

**Model SQL**
```sql
SELECT s.CompanyName, COALESCE(SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)), 0) AS TotalRevenue
FROM Shippers s
LEFT JOIN Orders o ON s.ShipperID = o.ShipVia AND o.ShippedDate IS NOT NULL
LEFT JOIN "Order Details" od ON o.OrderID = od.OrderID
GROUP BY s.ShipperID, s.CompanyName
ORDER BY s.ShipperID;
```

**Gold result** (3 rows)
| CompanyName | revenue |
| --- | --- |
| Speedy Express | 147968455.0875 |
| United Package | 150158503.524 |
| Federal Shipping | 150259674.558 |

**Model result** (3 rows)
| CompanyName | TotalRevenue |
| --- | --- |
| Speedy Express | 147965846.1925 |
| United Package | 150141535.8885 |
| Federal Shipping | 150253313.658 |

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
WITH monthly_revenue AS (
  SELECT strftime('%Y-%m', o.OrderDate) AS month,
         SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS revenue
  FROM Orders o
  JOIN "Order Details" od ON o.OrderID = od.OrderID
  WHERE strftime('%Y', o.OrderDate) = '2016'
  GROUP BY month
  ORDER BY month
)
SELECT month,
       SUM(revenue) OVER (ORDER BY month) AS cumulative_revenue
FROM monthly_revenue;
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
  SELECT CAST(strftime('%m', OrderDate) AS INTEGER) AS month, COUNT(*) AS order_count
  FROM Orders
  WHERE strftime('%Y', OrderDate) = '2016'
  GROUP BY month
)
SELECT m.month, m.order_count, COALESCE(prev.order_count, 0) AS prev_order_count
FROM monthly_orders m
LEFT JOIN monthly_orders prev ON prev.month = m.month - 1
ORDER BY m.month;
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
| month | order_count | prev_order_count |
| --- | --- | --- |
| 1 | 113 | 0 |
| 2 | 109 | 113 |
| 3 | 135 | 109 |
| 4 | 113 | 135 |
| 5 | 111 | 113 |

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
WITH yearly_revenue AS (SELECT CAST(strftime('%Y', o.OrderDate) AS INTEGER) AS year, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS total_revenue FROM "Order Details" od JOIN Orders o ON od.OrderID = o.OrderID GROUP BY year) SELECT year, total_revenue, LAG(total_revenue) OVER (ORDER BY year) AS previous_year_revenue FROM yearly_revenue ORDER BY year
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
| year | total_revenue | previous_year_revenue |
| --- | --- | --- |
| 2012 | 18823201.72 |  |
| 2013 | 38633120.01 | 18823201.72 |
| 2014 | 38870148.13 | 38633120.01 |
| 2015 | 41423456.72 | 38870148.13 |
| 2016 | 40568672.36 | 41423456.72 |

## Passes (showing 8 of 141)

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
SELECT COUNT(*) AS total_orders FROM Orders;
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
SELECT COUNT(*) FROM Suppliers
```

**Gold result** (1 rows)
| supplier_count |
| --- |
| 29 |

**Model result** (1 rows)
| COUNT(*) |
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
SELECT COUNT(*) AS category_count FROM Categories
```

**Gold result** (1 rows)
| category_count |
| --- |
| 8 |

**Model result** (1 rows)
| category_count |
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
