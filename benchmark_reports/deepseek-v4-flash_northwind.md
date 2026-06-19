# Text-to-SQL Benchmark — deepseek-v4-flash on northwind

Provider `openai_compatible` · dialect `sqlite` · 1 run(s)/case

## Summary

- **Cases:** 150 · **Execution accuracy:** 94.0%
- **By difficulty:** easy 100% · medium 98% · hard 84%
- **Median latency:** 3148 ms · **Failures:** 9
- **Efficiency:** no PostgreSQL plan data (dialect without EXPLAIN accounting).

## Failures (9)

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

### ❌ `hard_top5_customers_by_revenue` — Show the top 5 customers by total revenue, highest first, with the company name and revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by, order_by, limit
- **Outcome:** wrong_result — row 3 differs from the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT c.CompanyName, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS revenue FROM Customers c JOIN Orders o ON c.CustomerID = o.CustomerID JOIN `Order Details` od ON o.OrderID = od.OrderID GROUP BY c.CustomerID, c.CompanyName ORDER BY revenue DESC LIMIT 5
```

**Model SQL**
```sql
SELECT c.CompanyName, ROUND(SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)), 2) AS Revenue FROM Customers c INNER JOIN Orders o ON c.CustomerID = o.CustomerID INNER JOIN "Order Details" od ON o.OrderID = od.OrderID GROUP BY c.CustomerID, c.CompanyName ORDER BY Revenue DESC LIMIT 5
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
| B's Beverages | 6154115.34 |
| Hungry Coyote Import Store | 5698023.67 |
| Rancho grande | 5559110.08 |
| Gourmet Lanchonetes | 5552309.8 |
| Ana Trujillo Emparedados y helados | 5534356.65 |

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
SELECT ROUND(100.0 * SUM(CASE WHEN Discontinued = '1' THEN 1 ELSE 0 END) / COUNT(*), 2) AS percentage FROM Products;
```

**Gold result** (1 rows)
| discontinued_percentage |
| --- |
| 10.38961038961039 |

**Model result** (1 rows)
| percentage |
| --- |
| 10.39 |

### ❌ `hard_employee_manager` — For every employee who reports to someone, show the employee's first name and their manager's first name.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** self_join
- **Outcome:** no_sql — model produced no SQL
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT e.FirstName AS employee_first_name, m.FirstName AS manager_first_name FROM Employees e JOIN Employees m ON e.ReportsTo = m.EmployeeID
```

**Model SQL**
```sql
-- (model produced no SQL)
```

**Gold result** (? rows)
_(no rows)_

**Model result** (? rows)
_(no rows)_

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
SELECT CASE WHEN UnitPrice < 20 THEN 'Low' WHEN UnitPrice BETWEEN 20 AND 50 THEN 'Mid' ELSE 'High' END AS PriceBand, COUNT(*) AS ProductCount FROM Products WHERE UnitPrice IS NOT NULL GROUP BY PriceBand ORDER BY MIN(UnitPrice)
```

**Gold result** (3 rows)
| price_band | product_count |
| --- | --- |
| high | 7 |
| low | 39 |
| mid | 31 |

**Model result** (3 rows)
| PriceBand | ProductCount |
| --- | --- |
| Low | 39 |
| Mid | 31 |
| High | 7 |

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
SELECT s.ShipperID, s.CompanyName, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS TotalRevenue FROM Orders o JOIN "Order Details" od ON o.OrderID = od.OrderID JOIN Shippers s ON o.ShipVia = s.ShipperID WHERE o.ShippedDate IS NOT NULL GROUP BY s.ShipperID, s.CompanyName ORDER BY s.ShipperID;
```

**Gold result** (3 rows)
| CompanyName | revenue |
| --- | --- |
| Speedy Express | 147968455.0875 |
| United Package | 150158503.524 |
| Federal Shipping | 150259674.558 |

**Model result** (3 rows)
| ShipperID | CompanyName | TotalRevenue |
| --- | --- | --- |
| 1 | Speedy Express | 147965846.1925 |
| 2 | United Package | 150141535.8885 |
| 3 | Federal Shipping | 150253313.658 |

### ❌ `hard_top2_products_per_supplier_by_price` — For each supplier, show the 2 most expensive products (supplier id, product name, unit price).

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window
- **Outcome:** wrong_result — row count mismatch: expected 55, got 56
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
WITH ranked AS (SELECT SupplierID, ProductName, UnitPrice, ROW_NUMBER() OVER (PARTITION BY SupplierID ORDER BY UnitPrice DESC) AS rn FROM Products) SELECT SupplierID, ProductName, UnitPrice FROM ranked WHERE rn <= 2
```

**Model SQL**
```sql
SELECT s.SupplierID, p.ProductName, p.UnitPrice
FROM Suppliers s
JOIN Products p ON s.SupplierID = p.SupplierID
WHERE (
  SELECT COUNT(*) FROM Products p2
  WHERE p2.SupplierID = p.SupplierID AND p2.UnitPrice > p.UnitPrice
) < 2
ORDER BY s.SupplierID, p.UnitPrice DESC, p.ProductID;
```

**Gold result** (55 rows)
| SupplierID | ProductName | UnitPrice |
| --- | --- | --- |
| 1 | Chang | 19 |
| 1 | Chai | 18 |
| 2 | Chef Anton's Cajun Seasoning | 22 |
| 2 | Chef Anton's Gumbo Mix | 21.35 |
| 3 | Northwoods Cranberry Sauce | 40 |

**Model result** (56 rows)
| SupplierID | ProductName | UnitPrice |
| --- | --- | --- |
| 1 | Chang | 19 |
| 1 | Chai | 18 |
| 2 | Chef Anton's Cajun Seasoning | 22 |
| 2 | Chef Anton's Gumbo Mix | 21.35 |
| 3 | Northwoods Cranberry Sauce | 40 |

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
    strftime('%m', OrderDate) AS month,
    COUNT(DISTINCT OrderID) AS order_count
  FROM Orders
  WHERE strftime('%Y', OrderDate) = '2016'
  GROUP BY month
)
SELECT 
  month,
  order_count,
  LAG(order_count, 1, 0) OVER (ORDER BY month) AS prev_month_order_count
FROM monthly_orders
ORDER BY month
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
| 01 | 113 | 0 |
| 02 | 109 | 113 |
| 03 | 135 | 109 |
| 04 | 113 | 135 |
| 05 | 111 | 113 |

### ❌ `hard_employee_order_rank` — Rank employees by number of orders processed (most first). Show employee id, order count and rank.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
WITH e AS (SELECT EmployeeID, COUNT(*) AS n FROM Orders GROUP BY EmployeeID) SELECT EmployeeID, n, RANK() OVER (ORDER BY n DESC) AS rnk FROM e
```

**Model SQL**
```sql
SELECT e.EmployeeID, COUNT(o.OrderID) AS order_count, ROW_NUMBER() OVER (ORDER BY COUNT(o.OrderID) DESC, e.EmployeeID) AS rank FROM Employees e LEFT JOIN Orders o ON e.EmployeeID = o.EmployeeID GROUP BY e.EmployeeID ORDER BY order_count DESC, e.EmployeeID;
```

**Gold result** (9 rows)
| EmployeeID | n | rnk |
| --- | --- | --- |
| 4 | 1908 | 1 |
| 1 | 1846 | 2 |
| 3 | 1846 | 2 |
| 5 | 1804 | 4 |
| 8 | 1798 | 5 |

**Model result** (9 rows)
| EmployeeID | order_count | rank |
| --- | --- | --- |
| 4 | 1908 | 1 |
| 1 | 1846 | 2 |
| 3 | 1846 | 3 |
| 5 | 1804 | 4 |
| 8 | 1798 | 5 |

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
SELECT COUNT(*) FROM Suppliers;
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
SELECT COUNT(CategoryID) AS category_count FROM Categories;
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
