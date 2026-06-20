# Text-to-SQL Benchmark — mimo-v2.5-pro on northwind

Provider `openai_compatible` · dialect `sqlite` · 1 run(s)/case

## Summary

- **Cases:** 150 · **Execution accuracy:** 94.0%
- **By difficulty:** easy 98% · medium 96% · hard 88%
- **Median latency:** 4343 ms · **Failures:** 9
- **Efficiency:** no PostgreSQL plan data (dialect without EXPLAIN accounting).

## Failures (9)

### ❌ `easy_distinct_customer_cities` — List the distinct cities where customers are located.

- **Difficulty:** easy · **Pass rate:** 0% (1 runs) · **Tags:** distinct
- **Outcome:** wrong_result — row count mismatch: expected 70, got 69
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT DISTINCT City FROM Customers
```

**Model SQL**
```sql
SELECT DISTINCT City FROM Customers WHERE City IS NOT NULL
```

**Gold result** (70 rows)
| City |
| --- |
| Berlin |
| México D.F. |
| London |
| Luleå |
| Mannheim |

**Model result** (69 rows)
| City |
| --- |
| Berlin |
| México D.F. |
| London |
| Luleå |
| Mannheim |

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
SELECT c.CompanyName, COUNT(DISTINCT o.OrderID) AS OrderCount FROM Customers c JOIN Orders o ON c.CustomerID = o.CustomerID GROUP BY c.CompanyName ORDER BY OrderCount DESC LIMIT 5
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
| CompanyName | OrderCount |
| --- | --- |
| IT | 335 |
| B's Beverages | 210 |
| Ricardo Adocicados | 203 |
| LILA-Supermercado | 203 |
| Gourmet Lanchonetes | 202 |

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
SELECT c.CompanyName, COUNT(DISTINCT o.OrderID) AS OrderCount FROM Customers c INNER JOIN Orders o ON c.CustomerID = o.CustomerID GROUP BY c.CompanyName HAVING COUNT(DISTINCT o.OrderID) >= 10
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
| Alfreds Futterkiste | 163 |
| Ana Trujillo Emparedados y helados | 195 |
| Antonio Moreno Taquería | 163 |
| Around the Horn | 156 |
| B's Beverages | 210 |

### ❌ `hard_employees_above_company_average` — Which employees have an average order total higher than the company-wide average order total? Show the employee id and their average order total.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, join, aggregation, subquery
- **Outcome:** wrong_result — row count mismatch: expected 4, got 0
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
WITH OrderTotals AS (SELECT o.OrderID, o.EmployeeID, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS OrderTotal FROM Orders o JOIN `Order Details` od ON o.OrderID = od.OrderID GROUP BY o.OrderID, o.EmployeeID), EmployeeAvg AS (SELECT EmployeeID, AVG(OrderTotal) AS AvgOrderTotal FROM OrderTotals GROUP BY EmployeeID), CompanyAvg AS (SELECT AVG(OrderTotal) AS CompanyAvgOrderTotal FROM OrderTotals) SELECT ea.EmployeeID, ea.AvgOrderTotal FROM EmployeeAvg ea CROSS JOIN CompanyAvg ca WHERE ea.AvgOrderTotal > ca.CompanyAvgOrderTotal
```

**Model SQL**
```sql
WITH employee_totals AS (
  SELECT o.EmployeeID, AVG(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS avg_order_total
  FROM Orders o
  JOIN "Order Details" od ON o.OrderID = od.OrderID
  GROUP BY o.EmployeeID
),
company_avg AS (
  SELECT AVG(total) AS avg_company_total
  FROM (
    SELECT o.OrderID, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS total
    FROM Orders o
    JOIN "Order Details" od ON o.OrderID = od.OrderID
    GROUP BY o.OrderID
  )
)
SELECT et.EmployeeID, et.avg_order_total
FROM employee_totals et, company_avg ca
WHERE et.avg_order_total > ca.avg_company_total;
```

**Gold result** (4 rows)
| EmployeeID | AvgOrderTotal |
| --- | --- |
| 5 | 28484.73342710643 |
| 6 | 28015.944446693273 |
| 7 | 27753.996257685856 |
| 9 | 27757.462308323895 |

**Model result** (0 rows)
_(no rows)_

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
SELECT c.CompanyName, COUNT(DISTINCT o.OrderID) AS OrderCount FROM Customers c INNER JOIN Orders o ON c.CustomerID = o.CustomerID GROUP BY c.CompanyName ORDER BY OrderCount DESC LIMIT 1
```

**Gold result** (1 rows)
| CompanyName | order_count |
| --- | --- |
| B's Beverages | 210 |

**Model result** (1 rows)
| CompanyName | OrderCount |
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
SELECT ROUND(CAST(SUM(CASE WHEN ShipCountry = 'Germany' THEN 1 ELSE 0 END) AS REAL) * 100 / COUNT(*), 2) AS percentage FROM Orders
```

**Gold result** (1 rows)
| germany_percentage |
| --- |
| 13.46886131924825 |

**Model result** (1 rows)
| percentage |
| --- |
| 13.47 |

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
WITH monthly_revenue AS (SELECT CAST(strftime('%m', o.OrderDate) AS INTEGER) AS month, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS revenue FROM Orders o JOIN "Order Details" od ON o.OrderID = od.OrderID WHERE CAST(strftime('%Y', o.OrderDate) AS INTEGER) = 2016 GROUP BY CAST(strftime('%m', o.OrderDate) AS INTEGER)) SELECT month, SUM(revenue) OVER (ORDER BY month) AS cumulative_revenue FROM monthly_revenue ORDER BY month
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
SELECT e.EmployeeID, MAX(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS max_order_value FROM Employees e JOIN Orders o ON e.EmployeeID = o.EmployeeID JOIN [Order Details] od ON o.OrderID = od.OrderID GROUP BY e.EmployeeID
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
| EmployeeID | max_order_value |
| --- | --- |
| 1 | 15810.0 |
| 2 | 15019.5 |
| 3 | 13175.0 |
| 4 | 13175.0 |
| 5 | 13175.0 |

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
SELECT c.CategoryName, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS category_revenue, ROUND(SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) * 100.0 / (SELECT SUM(UnitPrice * Quantity * (1 - Discount)) FROM "Order Details"), 2) AS revenue_percentage FROM Categories c JOIN Products p ON c.CategoryID = p.CategoryID JOIN "Order Details" od ON p.ProductID = od.ProductID GROUP BY c.CategoryID, c.CategoryName ORDER BY revenue_percentage DESC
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
| CategoryName | category_revenue | revenue_percentage |
| --- | --- | --- |
| Beverages | 92163184.18 | 20.55 |
| Confections | 66337803.065 | 14.79 |
| Meat/Poultry | 64881147.9695 | 14.47 |
| Dairy Products | 58018116.785 | 12.94 |
| Condiments | 55795126.785 | 12.44 |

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
SELECT COUNT(DISTINCT CustomerID) FROM Customers
```

**Gold result** (1 rows)
| customer_count |
| --- |
| 93 |

**Model result** (1 rows)
| COUNT(DISTINCT CustomerID) |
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
SELECT COUNT(*) AS employee_count FROM Employees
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
SELECT COUNT(DISTINCT CategoryID) FROM Categories
```

**Gold result** (1 rows)
| category_count |
| --- |
| 8 |

**Model result** (1 rows)
| COUNT(DISTINCT CategoryID) |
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
