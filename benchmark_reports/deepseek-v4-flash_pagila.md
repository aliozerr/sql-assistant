# Text-to-SQL Benchmark — deepseek-v4-flash on pagila

Provider `openai_compatible` · dialect `postgres` · 1 run(s)/case

## Summary

- **Cases:** 150 · **Execution accuracy:** 70.0%
- **By difficulty:** easy 94% · medium 64% · hard 52%
- **Median latency:** 4483 ms · **Failures:** 45
- **Efficiency:** median model/gold execution-time ratio 1.00× over 149 profiled case(s) (1.0× = as fast as the hand-written SQL).

## Failures (45)

### ❌ `easy_total_payment_amount` — What is the total of all payment amounts?

- **Difficulty:** easy · **Pass rate:** 0% (1 runs) · **Tags:** aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 8.8ms · cost 804 · 1.9MB I/O  **vs**  4.3ms · cost 402 · 968KB I/O

**Gold SQL**
```sql
SELECT SUM(amount) AS total_amount FROM payment
```

**Model SQL**
```sql
SELECT SUM(amount) AS total_amount FROM (SELECT amount FROM payment UNION ALL SELECT amount FROM payment_p2022_01 UNION ALL SELECT amount FROM payment_p2022_02 UNION ALL SELECT amount FROM payment_p2022_03 UNION ALL SELECT amount FROM payment_p2022_04 UNION ALL SELECT amount FROM payment_p2022_05 UNION ALL SELECT amount FROM payment_p2022_06 UNION ALL SELECT amount FROM payment_p2022_07) AS all_payments;
```

**Gold result** (1 rows)
| total_amount |
| --- |
| 67416.51 |

**Model result** (1 rows)
| total_amount |
| --- |
| 134833.02 |

### ❌ `easy_active_customers` — List the first and last names of active customers.

- **Difficulty:** easy · **Pass rate:** 0% (1 runs) · **Tags:** filter
- **Outcome:** wrong_result — row count mismatch: expected 584, got 599
- **Efficiency (model vs gold):** 0.1ms · cost 15 · 72KB I/O  **vs**  0.2ms · cost 16 · 72KB I/O

**Gold SQL**
```sql
SELECT first_name, last_name FROM customer WHERE active = 1
```

**Model SQL**
```sql
SELECT first_name, last_name FROM customer WHERE activebool = true;
```

**Gold result** (584 rows)
| first_name | last_name |
| --- | --- |
| MARY | SMITH |
| PATRICIA | JOHNSON |
| LINDA | WILLIAMS |
| BARBARA | JONES |
| ELIZABETH | BROWN |

**Model result** (599 rows)
| first_name | last_name |
| --- | --- |
| MARY | SMITH |
| PATRICIA | JOHNSON |
| LINDA | WILLIAMS |
| BARBARA | JONES |
| ELIZABETH | BROWN |

### ❌ `easy_payments_amount_zero_count` — How many payments have an amount of 0?

- **Difficulty:** easy · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, filter
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 2.9ms · cost 644 · 1.9MB I/O  **vs**  1.6ms · cost 322 · 968KB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS count FROM payment WHERE amount = 0
```

**Model SQL**
```sql
SELECT COUNT(*) AS payment_count FROM (SELECT amount FROM payment WHERE amount = 0 UNION ALL SELECT amount FROM payment_p2022_01 WHERE amount = 0 UNION ALL SELECT amount FROM payment_p2022_02 WHERE amount = 0 UNION ALL SELECT amount FROM payment_p2022_03 WHERE amount = 0 UNION ALL SELECT amount FROM payment_p2022_04 WHERE amount = 0 UNION ALL SELECT amount FROM payment_p2022_05 WHERE amount = 0 UNION ALL SELECT amount FROM payment_p2022_06 WHERE amount = 0 UNION ALL SELECT amount FROM payment_p2022_07 WHERE amount = 0) AS all_payments;
```

**Gold result** (1 rows)
| count |
| --- |
| 24 |

**Model result** (1 rows)
| payment_count |
| --- |
| 48 |

### ❌ `medium_total_paid_per_customer` — What is the total amount paid by each customer? Show the customer id and total.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 15.5ms · cost 1028 · 2.0MB I/O · 297KB mem  **vs**  6.6ms · cost 444 · 968KB I/O · 313KB mem

**Gold SQL**
```sql
SELECT customer_id, SUM(amount) AS total FROM payment GROUP BY customer_id
```

**Model SQL**
```sql
SELECT c.customer_id, COALESCE(SUM(p.amount), 0) AS total_amount FROM customer c LEFT JOIN (SELECT customer_id, amount FROM payment UNION ALL SELECT customer_id, amount FROM payment_p2022_01 UNION ALL SELECT customer_id, amount FROM payment_p2022_02 UNION ALL SELECT customer_id, amount FROM payment_p2022_03 UNION ALL SELECT customer_id, amount FROM payment_p2022_04 UNION ALL SELECT customer_id, amount FROM payment_p2022_05 UNION ALL SELECT customer_id, amount FROM payment_p2022_06 UNION ALL SELECT customer_id, amount FROM payment_p2022_07) p ON c.customer_id = p.customer_id GROUP BY c.customer_id ORDER BY c.customer_id;
```

**Gold result** (599 rows)
| customer_id | total |
| --- | --- |
| 184 | 90.77 |
| 87 | 145.70 |
| 477 | 109.78 |
| 273 | 157.65 |
| 550 | 159.68 |

**Model result** (599 rows)
| customer_id | total_amount |
| --- | --- |
| 1 | 237.36 |
| 2 | 257.46 |
| 3 | 271.48 |
| 4 | 163.56 |
| 5 | 289.24 |

### ❌ `medium_top5_customers_by_spend` — Show the top 5 customers by total amount paid, highest first, with their first name, last name and total.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — row 0 differs from the expected result
- **Efficiency (model vs gold):** 12.3ms · cost 1009 · 2.0MB I/O · 297KB mem  **vs**  7.2ms · cost 524 · 1.0MB I/O · 297KB mem

**Gold SQL**
```sql
SELECT c.first_name, c.last_name, SUM(p.amount) AS total FROM customer c JOIN payment p ON c.customer_id = p.customer_id GROUP BY c.customer_id, c.first_name, c.last_name ORDER BY total DESC LIMIT 5
```

**Model SQL**
```sql
WITH all_payments AS (
    SELECT customer_id, amount FROM payment
    UNION ALL SELECT customer_id, amount FROM payment_p2022_01
    UNION ALL SELECT customer_id, amount FROM payment_p2022_02
    UNION ALL SELECT customer_id, amount FROM payment_p2022_03
    UNION ALL SELECT customer_id, amount FROM payment_p2022_04
    UNION ALL SELECT customer_id, amount FROM payment_p2022_05
    UNION ALL SELECT customer_id, amount FROM payment_p2022_06
    UNION ALL SELECT customer_id, amount FROM payment_p2022_07
)
SELECT c.first_name, c.last_name, SUM(p.amount) AS total
FROM customer c
JOIN all_payments p ON c.customer_id = p.customer_id
GROUP BY c.customer_id, c.first_name, c.last_name
ORDER BY total DESC
LIMIT 5;
```

**Gold result** (5 rows)
| first_name | last_name | total |
| --- | --- | --- |
| KARL | SEAL | 221.55 |
| ELEANOR | HUNT | 216.54 |
| CLARA | SHAW | 195.58 |
| RHONDA | KENNEDY | 194.61 |
| MARION | SNYDER | 194.61 |

**Model result** (5 rows)
| first_name | last_name | total |
| --- | --- | --- |
| KARL | SEAL | 443.10 |
| ELEANOR | HUNT | 433.08 |
| CLARA | SHAW | 391.16 |
| RHONDA | KENNEDY | 389.22 |
| MARION | SNYDER | 389.22 |

### ❌ `medium_revenue_per_category` — What is the total payment revenue per film category? Show the category name and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 21.6ms · cost 3111 · 3.9MB I/O · 755KB mem  **vs**  13.7ms · cost 1882 · 2.5MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT cat.name, SUM(p.amount) AS revenue FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film_category fc ON i.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id GROUP BY cat.category_id, cat.name
```

**Model SQL**
```sql
SELECT c.name, COALESCE(SUM(p.amount), 0) AS revenue FROM category c LEFT JOIN film_category fc ON c.category_id = fc.category_id LEFT JOIN film f ON fc.film_id = f.film_id LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id LEFT JOIN (SELECT rental_id, amount FROM payment UNION ALL SELECT rental_id, amount FROM payment_p2022_01 UNION ALL SELECT rental_id, amount FROM payment_p2022_02 UNION ALL SELECT rental_id, amount FROM payment_p2022_03 UNION ALL SELECT rental_id, amount FROM payment_p2022_04 UNION ALL SELECT rental_id, amount FROM payment_p2022_05 UNION ALL SELECT rental_id, amount FROM payment_p2022_06 UNION ALL SELECT rental_id, amount FROM payment_p2022_07) p ON r.rental_id = p.rental_id GROUP BY c.category_id, c.name ORDER BY revenue DESC;
```

**Gold result** (16 rows)
| name | revenue |
| --- | --- |
| Games | 9848.23 |
| New | 9915.24 |
| Animation | 10369.55 |
| Children | 10437.05 |
| Music | 10188.81 |

**Model result** (16 rows)
| name | revenue |
| --- | --- |
| Foreign | 21015.34 |
| Children | 20874.10 |
| Animation | 20739.10 |
| Documentary | 20614.58 |
| Action | 20579.20 |

### ❌ `medium_rentals_per_store` — How many rentals came from each store? Show the store id and rental count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 2, got 500
- **Efficiency (model vs gold):** 8.0ms · cost 652 · 1.4MB I/O · 243KB mem  **vs**  6.1ms · cost 566 · 1.4MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT i.store_id, COUNT(*) AS rental_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id GROUP BY i.store_id
```

**Model SQL**
```sql
SELECT s.store_id, COUNT(r.rental_id) AS rental_count FROM store s LEFT JOIN inventory i ON s.store_id = i.store_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY s.store_id ORDER BY s.store_id;
```

**Gold result** (2 rows)
| store_id | rental_count |
| --- | --- |
| 1 | 7923 |
| 2 | 8121 |

**Model result** (500 rows)
| store_id | rental_count |
| --- | --- |
| 0 | 0 |
| 1 | 7923 |
| 2 | 8121 |
| 3 | 0 |
| 4 | 0 |

### ❌ `medium_top10_films_by_rentals` — Show the 10 most rented films, highest first, with the title and rental count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — row 2 differs from the expected result
- **Efficiency (model vs gold):** 11.9ms · cost 1887 · 1.9MB I/O · 1051KB mem  **vs**  8.4ms · cost 726 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rental_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.film_id, f.title ORDER BY rental_count DESC LIMIT 10
```

**Model SQL**
```sql
SELECT f.title, COUNT(DISTINCT r.rental_id) AS rental_count FROM film f INNER JOIN inventory i ON f.film_id = i.film_id INNER JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY f.film_id, f.title ORDER BY rental_count DESC LIMIT 10;
```

**Gold result** (10 rows)
| title | rental_count |
| --- | --- |
| BUCKET BROTHERHOOD | 34 |
| ROCKETEER MOTHER | 33 |
| FORWARD TEMPLE | 32 |
| JUGGLER HARDLY | 32 |
| RIDGEMONT SUBMARINE | 32 |

**Model result** (10 rows)
| title | rental_count |
| --- | --- |
| BUCKET BROTHERHOOD | 34 |
| ROCKETEER MOTHER | 33 |
| RIDGEMONT SUBMARINE | 32 |
| JUGGLER HARDLY | 32 |
| SCALAWAG DUCK | 32 |

### ❌ `medium_customers_per_country` — How many customers are in each country? Show the country and customer count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 108, got 109
- **Efficiency (model vs gold):** 1.6ms · cost 71 · 184KB I/O · 32KB mem  **vs**  1.5ms · cost 67 · 184KB I/O · 32KB mem

**Gold SQL**
```sql
SELECT co.country, COUNT(*) AS customer_count FROM customer cu JOIN address a ON cu.address_id = a.address_id JOIN city ci ON a.city_id = ci.city_id JOIN country co ON ci.country_id = co.country_id GROUP BY co.country_id, co.country
```

**Model SQL**
```sql
SELECT country.country, COUNT(customer.customer_id) AS customer_count FROM country LEFT JOIN city ON country.country_id = city.country_id LEFT JOIN address ON city.city_id = address.city_id LEFT JOIN customer ON address.address_id = customer.address_id GROUP BY country.country ORDER BY country.country;
```

**Gold result** (108 rows)
| country | customer_count |
| --- | --- |
| Liechtenstein | 1 |
| Dominican Republic | 3 |
| China | 53 |
| Lithuania | 1 |
| Malawi | 1 |

**Model result** (109 rows)
| country | customer_count |
| --- | --- |
| Afghanistan | 1 |
| Algeria | 3 |
| American Samoa | 1 |
| Angola | 2 |
| Anguilla | 1 |

### ❌ `medium_top5_categories_by_revenue` — Show the top 5 categories by payment revenue, highest first, with the category name and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by, order_by, limit
- **Outcome:** wrong_result — row 0 differs from the expected result
- **Efficiency (model vs gold):** 21.5ms · cost 2826 · 3.3MB I/O · 755KB mem  **vs**  13.5ms · cost 1901 · 2.5MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT cat.name, SUM(p.amount) AS revenue FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film_category fc ON i.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id GROUP BY cat.category_id, cat.name ORDER BY revenue DESC LIMIT 5
```

**Model SQL**
```sql
WITH all_payments AS (
  SELECT * FROM payment
  UNION ALL
  SELECT * FROM payment_p2022_01
  UNION ALL
  SELECT * FROM payment_p2022_02
  UNION ALL
  SELECT * FROM payment_p2022_03
  UNION ALL
  SELECT * FROM payment_p2022_04
  UNION ALL
  SELECT * FROM payment_p2022_05
  UNION ALL
  SELECT * FROM payment_p2022_06
)
SELECT c.name AS category_name, SUM(p.amount) AS revenue
FROM all_payments p
JOIN rental r ON p.rental_id = r.rental_id
JOIN inventory i ON r.inventory_id = i.inventory_id
JOIN film_category fc ON i.film_id = fc.film_id
JOIN category c ON fc.category_id = c.category_id
GROUP BY c.name
ORDER BY revenue DESC
LIMIT 5;
```

**Gold result** (5 rows)
| name | revenue |
| --- | --- |
| Foreign | 10507.67 |
| Children | 10437.05 |
| Animation | 10369.55 |
| Documentary | 10307.29 |
| Action | 10289.60 |

**Model result** (5 rows)
| category_name | revenue |
| --- | --- |
| Foreign | 19528.87 |
| Children | 19344.68 |
| Animation | 19310.45 |
| Documentary | 19216.97 |
| Action | 19074.56 |

### ❌ `medium_revenue_per_store` — What is the total payment revenue per store? Show the store id and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 14.0ms · cost 1163 · 2.2MB I/O · 75KB mem  **vs**  6.4ms · cost 555 · 1.2MB I/O · 75KB mem

**Gold SQL**
```sql
SELECT s.store_id, SUM(p.amount) AS revenue FROM payment p JOIN staff s ON p.staff_id = s.staff_id GROUP BY s.store_id
```

**Model SQL**
```sql
WITH all_payments AS (
    SELECT staff_id, amount FROM payment
    UNION ALL
    SELECT staff_id, amount FROM payment_p2022_01
    UNION ALL
    SELECT staff_id, amount FROM payment_p2022_02
    UNION ALL
    SELECT staff_id, amount FROM payment_p2022_03
    UNION ALL
    SELECT staff_id, amount FROM payment_p2022_04
    UNION ALL
    SELECT staff_id, amount FROM payment_p2022_05
    UNION ALL
    SELECT staff_id, amount FROM payment_p2022_06
    UNION ALL
    SELECT staff_id, amount FROM payment_p2022_07
)
SELECT s.store_id, SUM(p.amount) AS revenue
FROM all_payments p
JOIN staff st ON p.staff_id = st.staff_id
JOIN store s ON st.store_id = s.store_id
GROUP BY s.store_id
ORDER BY s.store_id;
```

**Gold result** (2 rows)
| store_id | revenue |
| --- | --- |
| 33 | 33927.04 |
| 25 | 33489.47 |

**Model result** (2 rows)
| store_id | revenue |
| --- | --- |
| 25 | 66978.94 |
| 33 | 67854.08 |

### ❌ `medium_avg_payment_per_rating` — What is the average payment amount for rentals of films in each rating? Show the rating and average amount.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 16.0ms · cost 1785 · 3.7MB I/O · 755KB mem  **vs**  10.8ms · cost 1299 · 2.9MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT f.rating, AVG(p.amount) AS avg_amount FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.rating
```

**Model SQL**
```sql
SELECT f.rating, AVG(p.amount) AS avg_payment_amount
FROM film f
JOIN inventory i ON f.film_id = i.film_id
JOIN rental r ON i.inventory_id = r.inventory_id
JOIN (
    SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date FROM payment
    UNION ALL
    SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date FROM payment_p2022_01
    UNION ALL
    SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date FROM payment_p2022_02
    UNION ALL
    SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date FROM payment_p2022_03
    UNION ALL
    SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date FROM payment_p2022_04
    UNION ALL
    SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date FROM payment_p2022_05
    UNION ALL
    SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date FROM payment_p2022_06
) p ON r.rental_id = p.rental_id
GROUP BY f.rating
ORDER BY f.rating;
```

**Gold result** (5 rows)
| rating | avg_amount |
| --- | --- |
| PG | 4.1525249066002491 |
| R | 4.1717038667085822 |
| NC-17 | 4.2101334141904184 |
| PG-13 | 4.2563905160390516 |
| G | 4.2063577353047241 |

**Model result** (5 rows)
| rating | avg_payment_amount |
| --- | --- |
| G | 4.2144210322830079 |
| PG | 4.1456648176164061 |
| PG-13 | 4.2664107601632160 |
| R | 4.1775757575757576 |
| NC-17 | 4.2087005557371690 |

### ❌ `medium_revenue_per_staff` — What is the total payment revenue handled by each staff member? Show the first name, last name and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 2, got 1500
- **Efficiency (model vs gold):** 12.7ms · cost 1064 · 2.0MB I/O · 833KB mem  **vs**  8.0ms · cost 568 · 1.2MB I/O · 92KB mem

**Gold SQL**
```sql
SELECT s.first_name, s.last_name, SUM(p.amount) AS revenue FROM payment p JOIN staff s ON p.staff_id = s.staff_id GROUP BY s.staff_id, s.first_name, s.last_name
```

**Model SQL**
```sql
SELECT s.first_name, s.last_name, COALESCE(SUM(p.amount), 0) AS revenue FROM staff s LEFT JOIN (SELECT staff_id, amount FROM payment UNION ALL SELECT staff_id, amount FROM payment_p2022_01 UNION ALL SELECT staff_id, amount FROM payment_p2022_02 UNION ALL SELECT staff_id, amount FROM payment_p2022_03 UNION ALL SELECT staff_id, amount FROM payment_p2022_04 UNION ALL SELECT staff_id, amount FROM payment_p2022_05 UNION ALL SELECT staff_id, amount FROM payment_p2022_06) p ON s.staff_id = p.staff_id GROUP BY s.first_name, s.last_name, s.staff_id ORDER BY s.staff_id
```

**Gold result** (2 rows)
| first_name | last_name | revenue |
| --- | --- | --- |
| Lavone | O'Reilly | 33927.04 |
| Warner | Hudson | 33489.47 |

**Model result** (1500 rows)
| first_name | last_name | revenue |
| --- | --- | --- |
| Tisha | DuBuque | 0 |
| Warner | Hudson | 62298.57 |
| Lavone | O'Reilly | 62821.80 |
| Louie | Walter | 0 |
| Domenica | Armstrong | 0 |

### ❌ `medium_top5_films_by_revenue` — Show the top 5 films by total payment revenue, highest first, with the title and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by, order_by, limit
- **Outcome:** wrong_result — row 0 differs from the expected result
- **Efficiency (model vs gold):** 17.4ms · cost 1814 · 3.7MB I/O · 755KB mem  **vs**  11.8ms · cost 1328 · 2.9MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT f.title, SUM(p.amount) AS revenue FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.film_id, f.title ORDER BY revenue DESC LIMIT 5
```

**Model SQL**
```sql
WITH all_payments AS (
    SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date FROM payment
    UNION ALL
    SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date FROM payment_p2022_01
    UNION ALL
    SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date FROM payment_p2022_02
    UNION ALL
    SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date FROM payment_p2022_03
    UNION ALL
    SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date FROM payment_p2022_04
    UNION ALL
    SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date FROM payment_p2022_05
    UNION ALL
    SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date FROM payment_p2022_06
)
SELECT f.title, SUM(p.amount) AS total_revenue
FROM film f
JOIN inventory i ON f.film_id = i.film_id
JOIN rental r ON i.inventory_id = r.inventory_id
JOIN all_payments p ON r.rental_id = p.rental_id
GROUP BY f.film_id, f.title
ORDER BY total_revenue DESC
LIMIT 5;
```

**Gold result** (5 rows)
| title | revenue |
| --- | --- |
| TELEGRAPH VOYAGE | 231.73 |
| WIFE TURN | 223.69 |
| ZORRO ARK | 214.69 |
| GOODFELLAS SALUTE | 209.69 |
| SATURDAY LAMBS | 204.72 |

**Model result** (5 rows)
| title | total_revenue |
| --- | --- |
| WIFE TURN | 439.39 |
| TELEGRAPH VOYAGE | 413.52 |
| ZORRO ARK | 402.41 |
| GOODFELLAS SALUTE | 391.42 |
| TORQUE BOUND | 387.46 |

### ❌ `medium_count_rentals_per_film` — How many times has each film been rented? Show the film title and rental count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 958, got 1000
- **Efficiency (model vs gold):** 12.1ms · cost 1918 · 1.9MB I/O · 1053KB mem  **vs**  9.5ms · cost 705 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rental_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.film_id, f.title
```

**Model SQL**
```sql
SELECT f.title, COUNT(DISTINCT r.rental_id) AS rental_count FROM film f LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY f.film_id, f.title ORDER BY rental_count DESC;
```

**Gold result** (958 rows)
| title | rental_count |
| --- | --- |
| PAJAMA JAWBREAKER | 14 |
| EFFECT GLADIATOR | 25 |
| BALLOON HOMEWARD | 23 |
| VOYAGE LEGALLY | 28 |
| BIKINI BORROWERS | 17 |

**Model result** (1000 rows)
| title | rental_count |
| --- | --- |
| BUCKET BROTHERHOOD | 34 |
| ROCKETEER MOTHER | 33 |
| GRIT CLOCKWORK | 32 |
| FORWARD TEMPLE | 32 |
| RIDGEMONT SUBMARINE | 32 |

### ❌ `medium_payments_above_avg_count` — How many payments are above the overall average payment amount?

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** subquery, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 14.1ms · cost 2516 · 1.9MB I/O  **vs**  5.9ms · cost 764 · 1.9MB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS count FROM payment WHERE amount > (SELECT AVG(amount) FROM payment)
```

**Model SQL**
```sql
WITH all_payments AS (
    SELECT amount FROM payment
    UNION ALL
    SELECT amount FROM payment_p2022_01
    UNION ALL
    SELECT amount FROM payment_p2022_02
    UNION ALL
    SELECT amount FROM payment_p2022_03
    UNION ALL
    SELECT amount FROM payment_p2022_04
    UNION ALL
    SELECT amount FROM payment_p2022_05
    UNION ALL
    SELECT amount FROM payment_p2022_06
    UNION ALL
    SELECT amount FROM payment_p2022_07
),
avg_amount AS (
    SELECT AVG(amount) AS avg_val FROM all_payments
)
SELECT COUNT(*) AS payment_count_above_avg
FROM all_payments, avg_amount
WHERE all_payments.amount > avg_amount.avg_val;
```

**Gold result** (1 rows)
| count |
| --- |
| 7746 |

**Model result** (1 rows)
| payment_count_above_avg |
| --- |
| 15492 |

### ❌ `medium_total_revenue_per_country` — What is the total payment revenue per customer country? Show the country and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 17.2ms · cost 1297 · 2.1MB I/O · 80KB mem  **vs**  9.3ms · cost 680 · 1.1MB I/O · 80KB mem

**Gold SQL**
```sql
SELECT co.country, SUM(p.amount) AS revenue FROM payment p JOIN customer cu ON p.customer_id = cu.customer_id JOIN address a ON cu.address_id = a.address_id JOIN city ci ON a.city_id = ci.city_id JOIN country co ON ci.country_id = co.country_id GROUP BY co.country_id, co.country
```

**Model SQL**
```sql
WITH all_payments AS (
    SELECT customer_id, amount FROM payment
    UNION ALL
    SELECT customer_id, amount FROM payment_p2022_01
    UNION ALL
    SELECT customer_id, amount FROM payment_p2022_02
    UNION ALL
    SELECT customer_id, amount FROM payment_p2022_03
    UNION ALL
    SELECT customer_id, amount FROM payment_p2022_04
    UNION ALL
    SELECT customer_id, amount FROM payment_p2022_05
    UNION ALL
    SELECT customer_id, amount FROM payment_p2022_06
    UNION ALL
    SELECT customer_id, amount FROM payment_p2022_07
)
SELECT c.country AS country, SUM(p.amount) AS revenue
FROM all_payments p
JOIN customer cu ON p.customer_id = cu.customer_id
JOIN address a ON cu.address_id = a.address_id
JOIN city ci ON a.city_id = ci.city_id
JOIN country c ON ci.country_id = c.country_id
GROUP BY c.country
ORDER BY revenue DESC;
```

**Gold result** (108 rows)
| country | revenue |
| --- | --- |
| Liechtenstein | 114.72 |
| Dominican Republic | 318.23 |
| China | 5802.73 |
| Lithuania | 73.76 |
| Switzerland | 252.39 |

**Model result** (108 rows)
| country | revenue |
| --- | --- |
| India | 13260.54 |
| China | 11605.46 |
| United States | 8220.64 |
| Japan | 6943.48 |
| Mexico | 6614.08 |

### ❌ `hard_customers_above_avg_spend` — Which customers have spent more than the average total spend per customer? Show the customer id and their total spend.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, subquery, aggregation
- **Outcome:** wrong_result — row count mismatch: expected 285, got 282
- **Efficiency (model vs gold):** 5.5ms · cost 835 · 1.8MB I/O · 313KB mem  **vs**  3.2ms · cost 453 · 968KB I/O · 313KB mem

**Gold SQL**
```sql
WITH customer_spend AS (SELECT customer_id, SUM(amount) AS total FROM payment GROUP BY customer_id) SELECT customer_id, total FROM customer_spend WHERE total > (SELECT AVG(total) FROM customer_spend)
```

**Model SQL**
```sql
WITH all_payments AS (
    SELECT customer_id, amount FROM payment
    UNION ALL
    SELECT customer_id, amount FROM payment_p2022_01
    UNION ALL
    SELECT customer_id, amount FROM payment_p2022_02
    UNION ALL
    SELECT customer_id, amount FROM payment_p2022_03
    UNION ALL
    SELECT customer_id, amount FROM payment_p2022_04
    UNION ALL
    SELECT customer_id, amount FROM payment_p2022_05
    UNION ALL
    SELECT customer_id, amount FROM payment_p2022_06
),
customer_spend AS (
    SELECT customer_id, SUM(amount) AS total_spend
    FROM all_payments
    GROUP BY customer_id
),
avg_spend AS (
    SELECT AVG(total_spend) AS avg_total
    FROM customer_spend
)
SELECT c.customer_id, c.total_spend
FROM customer_spend c, avg_spend a
WHERE c.total_spend > a.avg_total
ORDER BY c.customer_id;
```

**Gold result** (285 rows)
| customer_id | total |
| --- | --- |
| 87 | 145.70 |
| 273 | 157.65 |
| 550 | 159.68 |
| 51 | 138.67 |
| 406 | 122.68 |

**Model result** (282 rows)
| customer_id | total_spend |
| --- | --- |
| 1 | 218.43 |
| 2 | 257.46 |
| 3 | 254.51 |
| 5 | 282.27 |
| 7 | 287.39 |

### ❌ `hard_top_film_per_category_by_revenue` — For each category, which film generated the most payment revenue? Show the category name, film title and revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 30.8ms · cost 15838 · 3.5MB I/O · 755KB mem  **vs**  13.4ms · cost 4053 · 3.2MB I/O · 1809KB mem

**Gold SQL**
```sql
WITH film_revenue AS (SELECT fc.category_id, f.title, SUM(p.amount) AS revenue FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id JOIN film_category fc ON f.film_id = fc.film_id GROUP BY fc.category_id, f.film_id, f.title), ranked AS (SELECT category_id, title, revenue, ROW_NUMBER() OVER (PARTITION BY category_id ORDER BY revenue DESC) AS rn FROM film_revenue) SELECT cat.name, r.title, r.revenue FROM ranked r JOIN category cat ON r.category_id = cat.category_id WHERE r.rn = 1
```

**Model SQL**
```sql
WITH all_payments AS (
    SELECT rental_id, amount FROM payment
    UNION ALL
    SELECT rental_id, amount FROM payment_p2022_01
    UNION ALL
    SELECT rental_id, amount FROM payment_p2022_02
    UNION ALL
    SELECT rental_id, amount FROM payment_p2022_03
    UNION ALL
    SELECT rental_id, amount FROM payment_p2022_04
),
revenue_per_film AS (
    SELECT
        c.category_id,
        c.name AS category_name,
        f.film_id,
        f.title AS film_title,
        COALESCE(SUM(p.amount), 0) AS revenue
    FROM category c
    LEFT JOIN film_category fc ON c.category_id = fc.category_id
    LEFT JOIN film f ON fc.film_id = f.film_id
    LEFT JOIN inventory i ON f.film_id = i.film_id
    LEFT JOIN rental r ON i.inventory_id = r.inventory_id
    LEFT JOIN all_payments p ON r.rental_id = p.rental_id
    GROUP BY c.category_id, c.name, f.film_id, f.title
),
ranked AS (
    SELECT
        category_name,
        film_title,
        revenue,
        ROW_NUMBER() OVER (PARTITION BY category_id ORDER BY revenue DESC, film_id) AS rn
    FROM revenue_per_film
)
SELECT category_name, film_title, revenue
FROM ranked
WHERE rn = 1
ORDER BY category_name;
```

**Gold result** (16 rows)
| name | title | revenue |
| --- | --- | --- |
| Action | GOODFELLAS SALUTE | 209.69 |
| Animation | INNOCENT USUAL | 191.74 |
| Children | SATURDAY LAMBS | 204.72 |
| Classics | HARRY IDAHO | 195.70 |
| Comedy | TELEGRAPH VOYAGE | 231.73 |

**Model result** (16 rows)
| category_name | film_title | revenue |
| --- | --- | --- |
| Action | GOODFELLAS SALUTE | 339.50 |
| Animation | INNOCENT USUAL | 286.61 |
| Children | SATURDAY LAMBS | 322.54 |
| Classics | HARRY IDAHO | 317.52 |
| Comedy | TELEGRAPH VOYAGE | 377.56 |

### ❌ `hard_films_not_in_inventory` — List the titles of films that are not in any store's inventory.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, anti_join
- **Outcome:** no_sql — model produced no SQL
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT f.title FROM film f LEFT JOIN inventory i ON f.film_id = i.film_id WHERE i.inventory_id IS NULL
```

**Model SQL**
```sql
-- (model produced no SQL)
```

**Gold result** (? rows)
_(no rows)_

**Model result** (? rows)
_(no rows)_

### ❌ `hard_percentage_films_rated_r` — What percentage of films are rated R?

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, conditional
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 0.3ms · cost 82 · 512KB I/O  **vs**  0.4ms · cost 82 · 512KB I/O

**Gold SQL**
```sql
SELECT 100.0 * SUM(CASE WHEN rating = 'R' THEN 1 ELSE 0 END) / COUNT(*) AS r_percentage FROM film
```

**Model SQL**
```sql
SELECT (COUNT(*) FILTER (WHERE rating = 'R')::numeric / COUNT(*)::numeric) * 100 AS percentage FROM film;
```

**Gold result** (1 rows)
| r_percentage |
| --- |
| 19.5000000000000000 |

**Model result** (1 rows)
| percentage |
| --- |
| 19.50000000000000000000 |

### ❌ `hard_revenue_share_per_category` — For each category, show the category name, its total payment revenue, and that revenue as a percentage of overall revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** window, join, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 26.8ms · cost 4441 · 3.8MB I/O · 755KB mem  **vs**  12.9ms · cost 1902 · 2.5MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT cat.name, SUM(p.amount) AS revenue, 100.0 * SUM(p.amount) / SUM(SUM(p.amount)) OVER () AS revenue_percentage FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film_category fc ON i.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id GROUP BY cat.category_id, cat.name
```

**Model SQL**
```sql
WITH all_payments AS (
    SELECT rental_id, amount FROM payment
    UNION ALL
    SELECT rental_id, amount FROM payment_p2022_01
    UNION ALL
    SELECT rental_id, amount FROM payment_p2022_02
    UNION ALL
    SELECT rental_id, amount FROM payment_p2022_03
    UNION ALL
    SELECT rental_id, amount FROM payment_p2022_04
    UNION ALL
    SELECT rental_id, amount FROM payment_p2022_05
    UNION ALL
    SELECT rental_id, amount FROM payment_p2022_06
),
overall_total AS (
    SELECT SUM(amount) AS total_revenue FROM all_payments
)
SELECT 
    c.name AS category_name,
    COALESCE(SUM(p.amount), 0) AS total_revenue,
    CASE 
        WHEN ot.total_revenue > 0 
        THEN ROUND(COALESCE(SUM(p.amount), 0) / ot.total_revenue * 100, 2)
        ELSE 0
    END AS revenue_percentage
FROM category c
LEFT JOIN film_category fc ON c.category_id = fc.category_id
LEFT JOIN film f ON fc.film_id = f.film_id
LEFT JOIN inventory i ON f.film_id = i.film_id
LEFT JOIN rental r ON i.inventory_id = r.inventory_id
LEFT JOIN all_payments p ON r.rental_id = p.rental_id
CROSS JOIN overall_total ot
GROUP BY c.category_id, c.name, ot.total_revenue
ORDER BY c.name;
```

**Gold result** (16 rows)
| name | revenue | revenue_percentage |
| --- | --- | --- |
| Games | 9848.23 | 6.1729236992926188 |
| New | 9915.24 | 6.2149259288394103 |
| Animation | 10369.55 | 6.4996898880306182 |
| Children | 10437.05 | 6.5419992522211633 |
| Music | 10188.81 | 6.3864010808632239 |

**Model result** (16 rows)
| category_name | total_revenue | revenue_percentage |
| --- | --- | --- |
| Action | 19074.56 | 15.24 |
| Animation | 19310.45 | 15.43 |
| Children | 19344.68 | 15.46 |
| Classics | 18178.51 | 14.53 |
| Comedy | 16949.30 | 13.55 |

### ❌ `hard_top5_customers_by_rentals` — Show the top 5 customers by number of rentals, highest first, with first name, last name and rental count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — row 2 differs from the expected result
- **Efficiency (model vs gold):** 11.0ms · cost 1632 · 1.2MB I/O · 1023KB mem  **vs**  5.8ms · cost 472 · 1.2MB I/O · 105KB mem

**Gold SQL**
```sql
SELECT c.first_name, c.last_name, COUNT(*) AS rental_count FROM rental r JOIN customer c ON r.customer_id = c.customer_id GROUP BY c.customer_id, c.first_name, c.last_name ORDER BY rental_count DESC LIMIT 5
```

**Model SQL**
```sql
SELECT c.customer_id, c.first_name, c.last_name, COUNT(DISTINCT r.rental_id) AS rental_count FROM customer c JOIN rental r ON c.customer_id = r.customer_id GROUP BY c.customer_id, c.first_name, c.last_name ORDER BY rental_count DESC LIMIT 5
```

**Gold result** (5 rows)
| first_name | last_name | rental_count |
| --- | --- | --- |
| ELEANOR | HUNT | 46 |
| KARL | SEAL | 45 |
| MARCIA | DEAN | 42 |
| CLARA | SHAW | 42 |
| TAMMY | SANDERS | 41 |

**Model result** (5 rows)
| customer_id | first_name | last_name | rental_count |
| --- | --- | --- | --- |
| 148 | ELEANOR | HUNT | 46 |
| 526 | KARL | SEAL | 45 |
| 144 | CLARA | SHAW | 42 |
| 236 | MARCIA | DEAN | 42 |
| 75 | TAMMY | SANDERS | 41 |

### ❌ `hard_avg_payment_per_customer_country` — What is the average customer total spend per country? Show the country and the average of customer total spends.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, join, aggregation, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 10.0ms · cost 964 · 2.1MB I/O · 313KB mem  **vs**  6.4ms · cost 510 · 1.1MB I/O · 313KB mem

**Gold SQL**
```sql
WITH customer_totals AS (SELECT p.customer_id, SUM(p.amount) AS total FROM payment p GROUP BY p.customer_id) SELECT co.country, AVG(ct.total) AS avg_total FROM customer_totals ct JOIN customer cu ON ct.customer_id = cu.customer_id JOIN address a ON cu.address_id = a.address_id JOIN city ci ON a.city_id = ci.city_id JOIN country co ON ci.country_id = co.country_id GROUP BY co.country_id, co.country
```

**Model SQL**
```sql
WITH all_payments AS (
  SELECT customer_id, amount FROM payment
  UNION ALL
  SELECT customer_id, amount FROM payment_p2022_01
  UNION ALL
  SELECT customer_id, amount FROM payment_p2022_02
  UNION ALL
  SELECT customer_id, amount FROM payment_p2022_03
  UNION ALL
  SELECT customer_id, amount FROM payment_p2022_04
  UNION ALL
  SELECT customer_id, amount FROM payment_p2022_05
  UNION ALL
  SELECT customer_id, amount FROM payment_p2022_06
  UNION ALL
  SELECT customer_id, amount FROM payment_p2022_07
),
customer_totals AS (
  SELECT customer_id, SUM(amount) AS total_spend
  FROM all_payments
  GROUP BY customer_id
)
SELECT co.country, AVG(COALESCE(ct.total_spend, 0)) AS avg_customer_total_spend
FROM customer cu
JOIN address a ON cu.address_id = a.address_id
JOIN city ci ON a.city_id = ci.city_id
JOIN country co ON ci.country_id = co.country_id
LEFT JOIN customer_totals ct ON cu.customer_id = ct.customer_id
GROUP BY co.country
ORDER BY co.country;
```

**Gold result** (108 rows)
| country | avg_total |
| --- | --- |
| Liechtenstein | 114.7200000000000000 |
| Dominican Republic | 106.0766666666666667 |
| China | 109.4854716981132075 |
| Lithuania | 73.7600000000000000 |
| Malawi | 123.7200000000000000 |

**Model result** (108 rows)
| country | avg_customer_total_spend |
| --- | --- |
| Afghanistan | 135.6400000000000000 |
| Algeria | 255.4000000000000000 |
| American Samoa | 143.6000000000000000 |
| Angola | 215.4800000000000000 |
| Anguilla | 213.3000000000000000 |

### ❌ `hard_top3_countries_by_revenue` — Show the top 3 customer countries by total payment revenue, highest first, with the country and revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by, order_by, limit
- **Outcome:** wrong_result — row 0 differs from the expected result
- **Efficiency (model vs gold):** 18.7ms · cost 1295 · 2.1MB I/O · 80KB mem  **vs**  10.6ms · cost 682 · 1.1MB I/O · 80KB mem

**Gold SQL**
```sql
SELECT co.country, SUM(p.amount) AS revenue FROM payment p JOIN customer cu ON p.customer_id = cu.customer_id JOIN address a ON cu.address_id = a.address_id JOIN city ci ON a.city_id = ci.city_id JOIN country co ON ci.country_id = co.country_id GROUP BY co.country_id, co.country ORDER BY revenue DESC LIMIT 3
```

**Model SQL**
```sql
WITH all_payments AS (
  SELECT customer_id, amount FROM payment
  UNION ALL
  SELECT customer_id, amount FROM payment_p2022_01
  UNION ALL
  SELECT customer_id, amount FROM payment_p2022_02
  UNION ALL
  SELECT customer_id, amount FROM payment_p2022_03
  UNION ALL
  SELECT customer_id, amount FROM payment_p2022_04
  UNION ALL
  SELECT customer_id, amount FROM payment_p2022_05
  UNION ALL
  SELECT customer_id, amount FROM payment_p2022_06
  UNION ALL
  SELECT customer_id, amount FROM payment_p2022_07
)
SELECT co.country, SUM(p.amount) AS revenue
FROM all_payments p
JOIN customer cu ON p.customer_id = cu.customer_id
JOIN address a ON cu.address_id = a.address_id
JOIN city ci ON a.city_id = ci.city_id
JOIN country co ON ci.country_id = co.country_id
GROUP BY co.country
ORDER BY revenue DESC
LIMIT 3
```

**Gold result** (3 rows)
| country | revenue |
| --- | --- |
| India | 6630.27 |
| China | 5802.73 |
| United States | 4110.32 |

**Model result** (3 rows)
| country | revenue |
| --- | --- |
| India | 13260.54 |
| China | 11605.46 |
| United States | 8220.64 |

### ❌ `hard_monthly_revenue_recent_year` — For the most recent year of payments, what is the total revenue in each month? Show the month and revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, group_by, date, subquery
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 20.7ms · cost 2418 · 1.9MB I/O · 1771KB mem  **vs**  11.1ms · cost 809 · 1.9MB I/O · 886KB mem

**Gold SQL**
```sql
SELECT EXTRACT(MONTH FROM payment_date) AS month, SUM(amount) AS revenue FROM payment WHERE EXTRACT(YEAR FROM payment_date) = (SELECT MAX(EXTRACT(YEAR FROM payment_date)) FROM payment) GROUP BY EXTRACT(MONTH FROM payment_date)
```

**Model SQL**
```sql
WITH all_payments AS (
  SELECT * FROM payment
  UNION ALL
  SELECT * FROM payment_p2022_01
  UNION ALL
  SELECT * FROM payment_p2022_02
  UNION ALL
  SELECT * FROM payment_p2022_03
  UNION ALL
  SELECT * FROM payment_p2022_04
  UNION ALL
  SELECT * FROM payment_p2022_05
  UNION ALL
  SELECT * FROM payment_p2022_06
  UNION ALL
  SELECT * FROM payment_p2022_07
),
latest_year AS (
  SELECT EXTRACT(YEAR FROM payment_date) AS yr
  FROM all_payments
  ORDER BY yr DESC
  LIMIT 1
)
SELECT
  EXTRACT(MONTH FROM p.payment_date) AS month,
  SUM(p.amount) AS revenue
FROM all_payments p
WHERE EXTRACT(YEAR FROM p.payment_date) = (SELECT yr FROM latest_year)
GROUP BY EXTRACT(MONTH FROM p.payment_date)
ORDER BY month;
```

**Gold result** (7 rows)
| month | revenue |
| --- | --- |
| 1 | 3094.78 |
| 2 | 10164.97 |
| 3 | 11413.86 |
| 4 | 10759.52 |
| 5 | 11347.28 |

**Model result** (7 rows)
| month | revenue |
| --- | --- |
| 1 | 6189.56 |
| 2 | 20329.94 |
| 3 | 22827.72 |
| 4 | 21519.04 |
| 5 | 22694.56 |

### ❌ `hard_top_actor_per_category` — For each category, which actor appears in the most films of that category? Show the category name, actor first name, actor last name and film count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 13.1ms · cost 2487 · 368KB I/O · 1046KB mem  **vs**  5.5ms · cost 767 · 368KB I/O · 369KB mem

**Gold SQL**
```sql
WITH actor_category AS (SELECT fc.category_id, fa.actor_id, COUNT(*) AS film_count FROM film_actor fa JOIN film_category fc ON fa.film_id = fc.film_id GROUP BY fc.category_id, fa.actor_id), ranked AS (SELECT category_id, actor_id, film_count, ROW_NUMBER() OVER (PARTITION BY category_id ORDER BY film_count DESC) AS rn FROM actor_category) SELECT cat.name, a.first_name, a.last_name, r.film_count FROM ranked r JOIN category cat ON r.category_id = cat.category_id JOIN actor a ON r.actor_id = a.actor_id WHERE r.rn = 1
```

**Model SQL**
```sql
WITH actor_category_counts AS (
  SELECT 
    c.category_id,
    c.name AS category_name,
    a.actor_id,
    a.first_name,
    a.last_name,
    COUNT(DISTINCT fa.film_id) AS film_count
  FROM category c
  JOIN film_category fc ON c.category_id = fc.category_id
  JOIN film_actor fa ON fc.film_id = fa.film_id
  JOIN actor a ON fa.actor_id = a.actor_id
  GROUP BY c.category_id, c.name, a.actor_id, a.first_name, a.last_name
),
ranked AS (
  SELECT *,
    ROW_NUMBER() OVER (PARTITION BY category_id ORDER BY film_count DESC, actor_id) AS rn
  FROM actor_category_counts
)
SELECT category_name, first_name, last_name, film_count
FROM ranked
WHERE rn = 1
ORDER BY category_name;
```

**Gold result** (16 rows)
| name | first_name | last_name | film_count |
| --- | --- | --- | --- |
| Action | MATTHEW | CARREY | 10 |
| Animation | UMA | WOOD | 10 |
| Children | SIDNEY | CROWE | 9 |
| Classics | KENNETH | TORN | 10 |
| Comedy | GINA | DEGENERES | 11 |

**Model result** (16 rows)
| category_name | first_name | last_name | film_count |
| --- | --- | --- | --- |
| Action | ANGELA | HUDSON | 10 |
| Animation | UMA | WOOD | 10 |
| Children | SIDNEY | CROWE | 9 |
| Classics | KENNETH | TORN | 10 |
| Comedy | GINA | DEGENERES | 11 |

### ❌ `hard_customers_spend_over_150` — Which customers have a total spend greater than 150? Show the first name, last name and total spend.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by, having
- **Outcome:** wrong_result — row count mismatch: expected 46, got 561
- **Efficiency (model vs gold):** 12.7ms · cost 1008 · 2.0MB I/O · 297KB mem  **vs**  7.4ms · cost 516 · 1.0MB I/O · 297KB mem

**Gold SQL**
```sql
SELECT c.first_name, c.last_name, SUM(p.amount) AS total FROM customer c JOIN payment p ON c.customer_id = p.customer_id GROUP BY c.customer_id, c.first_name, c.last_name HAVING SUM(p.amount) > 150
```

**Model SQL**
```sql
SELECT c.first_name, c.last_name, SUM(p.amount) AS total_spend
FROM customer c
JOIN (
    SELECT customer_id, amount FROM payment
    UNION ALL
    SELECT customer_id, amount FROM payment_p2022_01
    UNION ALL
    SELECT customer_id, amount FROM payment_p2022_02
    UNION ALL
    SELECT customer_id, amount FROM payment_p2022_03
    UNION ALL
    SELECT customer_id, amount FROM payment_p2022_04
    UNION ALL
    SELECT customer_id, amount FROM payment_p2022_05
    UNION ALL
    SELECT customer_id, amount FROM payment_p2022_06
    UNION ALL
    SELECT customer_id, amount FROM payment_p2022_07
) p ON c.customer_id = p.customer_id
GROUP BY c.customer_id, c.first_name, c.last_name
HAVING SUM(p.amount) > 150
ORDER BY total_spend DESC;
```

**Gold result** (46 rows)
| first_name | last_name | total |
| --- | --- | --- |
| PRISCILLA | LOWE | 157.65 |
| GUY | BROWNLEE | 159.68 |
| JUNE | CARROLL | 173.63 |
| SHAWN | HEATON | 152.67 |
| MARSHA | DOUGLAS | 151.63 |

**Model result** (561 rows)
| first_name | last_name | total_spend |
| --- | --- | --- |
| KARL | SEAL | 443.10 |
| ELEANOR | HUNT | 433.08 |
| CLARA | SHAW | 391.16 |
| RHONDA | KENNEDY | 389.22 |
| MARION | SNYDER | 389.22 |

### ❌ `hard_revenue_rank_per_store` — Rank stores by total payment revenue, highest first. Show the store id and revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by, order_by
- **Outcome:** wrong_result — row count mismatch: expected 2, got 500
- **Efficiency (model vs gold):** 15.1ms · cost 1086 · 2.0MB I/O · 297KB mem  **vs**  7.3ms · cost 577 · 1.2MB I/O · 75KB mem

**Gold SQL**
```sql
SELECT s.store_id, SUM(p.amount) AS revenue FROM payment p JOIN staff s ON p.staff_id = s.staff_id GROUP BY s.store_id ORDER BY revenue DESC
```

**Model SQL**
```sql
WITH all_payments AS (SELECT staff_id, amount FROM payment UNION ALL SELECT staff_id, amount FROM payment_p2022_01 UNION ALL SELECT staff_id, amount FROM payment_p2022_02 UNION ALL SELECT staff_id, amount FROM payment_p2022_03 UNION ALL SELECT staff_id, amount FROM payment_p2022_04 UNION ALL SELECT staff_id, amount FROM payment_p2022_05 UNION ALL SELECT staff_id, amount FROM payment_p2022_06) SELECT s.store_id, COALESCE(SUM(p.amount), 0) AS revenue FROM store s LEFT JOIN staff st ON s.store_id = st.store_id LEFT JOIN all_payments p ON p.staff_id = st.staff_id GROUP BY s.store_id ORDER BY revenue DESC;
```

**Gold result** (2 rows)
| store_id | revenue |
| --- | --- |
| 33 | 33927.04 |
| 25 | 33489.47 |

**Model result** (500 rows)
| store_id | revenue |
| --- | --- |
| 33 | 62821.80 |
| 25 | 62298.57 |
| 477 | 0 |
| 273 | 0 |
| 394 | 0 |

### ❌ `hard_most_popular_category_per_store` — For each store, which film category was rented the most times? Show the store id, category name and rental count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join, aggregation
- **Outcome:** wrong_result — row count mismatch: expected 2, got 500
- **Efficiency (model vs gold):** 20.5ms · cost 4416 · 2.1MB I/O · 2723KB mem  **vs**  10.1ms · cost 1326 · 1.5MB I/O · 261KB mem

**Gold SQL**
```sql
WITH store_category AS (SELECT i.store_id, fc.category_id, COUNT(*) AS rental_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film_category fc ON i.film_id = fc.film_id GROUP BY i.store_id, fc.category_id), ranked AS (SELECT store_id, category_id, rental_count, ROW_NUMBER() OVER (PARTITION BY store_id ORDER BY rental_count DESC) AS rn FROM store_category) SELECT r.store_id, cat.name, r.rental_count FROM ranked r JOIN category cat ON r.category_id = cat.category_id WHERE r.rn = 1
```

**Model SQL**
```sql
WITH category_rental_counts AS (SELECT i.store_id, fc.category_id, COUNT(DISTINCT r.rental_id) AS rental_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id JOIN film_category fc ON f.film_id = fc.film_id GROUP BY i.store_id, fc.category_id), ranked AS (SELECT store_id, category_id, rental_count, ROW_NUMBER() OVER (PARTITION BY store_id ORDER BY rental_count DESC, category_id) AS rn FROM category_rental_counts) SELECT s.store_id, c.name AS category_name, COALESCE(r.rental_count, 0) AS rental_count FROM store s LEFT JOIN ranked r ON s.store_id = r.store_id AND r.rn = 1 LEFT JOIN category c ON r.category_id = c.category_id ORDER BY s.store_id;
```

**Gold result** (2 rows)
| store_id | name | rental_count |
| --- | --- | --- |
| 1 | Documentary | 1282 |
| 2 | New | 1285 |

**Model result** (500 rows)
| store_id | category_name | rental_count |
| --- | --- | --- |
| 0 |  | 0 |
| 1 | Documentary | 1282 |
| 2 | New | 1285 |
| 3 |  | 0 |
| 4 |  | 0 |

### ❌ `hard_revenue_per_rating_share` — For each rating, show the rating, the total payment revenue, and that revenue as a percentage of overall revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** window, join, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 17.4ms · cost 1868 · 3.8MB I/O · 755KB mem  **vs**  11.3ms · cost 1299 · 2.9MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT f.rating, SUM(p.amount) AS revenue, 100.0 * SUM(p.amount) / SUM(SUM(p.amount)) OVER () AS revenue_percentage FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.rating
```

**Model SQL**
```sql
WITH all_payments AS (
  SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date
  FROM payment
  UNION ALL
  SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date
  FROM payment_p2022_01
  UNION ALL
  SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date
  FROM payment_p2022_02
  UNION ALL
  SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date
  FROM payment_p2022_03
  UNION ALL
  SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date
  FROM payment_p2022_04
  UNION ALL
  SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date
  FROM payment_p2022_05
  UNION ALL
  SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date
  FROM payment_p2022_06
  UNION ALL
  SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date
  FROM payment_p2022_07
)
SELECT
  f.rating,
  SUM(p.amount) AS total_revenue,
  ROUND(SUM(p.amount) * 100.0 / SUM(SUM(p.amount)) OVER (), 2) AS percentage_of_total
FROM all_payments p
JOIN rental r ON p.rental_id = r.rental_id
JOIN inventory i ON r.inventory_id = i.inventory_id
JOIN film f ON i.film_id = f.film_id
GROUP BY f.rating
ORDER BY f.rating;
```

**Gold result** (5 rows)
| rating | revenue | revenue_percentage |
| --- | --- | --- |
| PG | 13337.91 | 19.7843376941345673 |
| R | 13270.19 | 19.6838875225074689 |
| NC-17 | 13885.02 | 20.5958748087078373 |
| PG-13 | 15259.16 | 22.6341589026189579 |
| G | 11664.23 | 17.3017410720311686 |

**Model result** (5 rows)
| rating | total_revenue | percentage_of_total |
| --- | --- | --- |
| G | 23328.46 | 17.30 |
| PG | 26675.82 | 19.78 |
| PG-13 | 30518.32 | 22.63 |
| R | 26540.38 | 19.68 |
| NC-17 | 27770.04 | 20.60 |

### ❌ `hard_longest_film_per_category` — For each category, what is the longest film? Show the category name, film title and length.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 3.5ms · cost 387 · 624KB I/O · 222KB mem  **vs**  3.2ms · cost 381 · 624KB I/O · 213KB mem

**Gold SQL**
```sql
WITH ranked AS (SELECT cat.name AS category_name, f.title, f.length, ROW_NUMBER() OVER (PARTITION BY fc.category_id ORDER BY f.length DESC) AS rn FROM film f JOIN film_category fc ON f.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id) SELECT category_name, title, length FROM ranked WHERE rn = 1
```

**Model SQL**
```sql
WITH ranked_films AS (
    SELECT 
        c.name AS category_name,
        f.title,
        f.length,
        ROW_NUMBER() OVER (PARTITION BY c.category_id ORDER BY f.length DESC, f.film_id) AS rn
    FROM category c
    JOIN film_category fc ON c.category_id = fc.category_id
    JOIN film f ON fc.film_id = f.film_id
    WHERE f.length IS NOT NULL
)
SELECT category_name, title, length
FROM ranked_films
WHERE rn = 1
ORDER BY category_name, title;
```

**Gold result** (16 rows)
| category_name | title | length |
| --- | --- | --- |
| Action | CRYSTAL BREAKING | 184 |
| Animation | CONTROL ANTHEM | 185 |
| Children | WORST BANGER | 185 |
| Classics | CHICAGO NORTH | 185 |
| Comedy | CONTROL ANTHEM | 185 |

**Model result** (16 rows)
| category_name | title | length |
| --- | --- | --- |
| Action | CRYSTAL BREAKING | 184 |
| Animation | CONTROL ANTHEM | 185 |
| Children | WORST BANGER | 185 |
| Classics | CHICAGO NORTH | 185 |
| Comedy | CONTROL ANTHEM | 185 |

### ❌ `hard_top5_films_by_actor_count` — Show the 5 films with the most actors, highest first, with the title and actor count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — row 1 differs from the expected result
- **Efficiency (model vs gold):** 5.5ms · cost 592 · 752KB I/O · 420KB mem  **vs**  3.7ms · cost 239 · 752KB I/O · 193KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS actor_count FROM film_actor fa JOIN film f ON fa.film_id = f.film_id GROUP BY f.film_id, f.title ORDER BY actor_count DESC LIMIT 5
```

**Model SQL**
```sql
SELECT f.title, COUNT(DISTINCT fa.actor_id) AS actor_count FROM film f LEFT JOIN film_actor fa ON f.film_id = fa.film_id GROUP BY f.film_id, f.title ORDER BY actor_count DESC LIMIT 5
```

**Gold result** (5 rows)
| title | actor_count |
| --- | --- |
| LAMBS CINCINATTI | 15 |
| CRAZY HOME | 13 |
| DRACULA CRYSTAL | 13 |
| RANDOM GO | 13 |
| MUMMY CREATURES | 13 |

**Model result** (5 rows)
| title | actor_count |
| --- | --- |
| LAMBS CINCINATTI | 15 |
| BOONDOCK BALLROOM | 13 |
| CHITTY LOCK | 13 |
| CRAZY HOME | 13 |
| DRACULA CRYSTAL | 13 |

### ❌ `hard_category_revenue_rank` — Rank categories by total revenue (highest first). Show category name, revenue and rank.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 23.7ms · cost 3128 · 3.9MB I/O · 755KB mem  **vs**  14.0ms · cost 1970 · 2.5MB I/O · 755KB mem

**Gold SQL**
```sql
WITH c AS (SELECT cat.name, SUM(p.amount) AS rev FROM payment p JOIN rental r ON p.rental_id=r.rental_id JOIN inventory i ON r.inventory_id=i.inventory_id JOIN film_category fc ON i.film_id=fc.film_id JOIN category cat ON fc.category_id=cat.category_id GROUP BY cat.category_id, cat.name) SELECT name, rev, RANK() OVER (ORDER BY rev DESC) AS rnk FROM c
```

**Model SQL**
```sql
WITH all_payments AS (
    SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date FROM payment
    UNION ALL
    SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date FROM payment_p2022_01
    UNION ALL
    SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date FROM payment_p2022_02
    UNION ALL
    SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date FROM payment_p2022_03
    UNION ALL
    SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date FROM payment_p2022_04
    UNION ALL
    SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date FROM payment_p2022_05
    UNION ALL
    SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date FROM payment_p2022_06
    UNION ALL
    SELECT payment_id, customer_id, staff_id, rental_id, amount, payment_date FROM payment_p2022_07
)
SELECT c.name AS category_name,
       COALESCE(SUM(p.amount), 0) AS revenue,
       RANK() OVER (ORDER BY COALESCE(SUM(p.amount), 0) DESC) AS rank
FROM category c
LEFT JOIN film_category fc ON c.category_id = fc.category_id
LEFT JOIN film f ON fc.film_id = f.film_id
LEFT JOIN inventory i ON f.film_id = i.film_id
LEFT JOIN rental r ON i.inventory_id = r.inventory_id
LEFT JOIN all_payments p ON r.rental_id = p.rental_id
GROUP BY c.category_id, c.name
ORDER BY revenue DESC;
```

**Gold result** (16 rows)
| name | rev | rnk |
| --- | --- | --- |
| Foreign | 10507.67 | 1 |
| Children | 10437.05 | 2 |
| Animation | 10369.55 | 3 |
| Documentary | 10307.29 | 4 |
| Action | 10289.60 | 5 |

**Model result** (16 rows)
| category_name | revenue | rank |
| --- | --- | --- |
| Foreign | 21015.34 | 1 |
| Children | 20874.10 | 2 |
| Animation | 20739.10 | 3 |
| Documentary | 20614.58 | 4 |
| Action | 20579.20 | 5 |

### ❌ `medium_customers_per_city` — How many customers are there in each city? Show city and count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, aggregation
- **Outcome:** wrong_result — row count mismatch: expected 597, got 600
- **Efficiency (model vs gold):** 1.7ms · cost 126 · 176KB I/O · 51KB mem  **vs**  1.1ms · cost 67 · 176KB I/O · 105KB mem

**Gold SQL**
```sql
SELECT ci.city, COUNT(*) AS n FROM customer c JOIN address a ON c.address_id=a.address_id JOIN city ci ON a.city_id=ci.city_id GROUP BY ci.city_id, ci.city
```

**Model SQL**
```sql
SELECT city.city AS city, COALESCE(COUNT(DISTINCT customer.customer_id), 0) AS count FROM city LEFT JOIN address ON city.city_id = address.city_id LEFT JOIN customer ON address.address_id = customer.address_id GROUP BY city.city_id, city.city ORDER BY city.city;
```

**Gold result** (597 rows)
| city | n |
| --- | --- |
| Gorontalo | 1 |
| Botshabelo | 1 |
| Siegen | 1 |
| Klerksdorp | 1 |
| Udaipur | 1 |

**Model result** (600 rows)
| city | count |
| --- | --- |
| Abha | 1 |
| Abu Dhabi | 1 |
| A Corua (La Corua) | 1 |
| Acua | 1 |
| Adana | 1 |

### ❌ `medium_bottom5_films_by_rentals` — Which 5 films have the fewest rentals? Show film title and rental count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 11.3ms · cost 1882 · 1.9MB I/O · 1053KB mem  **vs**  8.5ms · cost 721 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rentals FROM rental r JOIN inventory i ON r.inventory_id=i.inventory_id JOIN film f ON i.film_id=f.film_id GROUP BY f.film_id, f.title ORDER BY rentals ASC LIMIT 5
```

**Model SQL**
```sql
SELECT f.title, COALESCE(COUNT(DISTINCT r.rental_id), 0) AS rental_count FROM film f LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY f.film_id, f.title ORDER BY rental_count ASC LIMIT 5;
```

**Gold result** (5 rows)
| title | rentals |
| --- | --- |
| MIXED DOORS | 4 |
| HARDLY ROBBERS | 4 |
| TRAIN BUNCH | 4 |
| CONSPIRACY SPIRIT | 5 |
| PRIVATE DROP | 5 |

**Model result** (5 rows)
| title | rental_count |
| --- | --- |
| ARK RIDGEMONT | 0 |
| APOLLO TEEN | 0 |
| ARGONAUTS TOWN | 0 |
| ALICE FANTASIA | 0 |
| ARSENIC INDEPENDENCE | 0 |

### ❌ `medium_bottom5_categories_by_revenue` — Which 5 categories have the lowest total revenue? Show category name and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 12.7ms · cost 3036 · 8.3MB I/O · 755KB mem  **vs**  16.3ms · cost 1901 · 2.5MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT cat.name, SUM(p.amount) AS revenue FROM payment p JOIN rental r ON p.rental_id=r.rental_id JOIN inventory i ON r.inventory_id=i.inventory_id JOIN film_category fc ON i.film_id=fc.film_id JOIN category cat ON fc.category_id=cat.category_id GROUP BY cat.category_id, cat.name ORDER BY revenue ASC LIMIT 5
```

**Model SQL**
```sql
WITH all_payments AS (
  SELECT * FROM payment
  UNION ALL
  SELECT * FROM payment_p2022_01
  UNION ALL
  SELECT * FROM payment_p2022_02
  UNION ALL
  SELECT * FROM payment_p2022_03
  UNION ALL
  SELECT * FROM payment_p2022_04
  UNION ALL
  SELECT * FROM payment_p2022_05
  UNION ALL
  SELECT * FROM payment_p2022_06
  UNION ALL
  SELECT * FROM payment_p2022_07
)
SELECT c.name AS category_name, SUM(p.amount) AS total_revenue
FROM category c
JOIN film_category fc ON c.category_id = fc.category_id
JOIN film f ON fc.film_id = f.film_id
JOIN inventory i ON f.film_id = i.film_id
JOIN rental r ON i.inventory_id = r.inventory_id
JOIN all_payments p ON r.rental_id = p.rental_id
GROUP BY c.name
ORDER BY total_revenue ASC, c.name ASC
LIMIT 5
```

**Gold result** (5 rows)
| name | revenue |
| --- | --- |
| Comedy | 9181.93 |
| Drama | 9522.54 |
| Family | 9703.84 |
| Classics | 9708.77 |
| Travel | 9793.98 |

**Model result** (5 rows)
| category_name | total_revenue |
| --- | --- |
| Comedy | 18363.86 |
| Drama | 19045.08 |
| Family | 19407.68 |
| Classics | 19417.54 |
| Travel | 19587.96 |

### ❌ `medium_payments_count_per_staff` — How many payments did each staff member handle? Show staff id and count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** group_by, aggregation
- **Outcome:** wrong_result — row count mismatch: expected 2, got 1500
- **Efficiency (model vs gold):** 9.7ms · cost 949 · 1.9MB I/O · 40KB mem  **vs**  5.3ms · cost 444 · 968KB I/O · 40KB mem

**Gold SQL**
```sql
SELECT staff_id, COUNT(*) AS n FROM payment GROUP BY staff_id
```

**Model SQL**
```sql
SELECT s.staff_id, COALESCE(p.cnt, 0) AS payment_count FROM staff s LEFT JOIN (SELECT staff_id, COUNT(*) AS cnt FROM (SELECT staff_id FROM payment UNION ALL SELECT staff_id FROM payment_p2022_01 UNION ALL SELECT staff_id FROM payment_p2022_02 UNION ALL SELECT staff_id FROM payment_p2022_03 UNION ALL SELECT staff_id FROM payment_p2022_04 UNION ALL SELECT staff_id FROM payment_p2022_05 UNION ALL SELECT staff_id FROM payment_p2022_06 UNION ALL SELECT staff_id FROM payment_p2022_07) u GROUP BY staff_id) p ON s.staff_id = p.staff_id ORDER BY s.staff_id;
```

**Gold result** (2 rows)
| staff_id | n |
| --- | --- |
| 2 | 7992 |
| 1 | 8057 |

**Model result** (1500 rows)
| staff_id | payment_count |
| --- | --- |
| 0 | 0 |
| 1 | 16114 |
| 2 | 15984 |
| 3 | 0 |
| 4 | 0 |

### ❌ `hard_shortest_film_per_category` — For each category, which film is the shortest? Show category name, film title and length.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join
- **Outcome:** wrong_result — row count mismatch: expected 16, got 23
- **Efficiency (model vs gold):** 4.9ms · cost 226 · 56.2MB I/O · 48KB mem  **vs**  3.3ms · cost 387 · 624KB I/O · 211KB mem

**Gold SQL**
```sql
WITH r AS (SELECT cat.name AS category, f.title, f.length, ROW_NUMBER() OVER (PARTITION BY cat.category_id ORDER BY f.length ASC, f.title) AS rn FROM film f JOIN film_category fc ON f.film_id=fc.film_id JOIN category cat ON fc.category_id=cat.category_id) SELECT category, title, length FROM r WHERE rn=1
```

**Model SQL**
```sql
SELECT c.name AS category_name, f.title, f.length
FROM category c
JOIN film_category fc ON c.category_id = fc.category_id
JOIN film f ON fc.film_id = f.film_id
WHERE (c.category_id, f.length) IN (
  SELECT fc2.category_id, MIN(f2.length)
  FROM film_category fc2
  JOIN film f2 ON fc2.film_id = f2.film_id
  GROUP BY fc2.category_id
)
ORDER BY c.name;
```

**Gold result** (16 rows)
| category | title | length |
| --- | --- | --- |
| Action | IRON MOON | 46 |
| Animation | KWAI HOMEWARD | 46 |
| Children | ALIEN CENTER | 46 |
| Classics | CHAMPION FLATLINERS | 51 |
| Comedy | ALIEN CENTER | 46 |

**Model result** (23 rows)
| category_name | title | length |
| --- | --- | --- |
| Action | LABYRINTH LEAGUE | 46 |
| Action | IRON MOON | 46 |
| Animation | KWAI HOMEWARD | 46 |
| Children | ALIEN CENTER | 46 |
| Classics | HALL CASSIDY | 51 |

### ❌ `hard_running_total_monthly_payments` — For the most recent year of payments, show each month and the running cumulative revenue through that month.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, date
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 22.4ms · cost 2271 · 1.9MB I/O · 1771KB mem  **vs**  9.8ms · cost 810 · 1.9MB I/O · 886KB mem

**Gold SQL**
```sql
WITH m AS (SELECT EXTRACT(MONTH FROM payment_date) AS month, SUM(amount) AS rev FROM payment WHERE EXTRACT(YEAR FROM payment_date)=(SELECT MAX(EXTRACT(YEAR FROM payment_date)) FROM payment) GROUP BY month) SELECT month, SUM(rev) OVER (ORDER BY month) AS running_rev FROM m
```

**Model SQL**
```sql
WITH all_payments AS (SELECT amount, payment_date FROM payment UNION ALL SELECT amount, payment_date FROM payment_p2022_01 UNION ALL SELECT amount, payment_date FROM payment_p2022_02 UNION ALL SELECT amount, payment_date FROM payment_p2022_03 UNION ALL SELECT amount, payment_date FROM payment_p2022_04 UNION ALL SELECT amount, payment_date FROM payment_p2022_05 UNION ALL SELECT amount, payment_date FROM payment_p2022_06 UNION ALL SELECT amount, payment_date FROM payment_p2022_07), recent_year AS (SELECT MAX(EXTRACT(YEAR FROM payment_date)) AS yr FROM all_payments), monthly_revenue AS (SELECT EXTRACT(MONTH FROM p.payment_date)::int AS mon, SUM(p.amount) AS monthly_total FROM all_payments p CROSS JOIN recent_year WHERE EXTRACT(YEAR FROM p.payment_date) = recent_year.yr GROUP BY mon) SELECT mon, SUM(monthly_total) OVER (ORDER BY mon) AS cumulative_revenue FROM monthly_revenue ORDER BY mon;
```

**Gold result** (7 rows)
| month | running_rev |
| --- | --- |
| 1 | 3094.78 |
| 2 | 13259.75 |
| 3 | 24673.61 |
| 4 | 35433.13 |
| 5 | 46780.41 |

**Model result** (7 rows)
| mon | cumulative_revenue |
| --- | --- |
| 1 | 6189.56 |
| 2 | 26519.50 |
| 3 | 49347.22 |
| 4 | 70866.26 |
| 5 | 93560.82 |

### ❌ `hard_rank_customers_by_spend` — Rank customers by total amount spent (highest first). Show customer id, total spent and rank.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 14.0ms · cost 995 · 1.8MB I/O · 297KB mem  **vs**  6.8ms · cost 456 · 968KB I/O · 313KB mem

**Gold SQL**
```sql
WITH c AS (SELECT customer_id, SUM(amount) AS spent FROM payment GROUP BY customer_id) SELECT customer_id, spent, RANK() OVER (ORDER BY spent DESC) AS rnk FROM c
```

**Model SQL**
```sql
WITH all_payments AS (SELECT customer_id, amount FROM payment UNION ALL SELECT customer_id, amount FROM payment_p2022_01 UNION ALL SELECT customer_id, amount FROM payment_p2022_02 UNION ALL SELECT customer_id, amount FROM payment_p2022_03 UNION ALL SELECT customer_id, amount FROM payment_p2022_04 UNION ALL SELECT customer_id, amount FROM payment_p2022_05 UNION ALL SELECT customer_id, amount FROM payment_p2022_06) SELECT c.customer_id, COALESCE(SUM(p.amount), 0) AS total_spent, RANK() OVER (ORDER BY COALESCE(SUM(p.amount), 0) DESC) AS rank FROM customer c LEFT JOIN all_payments p ON c.customer_id = p.customer_id GROUP BY c.customer_id ORDER BY rank;
```

**Gold result** (599 rows)
| customer_id | spent | rnk |
| --- | --- | --- |
| 526 | 221.55 | 1 |
| 148 | 216.54 | 2 |
| 144 | 195.58 | 3 |
| 137 | 194.61 | 4 |
| 178 | 194.61 | 4 |

**Model result** (599 rows)
| customer_id | total_spent | rank |
| --- | --- | --- |
| 148 | 415.12 | 1 |
| 526 | 393.20 | 2 |
| 178 | 371.25 | 3 |
| 144 | 364.22 | 4 |
| 137 | 360.29 | 5 |

### ❌ `hard_pct_revenue_per_store` — For each store, show the store id and its percentage share of total revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join
- **Outcome:** wrong_result — row count mismatch: expected 2, got 500
- **Efficiency (model vs gold):** 2.0ms · cost 158 · 320KB I/O · 32KB mem  **vs**  15.9ms · cost 1170 · 2.4MB I/O · 755KB mem

**Gold SQL**
```sql
WITH s AS (SELECT i.store_id, SUM(p.amount) AS rev FROM payment p JOIN rental r ON p.rental_id=r.rental_id JOIN inventory i ON r.inventory_id=i.inventory_id GROUP BY i.store_id) SELECT store_id, 100.0*rev/SUM(rev) OVER () AS pct FROM s
```

**Model SQL**
```sql
WITH store_revenue AS (SELECT c.store_id, SUM(p.amount) AS revenue FROM (SELECT customer_id, amount FROM payment_p2022_01 UNION ALL SELECT customer_id, amount FROM payment_p2022_02) p JOIN customer c ON p.customer_id = c.customer_id GROUP BY c.store_id), total_revenue AS (SELECT SUM(revenue) AS total FROM store_revenue) SELECT s.store_id, COALESCE(sr.revenue, 0) / tr.total * 100 AS percentage_share FROM store s LEFT JOIN store_revenue sr ON s.store_id = sr.store_id CROSS JOIN total_revenue tr ORDER BY s.store_id;
```

**Gold result** (2 rows)
| store_id | pct |
| --- | --- |
| 1 | 49.9725364009498563 |
| 2 | 50.0274635990501437 |

**Model result** (500 rows)
| store_id | percentage_share |
| --- | --- |
| 0 | 0E-24 |
| 1 | 54.45924696921133505500 |
| 2 | 45.54075303078866494500 |
| 3 | 0E-24 |
| 4 | 0E-24 |

### ❌ `hard_customers_below_avg_spend` — Which customers spent less than the average total customer spend? Show customer id and total spent.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, subquery, aggregation
- **Outcome:** wrong_result — row count mismatch: expected 314, got 317
- **Efficiency (model vs gold):** 13.2ms · cost 969 · 1.8MB I/O · 297KB mem  **vs**  4.6ms · cost 453 · 968KB I/O · 313KB mem

**Gold SQL**
```sql
WITH c AS (SELECT customer_id, SUM(amount) AS spent FROM payment GROUP BY customer_id) SELECT customer_id, spent FROM c WHERE spent < (SELECT AVG(spent) FROM c)
```

**Model SQL**
```sql
WITH customer_totals AS (SELECT c.customer_id, COALESCE(SUM(p.amount), 0) AS total_spent FROM customer c LEFT JOIN (SELECT customer_id, amount FROM payment UNION ALL SELECT customer_id, amount FROM payment_p2022_01 UNION ALL SELECT customer_id, amount FROM payment_p2022_02 UNION ALL SELECT customer_id, amount FROM payment_p2022_03 UNION ALL SELECT customer_id, amount FROM payment_p2022_04 UNION ALL SELECT customer_id, amount FROM payment_p2022_05 UNION ALL SELECT customer_id, amount FROM payment_p2022_06) p ON c.customer_id = p.customer_id GROUP BY c.customer_id), avg_spent AS (SELECT AVG(total_spent) AS avg_total FROM customer_totals) SELECT ct.customer_id, ct.total_spent FROM customer_totals ct, avg_spent WHERE ct.total_spent < avg_spent.avg_total ORDER BY ct.customer_id;
```

**Gold result** (314 rows)
| customer_id | spent |
| --- | --- |
| 184 | 90.77 |
| 477 | 109.78 |
| 394 | 84.78 |
| 272 | 98.80 |
| 70 | 80.82 |

**Model result** (317 rows)
| customer_id | total_spent |
| --- | --- |
| 4 | 157.58 |
| 6 | 163.49 |
| 8 | 171.57 |
| 9 | 169.58 |
| 10 | 185.54 |

### ❌ `hard_month_over_month_payments` — For the most recent year of payments, show each month, its revenue and the previous month's revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, date
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 8.3ms · cost 410 · 992KB I/O · 886KB mem  **vs**  14.1ms · cost 810 · 1.9MB I/O · 886KB mem

**Gold SQL**
```sql
WITH m AS (SELECT EXTRACT(MONTH FROM payment_date) AS month, SUM(amount) AS rev FROM payment WHERE EXTRACT(YEAR FROM payment_date)=(SELECT MAX(EXTRACT(YEAR FROM payment_date)) FROM payment) GROUP BY month) SELECT month, rev, LAG(rev) OVER (ORDER BY month) AS prev_rev FROM m
```

**Model SQL**
```sql
WITH latest_year AS (
  SELECT EXTRACT(YEAR FROM MAX(payment_date))::int AS yr FROM payment
),
monthly_revenue AS (
  SELECT 
    EXTRACT(MONTH FROM payment_date)::int AS month,
    SUM(amount) AS revenue
  FROM payment
  WHERE EXTRACT(YEAR FROM payment_date) = (SELECT yr FROM latest_year)
  GROUP BY month
)
SELECT 
  month,
  revenue,
  LAG(revenue) OVER (ORDER BY month) AS prev_month_revenue
FROM monthly_revenue
ORDER BY month;
```

**Gold result** (7 rows)
| month | rev | prev_rev |
| --- | --- | --- |
| 1 | 3094.78 |  |
| 2 | 10164.97 | 3094.78 |
| 3 | 11413.86 | 10164.97 |
| 4 | 10759.52 | 11413.86 |
| 5 | 11347.28 | 10759.52 |

**Model result** (7 rows)
| month | revenue | prev_month_revenue |
| --- | --- | --- |
| 1 | 3094.78 |  |
| 2 | 10164.97 | 3094.78 |
| 3 | 11413.86 | 10164.97 |
| 4 | 10759.52 | 11413.86 |
| 5 | 11347.28 | 10759.52 |

### ❌ `hard_least_rented_film` — Which film has the fewest rentals? Show the film title and rental count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 7.4ms · cost 710 · 1.9MB I/O · 243KB mem  **vs**  8.9ms · cost 710 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rentals FROM rental r JOIN inventory i ON r.inventory_id=i.inventory_id JOIN film f ON i.film_id=f.film_id GROUP BY f.film_id, f.title ORDER BY rentals ASC, f.title LIMIT 1
```

**Model SQL**
```sql
SELECT f.title, COUNT(r.rental_id) AS rental_count FROM film f LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY f.film_id, f.title ORDER BY rental_count ASC, f.film_id ASC LIMIT 1;
```

**Gold result** (1 rows)
| title | rentals |
| --- | --- |
| HARDLY ROBBERS | 4 |

**Model result** (1 rows)
| title | rental_count |
| --- | --- |
| ALICE FANTASIA | 0 |

## Passes (showing 8 of 105)

### ✅ `easy_count_films` — How many films are there in total?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** 0.1ms · cost 77 · 512KB I/O  **vs**  0.3ms · cost 77 · 512KB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS film_count FROM film
```

**Model SQL**
```sql
SELECT COUNT(*) FROM film;
```

**Gold result** (1 rows)
| film_count |
| --- |
| 1000 |

**Model result** (1 rows)
| count |
| --- |
| 1000 |

### ✅ `easy_count_customers` — How many customers are there?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** 0.1ms · cost 16 · 72KB I/O  **vs**  0.1ms · cost 16 · 72KB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS customer_count FROM customer
```

**Model SQL**
```sql
SELECT COUNT(*) AS customer_count FROM customer;
```

**Gold result** (1 rows)
| customer_count |
| --- |
| 599 |

**Model result** (1 rows)
| customer_count |
| --- |
| 599 |

### ✅ `easy_count_actors` — How many actors are there?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** 0.1ms · cost 5 · 16KB I/O  **vs**  0.1ms · cost 5 · 16KB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS actor_count FROM actor
```

**Model SQL**
```sql
SELECT COUNT(*) FROM actor;
```

**Gold result** (1 rows)
| actor_count |
| --- |
| 200 |

**Model result** (1 rows)
| count |
| --- |
| 200 |

### ✅ `easy_count_rentals` — How many rentals have there been in total?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** 2.3ms · cost 351 · 1.2MB I/O  **vs**  2.5ms · cost 351 · 1.2MB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS rental_count FROM rental
```

**Model SQL**
```sql
SELECT COUNT(*) AS total_rentals FROM rental;
```

**Gold result** (1 rows)
| rental_count |
| --- |
| 16044 |

**Model result** (1 rows)
| total_rentals |
| --- |
| 16044 |

### ✅ `easy_count_payments` — How many payments are recorded?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** 3.9ms · cost 402 · 968KB I/O  **vs**  3.3ms · cost 402 · 968KB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS payment_count FROM payment
```

**Model SQL**
```sql
SELECT COUNT(*) AS payment_count FROM payment;
```

**Gold result** (1 rows)
| payment_count |
| --- |
| 16049 |

**Model result** (1 rows)
| payment_count |
| --- |
| 16049 |

### ✅ `easy_count_categories` — How many film categories are there?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** 0.0ms · cost 24 · 8KB I/O  **vs**  0.0ms · cost 24 · 8KB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS category_count FROM category
```

**Model SQL**
```sql
SELECT COUNT(*) FROM category;
```

**Gold result** (1 rows)
| category_count |
| --- |
| 16 |

**Model result** (1 rows)
| count |
| --- |
| 16 |

### ✅ `easy_count_stores` — How many stores are there?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** 0.1ms · cost 10 · 32KB I/O  **vs**  0.1ms · cost 10 · 32KB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS store_count FROM store
```

**Model SQL**
```sql
SELECT COUNT(*) AS store_count FROM store;
```

**Gold result** (1 rows)
| store_count |
| --- |
| 500 |

**Model result** (1 rows)
| store_count |
| --- |
| 500 |

### ✅ `easy_count_staff` — How many staff members are there?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** 0.2ms · cost 50 · 248KB I/O  **vs**  0.3ms · cost 50 · 248KB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS staff_count FROM staff
```

**Model SQL**
```sql
SELECT COUNT(*) FROM staff;
```

**Gold result** (1 rows)
| staff_count |
| --- |
| 1500 |

**Model result** (1 rows)
| count |
| --- |
| 1500 |
