# Text-to-SQL Benchmark — mimo-v2.5 on northwind

Provider `openai_compatible` · dialect `sqlite` · 1 run(s)/case

## Summary

- **Cases:** 150 · **Execution accuracy:** 90.0%
- **By difficulty:** easy 96% · medium 92% · hard 82%
- **Median latency:** 3781 ms · **Failures:** 15
- **Efficiency:** no PostgreSQL plan data (dialect without EXPLAIN accounting).

## Failures (15)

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

### ❌ `easy_max_freight` — What is the highest freight cost on any order?

- **Difficulty:** easy · **Pass rate:** 0% (1 runs) · **Tags:** aggregation
- **Outcome:** pipeline_error — pipeline raised TokenError
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT MAX(Freight) AS max_freight FROM Orders
```

**Model SQL**
```sql
-- (model produced no SQL)
```

**Gold result** (? rows)
_(no rows)_

**Model result** (? rows)
_(no rows)_

### ❌ `medium_orders_per_ship_country` — How many orders were shipped to each country? Show the country and order count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT ShipCountry, COUNT(*) AS order_count FROM Orders GROUP BY ShipCountry
```

**Model SQL**
```sql
SELECT ShipCountry, COUNT(OrderID) AS order_count FROM Orders WHERE ShippedDate IS NOT NULL GROUP BY ShipCountry
```

**Gold result** (21 rows)
| ShipCountry | order_count |
| --- | --- |
| Argentina | 535 |
| Austria | 380 |
| Belgium | 338 |
| Brazil | 1683 |
| Canada | 547 |

**Model result** (21 rows)
| ShipCountry | order_count |
| --- | --- |
| Argentina | 533 |
| Austria | 378 |
| Belgium | 338 |
| Brazil | 1681 |
| Canada | 546 |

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
SELECT C.CategoryName, COUNT(P.ProductID) AS ProductCount FROM Categories C JOIN Products P ON C.CategoryID = P.CategoryID GROUP BY C.CategoryName ORDER BY ProductCount DESC LIMIT 3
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
SELECT c.CompanyName, COUNT(o.OrderID) AS order_count FROM Customers c INNER JOIN Orders o ON c.CustomerID = o.CustomerID GROUP BY c.CompanyName HAVING COUNT(o.OrderID) >= 10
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
| CompanyName | order_count |
| --- | --- |
| Alfreds Futterkiste | 163 |
| Ana Trujillo Emparedados y helados | 195 |
| Antonio Moreno Taquería | 163 |
| Around the Horn | 156 |
| B's Beverages | 210 |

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
WITH employee_avg AS (SELECT o.EmployeeID, AVG(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS avg_order_total FROM Orders o JOIN "Order Details" od ON o.OrderID = od.OrderID GROUP BY o.EmployeeID), company_avg AS (SELECT AVG(avg_order_total) AS overall_avg FROM employee_avg) SELECT ea.EmployeeID, ea.avg_order_total FROM employee_avg ea, company_avg ca WHERE ea.avg_order_total > ca.overall_avg;
```

**Gold result** (4 rows)
| EmployeeID | AvgOrderTotal |
| --- | --- |
| 5 | 28484.73342710643 |
| 6 | 28015.944446693273 |
| 7 | 27753.996257685856 |
| 9 | 27757.462308323895 |

**Model result** (5 rows)
| EmployeeID | avg_order_total |
| --- | --- |
| 3 | 739.1726073762565 |
| 4 | 736.9065162370655 |
| 6 | 742.4077135443421 |
| 7 | 737.101576654147 |
| 9 | 738.6709025722552 |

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
SELECT ROUND(COUNT(CASE WHEN ShipCountry = 'Germany' THEN 1 END) * 100.0 / COUNT(*), 2) AS percentage FROM Orders
```

**Gold result** (1 rows)
| germany_percentage |
| --- |
| 13.46886131924825 |

**Model result** (1 rows)
| percentage |
| --- |
| 13.47 |

### ❌ `hard_top5_customers_by_revenue` — Show the top 5 customers by total revenue, highest first, with the company name and revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by, order_by, limit
- **Outcome:** wrong_result — row 0 differs from the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT c.CompanyName, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS revenue FROM Customers c JOIN Orders o ON c.CustomerID = o.CustomerID JOIN `Order Details` od ON o.OrderID = od.OrderID GROUP BY c.CustomerID, c.CompanyName ORDER BY revenue DESC LIMIT 5
```

**Model SQL**
```sql
SELECT C.CompanyName, SUM(OD.UnitPrice * OD.Quantity * (1 - OD.Discount)) AS Revenue FROM Customers C JOIN Orders O ON C.CustomerID = O.CustomerID JOIN "Order Details" OD ON O.OrderID = OD.OrderID GROUP BY C.CompanyName ORDER BY Revenue DESC LIMIT 5
```

**Gold result** (5 rows)
| CompanyName | revenue |
| --- | --- |
| B's Beverages | 6154115.34 |
| Hungry Coyote Import Store | 5698023.67 |
| Rancho grande | 5559110.08 |
| Gourmet Lanchonetes | 5552309.805 |
| Ana Trujillo Emparedados y helados | 5534356.65 |

**Model result** (5 rows)
| CompanyName | Revenue |
| --- | --- |
| IT | 9745371.29 |
| B's Beverages | 6154115.34 |
| Hungry Coyote Import Store | 5698023.67 |
| Rancho grande | 5559110.08 |
| Gourmet Lanchonetes | 5552309.805 |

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
SELECT c.CategoryName, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS TotalRevenue, ROUND(SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) * 100.0 / (SELECT SUM(UnitPrice * Quantity * (1 - Discount)) FROM "Order Details"), 2) AS RevenuePercentage FROM Categories c JOIN Products p ON c.CategoryID = p.CategoryID JOIN "Order Details" od ON p.ProductID = od.ProductID GROUP BY c.CategoryID, c.CategoryName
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
| CategoryName | TotalRevenue | RevenuePercentage |
| --- | --- | --- |
| Beverages | 92163184.18 | 20.55 |
| Condiments | 55795126.785 | 12.44 |
| Confections | 66337803.065 | 14.79 |
| Dairy Products | 58018116.785 | 12.94 |
| Grains/Cereals | 28568530.3375 | 6.37 |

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
SELECT CAST(strftime('%m', OrderDate) AS INTEGER) AS month, COUNT(OrderID) AS order_count FROM Orders WHERE strftime('%Y', OrderDate) = '2016' GROUP BY strftime('%m', OrderDate) ORDER BY month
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
| month | order_count |
| --- | --- |
| 1 | 113 |
| 2 | 109 |
| 3 | 135 |
| 4 | 113 |
| 5 | 111 |

### ❌ `hard_rank_products_by_revenue` — Rank products by total revenue (highest first) and show product name, revenue and rank.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
WITH r AS (SELECT p.ProductName, SUM(od.UnitPrice*od.Quantity*(1-od.Discount)) AS revenue FROM `Order Details` od JOIN Products p ON od.ProductID=p.ProductID GROUP BY p.ProductID, p.ProductName) SELECT ProductName, revenue, RANK() OVER (ORDER BY revenue DESC) AS rnk FROM r
```

**Model SQL**
```sql
SELECT p.ProductName, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS Revenue FROM Products p JOIN `Order Details` od ON p.ProductID = od.ProductID GROUP BY p.ProductName ORDER BY Revenue DESC
```

**Gold result** (77 rows)
| ProductName | revenue | rnk |
| --- | --- | --- |
| Côte de Blaye | 53265895.235 | 1 |
| Thüringer Rostbratwurst | 24623469.232 | 2 |
| Mishi Kobe Niku | 19423037.5 | 3 |
| Sir Rodney's Marmalade | 16653807.36 | 4 |
| Carnarvon Tigers | 12604671.875 | 5 |

**Model result** (77 rows)
| ProductName | Revenue |
| --- | --- |
| Côte de Blaye | 53265895.235 |
| Thüringer Rostbratwurst | 24623469.232 |
| Mishi Kobe Niku | 19423037.5 |
| Sir Rodney's Marmalade | 16653807.36 |
| Carnarvon Tigers | 12604671.875 |

### ❌ `hard_top2_products_per_supplier_by_price` — For each supplier, show the 2 most expensive products (supplier id, product name, unit price).

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window
- **Outcome:** wrong_result — row count mismatch: expected 55, got 2
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
WITH ranked AS (SELECT SupplierID, ProductName, UnitPrice, ROW_NUMBER() OVER (PARTITION BY SupplierID ORDER BY UnitPrice DESC) AS rn FROM Products) SELECT SupplierID, ProductName, UnitPrice FROM ranked WHERE rn <= 2
```

**Model SQL**
```sql
SELECT p.SupplierID, p.ProductName, p.UnitPrice FROM Products p WHERE p.UnitPrice IS NOT NULL ORDER BY p.SupplierID, p.UnitPrice DESC LIMIT 2 OFFSET 0
```

**Gold result** (55 rows)
| SupplierID | ProductName | UnitPrice |
| --- | --- | --- |
| 1 | Chang | 19 |
| 1 | Chai | 18 |
| 2 | Chef Anton's Cajun Seasoning | 22 |
| 2 | Chef Anton's Gumbo Mix | 21.35 |
| 3 | Northwoods Cranberry Sauce | 40 |

**Model result** (2 rows)
| SupplierID | ProductName | UnitPrice |
| --- | --- | --- |
| 1 | Chang | 19 |
| 1 | Chai | 18 |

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
WITH monthly_orders AS (SELECT STRFTIME('%m', OrderDate) AS month_number, COUNT(DISTINCT OrderID) AS order_count FROM Orders WHERE STRFTIME('%Y', OrderDate) = '2016' GROUP BY STRFTIME('%m', OrderDate)) SELECT a.month_number, a.order_count, COALESCE(b.order_count, 0) AS previous_month_order_count FROM monthly_orders a LEFT JOIN monthly_orders b ON a.month_number = (SELECT CASE WHEN CAST(a.month_number AS INTEGER) = 1 THEN '12' ELSE PRINTF('%02d', CAST(a.month_number AS INTEGER) - 1) END) ORDER BY a.month_number;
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
| month_number | order_count | previous_month_order_count |
| --- | --- | --- |
| 01 | 113 | 0 |
| 02 | 109 | 0 |
| 03 | 135 | 0 |
| 04 | 113 | 0 |
| 05 | 111 | 0 |

### ❌ `hard_largest_order_value_per_employee` — For each employee, what is their single largest order value? Show employee id and that maximum order total.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, join, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
WITH ot AS (SELECT o.EmployeeID, o.OrderID, SUM(od.UnitPrice*od.Quantity*(1-od.Discount)) AS total FROM Orders o JOIN `Order Details` od ON o.OrderID=od.OrderID GROUP BY o.EmployeeID, o.OrderID) SELECT EmployeeID, MAX(total) AS max_order FROM ot GROUP BY EmployeeID
```

**Model SQL**
```sql
SELECT o.EmployeeID, MAX(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS MaxOrderTotal FROM Orders o JOIN "Order Details" od ON o.OrderID = od.OrderID GROUP BY o.EmployeeID
```

**Gold result** (9 rows)
| EmployeeID | max_order |
| --- | --- |
| 1 | 69353.99 |
| 2 | 67577.08 |
| 3 | 69796.71 |
| 4 | 67481.87 |
| 5 | 73431.42 |

**Model result** (9 rows)
| EmployeeID | MaxOrderTotal |
| --- | --- |
| 1 | 15810.0 |
| 2 | 15019.5 |
| 3 | 13175.0 |
| 4 | 13175.0 |
| 5 | 13175.0 |

### ❌ `hard_pct_revenue_per_category` — For each category, show its name and its percentage share of total revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join
- **Outcome:** exec_error — generated SQL failed: Read-only SQL execution failed: OperationalError
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
WITH c AS (SELECT cat.CategoryName, SUM(od.UnitPrice*od.Quantity*(1-od.Discount)) AS rev FROM `Order Details` od JOIN Products p ON od.ProductID=p.ProductID JOIN Categories cat ON p.CategoryID=cat.CategoryID GROUP BY cat.CategoryID, cat.CategoryName) SELECT CategoryName, 100.0*rev/SUM(rev) OVER () AS pct FROM c
```

**Model SQL**
```sql
SELECT CategoryName, (SUM(UnitPrice * Quantity * (1 - Discount)) * 100.0 / (SELECT SUM(UnitPrice * Quantity * (1 - Discount)) FROM `Order Details`)) AS PercentageShare FROM Categories JOIN Products ON Categories.CategoryID = Products.CategoryID JOIN `Order Details` ON Products.ProductID = `Order Details`.ProductID GROUP BY CategoryName
```

**Gold result** (? rows)
_(no rows)_

**Model result** (? rows)
_(no rows)_

## Passes (showing 8 of 135)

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
SELECT COUNT(ProductID) AS TotalProducts FROM Products
```

**Gold result** (1 rows)
| product_count |
| --- |
| 77 |

**Model result** (1 rows)
| TotalProducts |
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
SELECT COUNT(*) AS EmployeeCount FROM Employees
```

**Gold result** (1 rows)
| employee_count |
| --- |
| 9 |

**Model result** (1 rows)
| EmployeeCount |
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
SELECT COUNT(*) AS TotalShippers FROM Shippers
```

**Gold result** (1 rows)
| shipper_count |
| --- |
| 3 |

**Model result** (1 rows)
| TotalShippers |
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
SELECT COUNT(*) FROM Products WHERE Discontinued = '1'
```

**Gold result** (1 rows)
| discontinued_count |
| --- |
| 8 |

**Model result** (1 rows)
| COUNT(*) |
| --- |
| 8 |
