# Text-to-SQL Benchmark — mimo-v2.5 on northwind

Provider `openai_compatible` · dialect `sqlite` · 1 run(s)/case

## Summary

- **Cases:** 150 · **Execution accuracy:** 90.7%
- **By difficulty:** easy 96% · medium 94% · hard 82%
- **Median latency:** 3481 ms · **Failures:** 14
- **Efficiency:** no PostgreSQL plan data (dialect without EXPLAIN accounting).

## Failures (14)

### ❌ `easy_count_discontinued` — How many products are discontinued?

- **Difficulty:** easy · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, filter
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT COUNT(*) AS discontinued_count FROM Products WHERE Discontinued = 1
```

**Model SQL**
```sql
SELECT COUNT(*) FROM Products WHERE Discontinued = 'Yes'
```

**Gold result** (1 rows)
| discontinued_count |
| --- |
| 8 |

**Model result** (1 rows)
| COUNT(*) |
| --- |
| 0 |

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
SELECT DISTINCT Country FROM Customers WHERE Country IS NOT NULL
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
SELECT c.CategoryName, COUNT(p.ProductID) AS ProductCount FROM Categories c LEFT JOIN Products p ON c.CategoryID = p.CategoryID GROUP BY c.CategoryName ORDER BY ProductCount DESC LIMIT 3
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

### ❌ `hard_employees_above_company_average` — Which employees have an average order total higher than the company-wide average order total? Show the employee id and their average order total.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, join, aggregation, subquery
- **Outcome:** wrong_result — row count mismatch: expected 4, got 5
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
WITH OrderTotals AS (SELECT o.OrderID, o.EmployeeID, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS OrderTotal FROM Orders o JOIN `Order Details` od ON o.OrderID = od.OrderID GROUP BY o.OrderID, o.EmployeeID), EmployeeAvg AS (SELECT EmployeeID, AVG(OrderTotal) AS AvgOrderTotal FROM OrderTotals GROUP BY EmployeeID), CompanyAvg AS (SELECT AVG(OrderTotal) AS CompanyAvgOrderTotal FROM OrderTotals) SELECT ea.EmployeeID, ea.AvgOrderTotal FROM EmployeeAvg ea CROSS JOIN CompanyAvg ca WHERE ea.AvgOrderTotal > ca.CompanyAvgOrderTotal
```

**Model SQL**
```sql
WITH EmployeeOrderTotals AS (SELECT o.EmployeeID, AVG(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS AvgOrderTotal FROM Orders o JOIN "Order Details" od ON o.OrderID = od.OrderID GROUP BY o.EmployeeID), CompanyAverage AS (SELECT AVG(AvgOrderTotal) AS CompanyAvg FROM EmployeeOrderTotals) SELECT e.EmployeeID, eot.AvgOrderTotal FROM Employees e JOIN EmployeeOrderTotals eot ON e.EmployeeID = eot.EmployeeID JOIN CompanyAverage ca ON eot.AvgOrderTotal > ca.CompanyAvg
```

**Gold result** (4 rows)
| EmployeeID | AvgOrderTotal |
| --- | --- |
| 5 | 28484.73342710643 |
| 6 | 28015.944446693273 |
| 7 | 27753.996257685856 |
| 9 | 27757.462308323895 |

**Model result** (5 rows)
| EmployeeID | AvgOrderTotal |
| --- | --- |
| 3 | 739.1726073762565 |
| 4 | 736.9065162370655 |
| 6 | 742.4077135443421 |
| 7 | 737.101576654147 |
| 9 | 738.6709025722552 |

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
SELECT T1.CompanyName, COUNT(T2.OrderID) AS OrderCount FROM Customers AS T1 JOIN Orders AS T2 ON T1.CustomerID = T2.CustomerID GROUP BY T1.CompanyName ORDER BY OrderCount DESC LIMIT 1
```

**Gold result** (1 rows)
| CompanyName | order_count |
| --- | --- |
| B's Beverages | 210 |

**Model result** (1 rows)
| CompanyName | OrderCount |
| --- | --- |
| IT | 335 |

### ❌ `hard_suppliers_no_discontinued` — Which suppliers supply no discontinued products at all? Show the supplier company name.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** anti_join, correlated_subquery
- **Outcome:** wrong_result — row count mismatch: expected 22, got 29
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT s.CompanyName FROM Suppliers s WHERE NOT EXISTS (SELECT 1 FROM Products p WHERE p.SupplierID=s.SupplierID AND p.Discontinued=1)
```

**Model SQL**
```sql
SELECT s.CompanyName FROM Suppliers s WHERE NOT EXISTS (SELECT 1 FROM Products p WHERE p.SupplierID = s.SupplierID AND p.Discontinued = 'True')
```

**Gold result** (22 rows)
| CompanyName |
| --- |
| Exotic Liquids |
| Grandma Kelly's Homestead |
| Cooperativa de Quesos 'Las Cabras' |
| Mayumi's |
| Specialty Biscuits, Ltd. |

**Model result** (29 rows)
| CompanyName |
| --- |
| Exotic Liquids |
| New Orleans Cajun Delights |
| Grandma Kelly's Homestead |
| Tokyo Traders |
| Cooperativa de Quesos 'Las Cabras' |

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
SELECT CAST(strftime('%m', OrderDate) AS INTEGER) AS Month, COUNT(OrderID) AS OrderCount FROM Orders WHERE strftime('%Y', OrderDate) = (SELECT strftime('%Y', MAX(OrderDate)) FROM Orders) GROUP BY Month ORDER BY Month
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
| Month | OrderCount |
| --- | --- |
| 1 | 109 |
| 2 | 100 |
| 3 | 130 |
| 4 | 124 |
| 5 | 125 |

### ❌ `hard_avg_order_value_per_customer` — What is the average order value for each customer? Show the company name and average order value.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, join, aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 93, got 92
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
WITH OrderValues AS (SELECT o.CustomerID, o.OrderID, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS order_value FROM Orders o JOIN `Order Details` od ON o.OrderID = od.OrderID GROUP BY o.OrderID, o.CustomerID) SELECT c.CompanyName, AVG(order_value) AS avg_order_value FROM OrderValues ov JOIN Customers c ON ov.CustomerID = c.CustomerID GROUP BY c.CustomerID, c.CompanyName
```

**Model SQL**
```sql
SELECT c.CompanyName, AVG(order_total) AS average_order_value FROM Customers c JOIN (SELECT o.CustomerID, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS order_total FROM Orders o JOIN `Order Details` od ON o.OrderID = od.OrderID GROUP BY o.OrderID) AS order_totals ON c.CustomerID = order_totals.CustomerID GROUP BY c.CompanyName
```

**Gold result** (93 rows)
| CompanyName | avg_order_value |
| --- | --- |
| Alfreds Futterkiste | 24328.00582822086 |
| Ana Trujillo Emparedados y helados | 28381.316153846157 |
| Antonio Moreno Taquería | 26452.60145705521 |
| Around the Horn | 27255.266794871797 |
| Berglunds snabbköp | 27153.924311797753 |

**Model result** (92 rows)
| CompanyName | average_order_value |
| --- | --- |
| Alfreds Futterkiste | 24328.00582822086 |
| Ana Trujillo Emparedados y helados | 28381.316153846157 |
| Antonio Moreno Taquería | 26452.60145705521 |
| Around the Horn | 27255.266794871797 |
| B's Beverages | 29305.311142857143 |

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
SELECT T3.CompanyName, SUM(T1.UnitPrice * T1.Quantity * (1 - T1.Discount)) AS TotalRevenue FROM `Order Details` AS T1 INNER JOIN Orders AS T2 ON T1.OrderID = T2.OrderID INNER JOIN Shippers AS T3 ON T2.ShipVia = T3.ShipperID WHERE T2.ShippedDate IS NOT NULL GROUP BY T3.CompanyName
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
| Federal Shipping | 150253313.658 |
| Speedy Express | 147965846.1925 |
| United Package | 150141535.8885 |

### ❌ `medium_orders_per_month_2016` — How many orders were placed in each month of 2016? Show the month and the count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** date, group_by, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT strftime('%m', OrderDate) AS month, COUNT(*) AS n FROM Orders WHERE strftime('%Y', OrderDate)='2016' GROUP BY month
```

**Model SQL**
```sql
SELECT strftime('%Y-%m', OrderDate) AS Month, COUNT(*) AS OrderCount FROM Orders WHERE strftime('%Y', OrderDate) = '2016' GROUP BY Month ORDER BY Month
```

**Gold result** (12 rows)
| month | n |
| --- | --- |
| 01 | 113 |
| 02 | 109 |
| 03 | 135 |
| 04 | 113 |
| 05 | 111 |

**Model result** (12 rows)
| Month | OrderCount |
| --- | --- |
| 2016-01 | 113 |
| 2016-02 | 109 |
| 2016-03 | 135 |
| 2016-04 | 113 |
| 2016-05 | 111 |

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
WITH MonthlyRevenue AS (SELECT strftime('%Y-%m', o.OrderDate) AS month, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS revenue FROM Orders o JOIN "Order Details" od ON o.OrderID = od.OrderID WHERE strftime('%Y', o.OrderDate) = '2016' GROUP BY strftime('%Y-%m', o.OrderDate)) SELECT month, SUM(revenue) OVER (ORDER BY month) AS cumulative_revenue FROM MonthlyRevenue ORDER BY month;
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
WITH MonthlyOrders AS (SELECT STRFTIME('%m', OrderDate) AS month, COUNT(OrderID) AS order_count FROM Orders WHERE STRFTIME('%Y', OrderDate) = '2016' GROUP BY STRFTIME('%m', OrderDate)), AllMonths AS (SELECT '01' AS month UNION SELECT '02' UNION SELECT '03' UNION SELECT '04' UNION SELECT '05' UNION SELECT '06' UNION SELECT '07' UNION SELECT '08' UNION SELECT '09' UNION SELECT '10' UNION SELECT '11' UNION SELECT '12') SELECT a.month, COALESCE(m.order_count, 0) AS order_count, (SELECT COALESCE(m2.order_count, 0) FROM MonthlyOrders m2 WHERE m2.month = (CASE WHEN a.month = '01' THEN '12' ELSE PRINTF('%02d', CAST(a.month AS INTEGER) - 1) END)) AS previous_month_order_count FROM AllMonths a LEFT JOIN MonthlyOrders m ON a.month = m.month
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
| month | order_count | previous_month_order_count |
| --- | --- | --- |
| 01 | 113 | 142 |
| 02 | 109 | 113 |
| 03 | 135 | 109 |
| 04 | 113 | 135 |
| 05 | 111 | 113 |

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
SELECT y.year, y.total_revenue, p.total_revenue AS previous_year_total_revenue FROM (SELECT strftime('%Y', o.OrderDate) AS year, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS total_revenue FROM Orders o JOIN `Order Details` od ON o.OrderID = od.OrderID GROUP BY year) y LEFT JOIN (SELECT strftime('%Y', o.OrderDate) AS year, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS total_revenue FROM Orders o JOIN `Order Details` od ON o.OrderID = od.OrderID GROUP BY year) p ON y.year = CAST(p.year AS INTEGER) + 1 ORDER BY y.year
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
| year | total_revenue | previous_year_total_revenue |
| --- | --- | --- |
| 2012 | 18823201.72 |  |
| 2013 | 38633120.01 |  |
| 2014 | 38870148.13 |  |
| 2015 | 41423456.72 |  |
| 2016 | 40568672.36 |  |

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
WITH CategoryRevenue AS (SELECT c.CategoryName, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS category_revenue FROM Categories c JOIN Products p ON c.CategoryID = p.CategoryID JOIN "Order Details" od ON p.ProductID = od.ProductID GROUP BY c.CategoryID, c.CategoryName), TotalRevenue AS (SELECT SUM(category_revenue) AS total_revenue FROM CategoryRevenue) SELECT cr.CategoryName, ROUND((cr.category_revenue / tr.total_revenue) * 100, 2) AS percentage_share FROM CategoryRevenue cr, TotalRevenue tr ORDER BY percentage_share DESC;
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

## Passes (showing 8 of 136)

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
SELECT COUNT(ProductID) AS total_products FROM Products;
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
SELECT COUNT(EmployeeID) FROM Employees
```

**Gold result** (1 rows)
| employee_count |
| --- |
| 9 |

**Model result** (1 rows)
| COUNT(EmployeeID) |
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
SELECT COUNT(OrderID) AS TotalOrders FROM Orders
```

**Gold result** (1 rows)
| order_count |
| --- |
| 16282 |

**Model result** (1 rows)
| TotalOrders |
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
