# Text-to-SQL Benchmark — deepseek-v4-pro on pagila

Provider `openai_compatible` · dialect `postgres` · 1 run(s)/case

## Summary

- **Cases:** 150 · **Execution accuracy:** 76.0%
- **By difficulty:** easy 96% · medium 68% · hard 64%
- **Median latency:** 8894 ms · **Failures:** 36
- **Efficiency:** median model/gold execution-time ratio 0.95× over 149 profiled case(s) (1.0× = as fast as the hand-written SQL).

## Failures (36)

### ❌ `easy_total_payment_amount` — What is the total of all payment amounts?

- **Difficulty:** easy · **Pass rate:** 0% (1 runs) · **Tags:** aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 7.9ms · cost 804 · 1.9MB I/O  **vs**  4.0ms · cost 402 · 968KB I/O

**Gold SQL**
```sql
SELECT SUM(amount) AS total_amount FROM payment
```

**Model SQL**
```sql
SELECT COALESCE(SUM(amount), 0) AS total_payments FROM (SELECT amount FROM payment UNION ALL SELECT amount FROM payment_p2022_01 UNION ALL SELECT amount FROM payment_p2022_02 UNION ALL SELECT amount FROM payment_p2022_03 UNION ALL SELECT amount FROM payment_p2022_04 UNION ALL SELECT amount FROM payment_p2022_05 UNION ALL SELECT amount FROM payment_p2022_06 UNION ALL SELECT amount FROM payment_p2022_07) AS all_payments
```

**Gold result** (1 rows)
| total_amount |
| --- |
| 67416.51 |

**Model result** (1 rows)
| total_payments |
| --- |
| 134833.02 |

### ❌ `easy_active_customers` — List the first and last names of active customers.

- **Difficulty:** easy · **Pass rate:** 0% (1 runs) · **Tags:** filter
- **Outcome:** wrong_result — row count mismatch: expected 584, got 599
- **Efficiency (model vs gold):** 0.2ms · cost 15 · 72KB I/O  **vs**  0.2ms · cost 16 · 72KB I/O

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

### ❌ `medium_total_paid_per_customer` — What is the total amount paid by each customer? Show the customer id and total.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 14.0ms · cost 957 · 1.8MB I/O · 297KB mem  **vs**  6.7ms · cost 444 · 968KB I/O · 313KB mem

**Gold SQL**
```sql
SELECT customer_id, SUM(amount) AS total FROM payment GROUP BY customer_id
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
)
SELECT c.customer_id, COALESCE(SUM(p.amount), 0) AS total_amount
FROM customer c
LEFT JOIN all_payments p ON c.customer_id = p.customer_id
GROUP BY c.customer_id
ORDER BY c.customer_id;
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
| 1 | 218.43 |
| 2 | 257.46 |
| 3 | 254.51 |
| 4 | 157.58 |
| 5 | 282.27 |

### ❌ `medium_rentals_per_store` — How many rentals came from each store? Show the store id and rental count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 2, got 500
- **Efficiency (model vs gold):** 7.5ms · cost 652 · 1.4MB I/O · 243KB mem  **vs**  5.7ms · cost 566 · 1.4MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT i.store_id, COUNT(*) AS rental_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id GROUP BY i.store_id
```

**Model SQL**
```sql
SELECT s.store_id, COUNT(r.rental_id) AS rental_count FROM store s LEFT JOIN inventory i ON s.store_id = i.store_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY s.store_id ORDER BY s.store_id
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
- **Efficiency (model vs gold):** 11.3ms · cost 1887 · 1.9MB I/O · 1051KB mem  **vs**  8.5ms · cost 726 · 1.9MB I/O · 243KB mem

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

### ❌ `medium_payments_by_month_recent_year` — For the most recent year of payments, how many payments were there in each month? Show the month and count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, group_by, date, subquery
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 21.3ms · cost 2250 · 1.8MB I/O · 1699KB mem  **vs**  9.0ms · cost 809 · 1.9MB I/O · 385KB mem

**Gold SQL**
```sql
SELECT EXTRACT(MONTH FROM payment_date) AS month, COUNT(*) AS count FROM payment WHERE EXTRACT(YEAR FROM payment_date) = (SELECT MAX(EXTRACT(YEAR FROM payment_date)) FROM payment) GROUP BY EXTRACT(MONTH FROM payment_date)
```

**Model SQL**
```sql
WITH payment_sources AS (
    SELECT payment_date FROM payment
    UNION ALL
    SELECT payment_date FROM payment_p2022_01
    UNION ALL
    SELECT payment_date FROM payment_p2022_02
    UNION ALL
    SELECT payment_date FROM payment_p2022_03
    UNION ALL
    SELECT payment_date FROM payment_p2022_04
    UNION ALL
    SELECT payment_date FROM payment_p2022_05
    UNION ALL
    SELECT payment_date FROM payment_p2022_06
),
most_recent_year AS (
    SELECT EXTRACT(YEAR FROM payment_date) AS pay_year
    FROM payment_sources
    ORDER BY pay_year DESC
    LIMIT 1
)
SELECT
    EXTRACT(MONTH FROM ps.payment_date)::integer AS month,
    COUNT(*) AS payment_count
FROM payment_sources ps
JOIN most_recent_year y ON EXTRACT(YEAR FROM ps.payment_date) = y.pay_year
GROUP BY EXTRACT(MONTH FROM ps.payment_date)
ORDER BY month;
```

**Gold result** (7 rows)
| month | count |
| --- | --- |
| 1 | 723 |
| 2 | 2401 |
| 3 | 2713 |
| 4 | 2547 |
| 5 | 2677 |

**Model result** (7 rows)
| month | payment_count |
| --- | --- |
| 1 | 1446 |
| 2 | 4802 |
| 3 | 5426 |
| 4 | 5094 |
| 5 | 5354 |

### ❌ `medium_customers_per_country` — How many customers are in each country? Show the country and customer count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 108, got 109
- **Efficiency (model vs gold):** 1.5ms · cost 97 · 184KB I/O · 44KB mem  **vs**  1.1ms · cost 67 · 184KB I/O · 32KB mem

**Gold SQL**
```sql
SELECT co.country, COUNT(*) AS customer_count FROM customer cu JOIN address a ON cu.address_id = a.address_id JOIN city ci ON a.city_id = ci.city_id JOIN country co ON ci.country_id = co.country_id GROUP BY co.country_id, co.country
```

**Model SQL**
```sql
SELECT c.country, COUNT(DISTINCT cu.customer_id) AS customer_count FROM country c LEFT JOIN city ct ON c.country_id = ct.country_id LEFT JOIN address a ON ct.city_id = a.city_id LEFT JOIN customer cu ON a.address_id = cu.address_id GROUP BY c.country ORDER BY c.country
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

### ❌ `medium_revenue_per_store` — What is the total payment revenue per store? Show the store id and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 12.1ms · cost 1258 · 2.4MB I/O · 755KB mem  **vs**  6.7ms · cost 555 · 1.2MB I/O · 75KB mem

**Gold SQL**
```sql
SELECT s.store_id, SUM(p.amount) AS revenue FROM payment p JOIN staff s ON p.staff_id = s.staff_id GROUP BY s.store_id
```

**Model SQL**
```sql
SELECT store.store_id, SUM(payment.amount) AS revenue FROM payment JOIN rental ON payment.rental_id = rental.rental_id JOIN inventory ON rental.inventory_id = inventory.inventory_id JOIN store ON inventory.store_id = store.store_id GROUP BY store.store_id ORDER BY store.store_id
```

**Gold result** (2 rows)
| store_id | revenue |
| --- | --- |
| 33 | 33927.04 |
| 25 | 33489.47 |

**Model result** (2 rows)
| store_id | revenue |
| --- | --- |
| 1 | 33689.74 |
| 2 | 33726.77 |

### ❌ `medium_customers_per_store` — How many customers belong to each store? Show the store id and customer count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 2, got 500
- **Efficiency (model vs gold):** 1.4ms · cost 69 · 104KB I/O · 74KB mem  **vs**  0.3ms · cost 18 · 72KB I/O · 24KB mem

**Gold SQL**
```sql
SELECT store_id, COUNT(*) AS customer_count FROM customer GROUP BY store_id
```

**Model SQL**
```sql
SELECT s.store_id, COALESCE(COUNT(DISTINCT c.customer_id), 0) AS customer_count
FROM store s
LEFT JOIN customer c ON s.store_id = c.store_id
GROUP BY s.store_id
ORDER BY s.store_id
```

**Gold result** (2 rows)
| store_id | customer_count |
| --- | --- |
| 1 | 326 |
| 2 | 273 |

**Model result** (500 rows)
| store_id | customer_count |
| --- | --- |
| 0 | 0 |
| 1 | 326 |
| 2 | 273 |
| 3 | 0 |
| 4 | 0 |

### ❌ `medium_rentals_per_staff` — How many rentals did each staff member process? Show the staff id and rental count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 2, got 1500
- **Efficiency (model vs gold):** 8.9ms · cost 596 · 1.4MB I/O · 193KB mem  **vs**  4.7ms · cost 391 · 1.2MB I/O · 24KB mem

**Gold SQL**
```sql
SELECT staff_id, COUNT(*) AS rental_count FROM rental GROUP BY staff_id
```

**Model SQL**
```sql
SELECT s.staff_id, COUNT(r.rental_id) AS rental_count FROM staff s LEFT JOIN rental r ON s.staff_id = r.staff_id GROUP BY s.staff_id ORDER BY s.staff_id
```

**Gold result** (2 rows)
| staff_id | rental_count |
| --- | --- |
| 1 | 8040 |
| 2 | 8004 |

**Model result** (1500 rows)
| staff_id | rental_count |
| --- | --- |
| 0 | 0 |
| 1 | 8040 |
| 2 | 8004 |
| 3 | 0 |
| 4 | 0 |

### ❌ `medium_top10_cities_by_customers` — Show the top 10 cities by number of customers, highest first, with the city name and customer count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — row 2 differs from the expected result
- **Efficiency (model vs gold):** 1.7ms · cost 109 · 176KB I/O · 44KB mem  **vs**  1.0ms · cost 80 · 176KB I/O · 105KB mem

**Gold SQL**
```sql
SELECT ci.city, COUNT(*) AS customer_count FROM customer cu JOIN address a ON cu.address_id = a.address_id JOIN city ci ON a.city_id = ci.city_id GROUP BY ci.city_id, ci.city ORDER BY customer_count DESC LIMIT 10
```

**Model SQL**
```sql
SELECT c.city, COUNT(DISTINCT cu.customer_id) AS customer_count FROM city c JOIN address a ON c.city_id = a.city_id JOIN customer cu ON a.address_id = cu.address_id GROUP BY c.city ORDER BY customer_count DESC, c.city ASC LIMIT 10
```

**Gold result** (10 rows)
| city | customer_count |
| --- | --- |
| Aurora | 2 |
| London | 2 |
| Siegen | 1 |
| Udaipur | 1 |
| Balurghat | 1 |

**Model result** (10 rows)
| city | customer_count |
| --- | --- |
| Aurora | 2 |
| London | 2 |
| Abha | 1 |
| Abu Dhabi | 1 |
| A Corua (La Corua) | 1 |

### ❌ `medium_inventory_per_store` — How many inventory items does each store hold? Show the store id and inventory count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 2, got 500
- **Efficiency (model vs gold):** 2.9ms · cost 131 · 272KB I/O · 73KB mem  **vs**  2.0ms · cost 99 · 240KB I/O · 24KB mem

**Gold SQL**
```sql
SELECT store_id, COUNT(*) AS inventory_count FROM inventory GROUP BY store_id
```

**Model SQL**
```sql
SELECT s.store_id, COUNT(i.inventory_id) AS inventory_count FROM store s LEFT JOIN inventory i ON s.store_id = i.store_id GROUP BY s.store_id
```

**Gold result** (2 rows)
| store_id | inventory_count |
| --- | --- |
| 1 | 2270 |
| 2 | 2311 |

**Model result** (500 rows)
| store_id | inventory_count |
| --- | --- |
| 87 | 0 |
| 184 | 0 |
| 477 | 0 |
| 273 | 0 |
| 394 | 0 |

### ❌ `medium_revenue_per_staff` — What is the total payment revenue handled by each staff member? Show the first name, last name and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 2, got 1500
- **Efficiency (model vs gold):** 13.3ms · cost 1064 · 2.0MB I/O · 833KB mem  **vs**  7.2ms · cost 568 · 1.2MB I/O · 92KB mem

**Gold SQL**
```sql
SELECT s.first_name, s.last_name, SUM(p.amount) AS revenue FROM payment p JOIN staff s ON p.staff_id = s.staff_id GROUP BY s.staff_id, s.first_name, s.last_name
```

**Model SQL**
```sql
SELECT s.staff_id, s.first_name, s.last_name, COALESCE(SUM(p.amount), 0) AS revenue
FROM staff s
LEFT JOIN (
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
) p ON s.staff_id = p.staff_id
GROUP BY s.staff_id, s.first_name, s.last_name
ORDER BY s.staff_id
```

**Gold result** (2 rows)
| first_name | last_name | revenue |
| --- | --- | --- |
| Lavone | O'Reilly | 33927.04 |
| Warner | Hudson | 33489.47 |

**Model result** (1500 rows)
| staff_id | first_name | last_name | revenue |
| --- | --- | --- | --- |
| 0 | Tisha | DuBuque | 0 |
| 1 | Warner | Hudson | 62298.57 |
| 2 | Lavone | O'Reilly | 62821.80 |
| 3 | Louie | Walter | 0 |
| 4 | Domenica | Armstrong | 0 |

### ❌ `medium_top5_films_by_revenue` — Show the top 5 films by total payment revenue, highest first, with the title and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by, order_by, limit
- **Outcome:** wrong_result — row 0 differs from the expected result
- **Efficiency (model vs gold):** 16.9ms · cost 1814 · 3.7MB I/O · 755KB mem  **vs**  11.9ms · cost 1328 · 2.9MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT f.title, SUM(p.amount) AS revenue FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.film_id, f.title ORDER BY revenue DESC LIMIT 5
```

**Model SQL**
```sql
WITH all_payments AS (SELECT rental_id, amount FROM payment UNION ALL SELECT rental_id, amount FROM payment_p2022_01 UNION ALL SELECT rental_id, amount FROM payment_p2022_02 UNION ALL SELECT rental_id, amount FROM payment_p2022_03 UNION ALL SELECT rental_id, amount FROM payment_p2022_04 UNION ALL SELECT rental_id, amount FROM payment_p2022_05 UNION ALL SELECT rental_id, amount FROM payment_p2022_06) SELECT f.title, SUM(p.amount) AS revenue FROM film f JOIN inventory i ON f.film_id = i.film_id JOIN rental r ON i.inventory_id = r.inventory_id JOIN all_payments p ON r.rental_id = p.rental_id GROUP BY f.film_id, f.title ORDER BY revenue DESC LIMIT 5;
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
| title | revenue |
| --- | --- |
| WIFE TURN | 439.39 |
| TELEGRAPH VOYAGE | 413.52 |
| ZORRO ARK | 402.41 |
| GOODFELLAS SALUTE | 391.42 |
| TORQUE BOUND | 387.46 |

### ❌ `medium_count_rentals_per_film` — How many times has each film been rented? Show the film title and rental count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 958, got 1000
- **Efficiency (model vs gold):** 11.6ms · cost 1918 · 1.9MB I/O · 1053KB mem  **vs**  7.9ms · cost 705 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rental_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.film_id, f.title
```

**Model SQL**
```sql
SELECT f.title, COALESCE(COUNT(DISTINCT r.rental_id), 0) AS rental_count FROM film f LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY f.film_id, f.title ORDER BY f.title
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
| ACADEMY DINOSAUR | 23 |
| ACE GOLDFINGER | 7 |
| ADAPTATION HOLES | 12 |
| AFFAIR PREJUDICE | 23 |
| AFRICAN EGG | 12 |

### ❌ `hard_customers_above_avg_spend` — Which customers have spent more than the average total spend per customer? Show the customer id and their total spend.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, subquery, aggregation
- **Outcome:** wrong_result — row count mismatch: expected 285, got 282
- **Efficiency (model vs gold):** 4.7ms · cost 831 · 1.8MB I/O · 313KB mem  **vs**  5.8ms · cost 453 · 968KB I/O · 313KB mem

**Gold SQL**
```sql
WITH customer_spend AS (SELECT customer_id, SUM(amount) AS total FROM payment GROUP BY customer_id) SELECT customer_id, total FROM customer_spend WHERE total > (SELECT AVG(total) FROM customer_spend)
```

**Model SQL**
```sql
WITH customer_total AS (SELECT customer_id, SUM(amount) AS total_spend FROM (SELECT customer_id, amount FROM payment UNION ALL SELECT customer_id, amount FROM payment_p2022_01 UNION ALL SELECT customer_id, amount FROM payment_p2022_02 UNION ALL SELECT customer_id, amount FROM payment_p2022_03 UNION ALL SELECT customer_id, amount FROM payment_p2022_04 UNION ALL SELECT customer_id, amount FROM payment_p2022_05 UNION ALL SELECT customer_id, amount FROM payment_p2022_06) AS all_payments GROUP BY customer_id) SELECT customer_id, total_spend FROM customer_total WHERE total_spend > (SELECT AVG(total_spend) FROM customer_total);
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
| 87 | 264.45 |
| 273 | 300.34 |
| 550 | 304.40 |
| 51 | 258.39 |
| 406 | 213.43 |

### ❌ `hard_films_never_rented` — List the titles of films that have never been rented.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** subquery, anti_join
- **Outcome:** wrong_result — row count mismatch: expected 42, got 43
- **Efficiency (model vs gold):** 7.0ms · cost 614 · 1.9MB I/O · 243KB mem  **vs**  7.4ms · cost 767 · 1.9MB I/O · 693KB mem

**Gold SQL**
```sql
SELECT f.title FROM film f WHERE NOT EXISTS (SELECT 1 FROM inventory i JOIN rental r ON i.inventory_id = r.inventory_id WHERE i.film_id = f.film_id)
```

**Model SQL**
```sql
SELECT DISTINCT f.title FROM film f LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id WHERE r.rental_id IS NULL ORDER BY f.title;
```

**Gold result** (42 rows)
| title |
| --- |
| ALICE FANTASIA |
| APOLLO TEEN |
| ARGONAUTS TOWN |
| ARK RIDGEMONT |
| ARSENIC INDEPENDENCE |

**Model result** (43 rows)
| title |
| --- |
| ACADEMY DINOSAUR |
| ALICE FANTASIA |
| APOLLO TEEN |
| ARGONAUTS TOWN |
| ARK RIDGEMONT |

### ❌ `hard_revenue_share_per_category` — For each category, show the category name, its total payment revenue, and that revenue as a percentage of overall revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** window, join, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 16.9ms · cost 2830 · 4.9MB I/O · 755KB mem  **vs**  14.7ms · cost 1902 · 2.5MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT cat.name, SUM(p.amount) AS revenue, 100.0 * SUM(p.amount) / SUM(SUM(p.amount)) OVER () AS revenue_percentage FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film_category fc ON i.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id GROUP BY cat.category_id, cat.name
```

**Model SQL**
```sql
SELECT c.name AS category_name, COALESCE(SUM(p.amount), 0) AS total_revenue, CASE WHEN (SELECT SUM(amount) FROM payment) > 0 THEN ROUND((COALESCE(SUM(p.amount), 0) * 100.0) / (SELECT SUM(amount) FROM payment), 2) ELSE 0 END AS revenue_percentage FROM category c LEFT JOIN film_category fc ON c.category_id = fc.category_id LEFT JOIN film f ON fc.film_id = f.film_id LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id LEFT JOIN payment p ON r.rental_id = p.rental_id GROUP BY c.category_id, c.name ORDER BY c.name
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
| Action | 10289.60 | 15.26 |
| Animation | 10369.55 | 15.38 |
| Children | 10437.05 | 15.48 |
| Classics | 9708.77 | 14.40 |
| Comedy | 9181.93 | 13.62 |

### ❌ `hard_staff_above_avg_revenue` — Which staff members handled more revenue than the average staff member? Show the first name, last name and revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, subquery, join, aggregation
- **Outcome:** wrong_result — row count mismatch: expected 1, got 2
- **Efficiency (model vs gold):** 9.9ms · cost 674 · 1.2MB I/O · 833KB mem  **vs**  6.1ms · cost 518 · 1.2MB I/O · 40KB mem

**Gold SQL**
```sql
WITH staff_revenue AS (SELECT staff_id, SUM(amount) AS revenue FROM payment GROUP BY staff_id) SELECT s.first_name, s.last_name, sr.revenue FROM staff_revenue sr JOIN staff s ON sr.staff_id = s.staff_id WHERE sr.revenue > (SELECT AVG(revenue) FROM staff_revenue)
```

**Model SQL**
```sql
WITH staff_revenue AS (SELECT s.staff_id, s.first_name, s.last_name, COALESCE(SUM(p.amount), 0) AS revenue FROM staff s LEFT JOIN payment p ON s.staff_id = p.staff_id GROUP BY s.staff_id, s.first_name, s.last_name), avg_revenue AS (SELECT AVG(revenue) AS avg_rev FROM staff_revenue) SELECT sr.first_name, sr.last_name, sr.revenue FROM staff_revenue sr, avg_revenue WHERE sr.revenue > avg_revenue.avg_rev ORDER BY sr.revenue DESC, sr.staff_id;
```

**Gold result** (1 rows)
| first_name | last_name | revenue |
| --- | --- | --- |
| Lavone | O'Reilly | 33927.04 |

**Model result** (2 rows)
| first_name | last_name | revenue |
| --- | --- | --- |
| Lavone | O'Reilly | 33927.04 |
| Warner | Hudson | 33489.47 |

### ❌ `hard_top5_customers_by_rentals` — Show the top 5 customers by number of rentals, highest first, with first name, last name and rental count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — row 2 differs from the expected result
- **Efficiency (model vs gold):** 10.7ms · cost 1632 · 1.2MB I/O · 1023KB mem  **vs**  5.6ms · cost 472 · 1.2MB I/O · 105KB mem

**Gold SQL**
```sql
SELECT c.first_name, c.last_name, COUNT(*) AS rental_count FROM rental r JOIN customer c ON r.customer_id = c.customer_id GROUP BY c.customer_id, c.first_name, c.last_name ORDER BY rental_count DESC LIMIT 5
```

**Model SQL**
```sql
SELECT c.first_name, c.last_name, COUNT(DISTINCT r.rental_id) AS rental_count FROM customer c JOIN rental r ON c.customer_id = r.customer_id GROUP BY c.customer_id, c.first_name, c.last_name ORDER BY rental_count DESC LIMIT 5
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
| first_name | last_name | rental_count |
| --- | --- | --- |
| ELEANOR | HUNT | 46 |
| KARL | SEAL | 45 |
| CLARA | SHAW | 42 |
| MARCIA | DEAN | 42 |
| TAMMY | SANDERS | 41 |

### ❌ `hard_avg_payment_per_customer_country` — What is the average customer total spend per country? Show the country and the average of customer total spends.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, join, aggregation, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 8.6ms · cost 745 · 1.6MB I/O · 313KB mem  **vs**  7.6ms · cost 510 · 1.1MB I/O · 313KB mem

**Gold SQL**
```sql
WITH customer_totals AS (SELECT p.customer_id, SUM(p.amount) AS total FROM payment p GROUP BY p.customer_id) SELECT co.country, AVG(ct.total) AS avg_total FROM customer_totals ct JOIN customer cu ON ct.customer_id = cu.customer_id JOIN address a ON cu.address_id = a.address_id JOIN city ci ON a.city_id = ci.city_id JOIN country co ON ci.country_id = co.country_id GROUP BY co.country_id, co.country
```

**Model SQL**
```sql
WITH customer_total AS (SELECT customer_id, SUM(amount) AS total_spend FROM (SELECT customer_id, amount FROM payment UNION ALL SELECT customer_id, amount FROM payment_p2022_01 UNION ALL SELECT customer_id, amount FROM payment_p2022_02 UNION ALL SELECT customer_id, amount FROM payment_p2022_03 UNION ALL SELECT customer_id, amount FROM payment_p2022_04) AS all_payments GROUP BY customer_id) SELECT c.country, AVG(ct.total_spend) AS avg_customer_spend FROM customer_total ct JOIN customer cust ON ct.customer_id = cust.customer_id JOIN address a ON cust.address_id = a.address_id JOIN city ci ON a.city_id = ci.city_id JOIN country c ON ci.country_id = c.country_id GROUP BY c.country ORDER BY c.country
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
| country | avg_customer_spend |
| --- | --- |
| Afghanistan | 106.7300000000000000 |
| Algeria | 191.2100000000000000 |
| American Samoa | 110.6800000000000000 |
| Angola | 168.0900000000000000 |
| Anguilla | 174.4400000000000000 |

### ❌ `hard_monthly_revenue_recent_year` — For the most recent year of payments, what is the total revenue in each month? Show the month and revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, group_by, date, subquery
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 16.8ms · cost 2337 · 1.9MB I/O · 1771KB mem  **vs**  8.3ms · cost 809 · 1.9MB I/O · 886KB mem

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
)
SELECT 
  EXTRACT(MONTH FROM payment_date) AS month,
  SUM(amount) AS revenue
FROM all_payments
WHERE EXTRACT(YEAR FROM payment_date) = (
  SELECT MAX(EXTRACT(YEAR FROM payment_date)) FROM all_payments
)
GROUP BY month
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
- **Efficiency (model vs gold):** 3.7ms · cost 2064 · 368KB I/O · 913KB mem  **vs**  2.9ms · cost 767 · 368KB I/O · 369KB mem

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
        COUNT(fa.film_id) AS film_count
    FROM category c
    JOIN film_category fc ON c.category_id = fc.category_id
    JOIN film_actor fa ON fc.film_id = fa.film_id
    JOIN actor a ON fa.actor_id = a.actor_id
    GROUP BY c.category_id, c.name, a.actor_id, a.first_name, a.last_name
),
ranked AS (
    SELECT 
        category_name,
        first_name,
        last_name,
        film_count,
        ROW_NUMBER() OVER (PARTITION BY category_id ORDER BY film_count DESC, actor_id ASC) AS rn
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

### ❌ `hard_revenue_rank_per_store` — Rank stores by total payment revenue, highest first. Show the store id and revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by, order_by
- **Outcome:** no_sql — model produced no SQL
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT s.store_id, SUM(p.amount) AS revenue FROM payment p JOIN staff s ON p.staff_id = s.staff_id GROUP BY s.store_id ORDER BY revenue DESC
```

**Model SQL**
```sql
-- (model produced no SQL)
```

**Gold result** (? rows)
_(no rows)_

**Model result** (? rows)
_(no rows)_

### ❌ `hard_most_popular_category_per_store` — For each store, which film category was rented the most times? Show the store id, category name and rental count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join, aggregation
- **Outcome:** wrong_result — row count mismatch: expected 2, got 500
- **Efficiency (model vs gold):** 28.7ms · cost 7922 · 1.5MB I/O · 2809KB mem  **vs**  8.1ms · cost 1326 · 1.5MB I/O · 261KB mem

**Gold SQL**
```sql
WITH store_category AS (SELECT i.store_id, fc.category_id, COUNT(*) AS rental_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film_category fc ON i.film_id = fc.film_id GROUP BY i.store_id, fc.category_id), ranked AS (SELECT store_id, category_id, rental_count, ROW_NUMBER() OVER (PARTITION BY store_id ORDER BY rental_count DESC) AS rn FROM store_category) SELECT r.store_id, cat.name, r.rental_count FROM ranked r JOIN category cat ON r.category_id = cat.category_id WHERE r.rn = 1
```

**Model SQL**
```sql
WITH rental_counts AS (SELECT s.store_id, c.name AS category_name, COUNT(DISTINCT r.rental_id) AS rental_count FROM store s LEFT JOIN inventory i ON s.store_id = i.store_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id LEFT JOIN film_category fc ON i.film_id = fc.film_id LEFT JOIN category c ON fc.category_id = c.category_id GROUP BY s.store_id, c.name), ranked AS (SELECT store_id, category_name, rental_count, ROW_NUMBER() OVER (PARTITION BY store_id ORDER BY rental_count DESC, category_name) AS rn FROM rental_counts) SELECT store_id, category_name, rental_count FROM ranked WHERE rn = 1 ORDER BY store_id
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
- **Efficiency (model vs gold):** 21.1ms · cost 3232 · 3.8MB I/O · 755KB mem  **vs**  11.0ms · cost 1299 · 2.9MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT f.rating, SUM(p.amount) AS revenue, 100.0 * SUM(p.amount) / SUM(SUM(p.amount)) OVER () AS revenue_percentage FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.rating
```

**Model SQL**
```sql
WITH payment_union AS (
  SELECT amount, rental_id FROM payment
  UNION ALL
  SELECT amount, rental_id FROM payment_p2022_01
  UNION ALL
  SELECT amount, rental_id FROM payment_p2022_02
  UNION ALL
  SELECT amount, rental_id FROM payment_p2022_03
  UNION ALL
  SELECT amount, rental_id FROM payment_p2022_04
  UNION ALL
  SELECT amount, rental_id FROM payment_p2022_05
  UNION ALL
  SELECT amount, rental_id FROM payment_p2022_06
  UNION ALL
  SELECT amount, rental_id FROM payment_p2022_07
),
rating_revenue AS (
  SELECT f.rating, COALESCE(SUM(p.amount), 0) AS total_revenue
  FROM film f
  LEFT JOIN inventory i ON f.film_id = i.film_id
  LEFT JOIN rental r ON i.inventory_id = r.inventory_id
  LEFT JOIN payment_union p ON r.rental_id = p.rental_id
  GROUP BY f.rating
),
overall_total AS (
  SELECT SUM(amount) AS overall_revenue FROM payment_union
)
SELECT rr.rating, rr.total_revenue,
       ROUND(rr.total_revenue * 100.0 / ot.overall_revenue, 2) AS percentage
FROM rating_revenue rr, overall_total ot
ORDER BY rr.rating;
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
| rating | total_revenue | percentage |
| --- | --- | --- |
| G | 23328.46 | 17.30 |
| PG | 26675.82 | 19.78 |
| PG-13 | 30518.32 | 22.63 |
| R | 26540.38 | 19.68 |
| NC-17 | 27770.04 | 20.60 |

### ❌ `hard_longest_film_per_category` — For each category, what is the longest film? Show the category name, film title and length.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 2.7ms · cost 387 · 624KB I/O · 222KB mem  **vs**  2.8ms · cost 381 · 624KB I/O · 213KB mem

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
    ROW_NUMBER() OVER (PARTITION BY c.category_id ORDER BY f.length DESC NULLS LAST, f.film_id ASC) AS rn
  FROM category c
  LEFT JOIN film_category fc ON c.category_id = fc.category_id
  LEFT JOIN film f ON fc.film_id = f.film_id
)
SELECT category_name, title, length
FROM ranked_films
WHERE rn = 1
ORDER BY category_name;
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

### ❌ `hard_top_spending_customer_per_country` — For each country, which customer spent the most? Show the country, customer first name, last name and total spend.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join, aggregation
- **Outcome:** wrong_result — row count mismatch: expected 108, got 109
- **Efficiency (model vs gold):** 10.9ms · cost 2620 · 1.1MB I/O · 1041KB mem  **vs**  13.6ms · cost 2723 · 1.1MB I/O · 1041KB mem

**Gold SQL**
```sql
WITH customer_country AS (SELECT cu.customer_id, cu.first_name, cu.last_name, co.country_id, co.country, SUM(p.amount) AS total FROM payment p JOIN customer cu ON p.customer_id = cu.customer_id JOIN address a ON cu.address_id = a.address_id JOIN city ci ON a.city_id = ci.city_id JOIN country co ON ci.country_id = co.country_id GROUP BY cu.customer_id, cu.first_name, cu.last_name, co.country_id, co.country), ranked AS (SELECT country, first_name, last_name, total, ROW_NUMBER() OVER (PARTITION BY country_id ORDER BY total DESC) AS rn FROM customer_country) SELECT country, first_name, last_name, total FROM ranked WHERE rn = 1
```

**Model SQL**
```sql
WITH customer_spend AS (
    SELECT
        co.country_id,
        co.country,
        c.customer_id,
        c.first_name,
        c.last_name,
        COALESCE(SUM(p.amount), 0) AS total_spend
    FROM country co
    LEFT JOIN city ci ON co.country_id = ci.country_id
    LEFT JOIN address a ON ci.city_id = a.city_id
    LEFT JOIN customer c ON a.address_id = c.address_id
    LEFT JOIN payment p ON c.customer_id = p.customer_id
    GROUP BY co.country_id, co.country, c.customer_id, c.first_name, c.last_name
),
ranked AS (
    SELECT *,
        ROW_NUMBER() OVER (PARTITION BY country_id ORDER BY total_spend DESC, customer_id ASC) AS rn
    FROM customer_spend
)
SELECT country, first_name, last_name, total_spend
FROM ranked
WHERE rn = 1
ORDER BY country;
```

**Gold result** (108 rows)
| country | first_name | last_name | total |
| --- | --- | --- | --- |
| Afghanistan | VERA | MCCOY | 67.82 |
| Algeria | JUNE | CARROLL | 173.63 |
| American Samoa | ANTHONY | SCHWAB | 71.80 |
| Angola | CLAUDE | HERZOG | 111.75 |
| Anguilla | BOBBY | BOUDREAU | 106.65 |

**Model result** (109 rows)
| country | first_name | last_name | total_spend |
| --- | --- | --- | --- |
| Afghanistan | VERA | MCCOY | 67.82 |
| Algeria | JUNE | CARROLL | 173.63 |
| American Samoa | ANTHONY | SCHWAB | 71.80 |
| Angola | CLAUDE | HERZOG | 111.75 |
| Anguilla | BOBBY | BOUDREAU | 106.65 |

### ❌ `hard_top5_films_by_actor_count` — Show the 5 films with the most actors, highest first, with the title and actor count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — row 1 differs from the expected result
- **Efficiency (model vs gold):** 4.7ms · cost 592 · 752KB I/O · 420KB mem  **vs**  3.2ms · cost 239 · 752KB I/O · 193KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS actor_count FROM film_actor fa JOIN film f ON fa.film_id = f.film_id GROUP BY f.film_id, f.title ORDER BY actor_count DESC LIMIT 5
```

**Model SQL**
```sql
SELECT f.title, COUNT(DISTINCT fa.actor_id) AS actor_count FROM film f JOIN film_actor fa ON f.film_id = fa.film_id GROUP BY f.film_id, f.title ORDER BY actor_count DESC, f.title ASC LIMIT 5;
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

### ❌ `medium_customers_per_city` — How many customers are there in each city? Show city and count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, aggregation
- **Outcome:** wrong_result — row count mismatch: expected 597, got 600
- **Efficiency (model vs gold):** 1.3ms · cost 97 · 176KB I/O · 46KB mem  **vs**  1.5ms · cost 67 · 176KB I/O · 105KB mem

**Gold SQL**
```sql
SELECT ci.city, COUNT(*) AS n FROM customer c JOIN address a ON c.address_id=a.address_id JOIN city ci ON a.city_id=ci.city_id GROUP BY ci.city_id, ci.city
```

**Model SQL**
```sql
SELECT c.city, COALESCE(COUNT(DISTINCT cu.customer_id), 0) AS customer_count FROM city c LEFT JOIN address a ON c.city_id = a.city_id LEFT JOIN customer cu ON a.address_id = cu.address_id GROUP BY c.city_id, c.city;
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
| city | customer_count |
| --- | --- |
| A Corua (La Corua) | 1 |
| Abha | 1 |
| Abu Dhabi | 1 |
| Acua | 1 |
| Adana | 1 |

### ❌ `medium_bottom5_films_by_rentals` — Which 5 films have the fewest rentals? Show film title and rental count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 7.2ms · cost 721 · 1.9MB I/O · 243KB mem  **vs**  8.1ms · cost 721 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rentals FROM rental r JOIN inventory i ON r.inventory_id=i.inventory_id JOIN film f ON i.film_id=f.film_id GROUP BY f.film_id, f.title ORDER BY rentals ASC LIMIT 5
```

**Model SQL**
```sql
SELECT f.title, COUNT(r.rental_id) AS rental_count FROM film f LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY f.film_id, f.title ORDER BY rental_count ASC LIMIT 5;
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
| CATCH AMISTAD | 0 |
| TREASURE COMMAND | 0 |
| TADPOLE PARK | 0 |
| SKY MIRACLE | 0 |
| MUPPET MILE | 0 |

### ❌ `medium_payments_count_per_staff` — How many payments did each staff member handle? Show staff id and count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** group_by, aggregation
- **Outcome:** wrong_result — row count mismatch: expected 2, got 1500
- **Efficiency (model vs gold):** 9.7ms · cost 647 · 1.2MB I/O · 193KB mem  **vs**  6.0ms · cost 444 · 968KB I/O · 40KB mem

**Gold SQL**
```sql
SELECT staff_id, COUNT(*) AS n FROM payment GROUP BY staff_id
```

**Model SQL**
```sql
SELECT s.staff_id, COUNT(p.payment_id) AS payment_count FROM staff s LEFT JOIN payment p ON s.staff_id = p.staff_id GROUP BY s.staff_id ORDER BY s.staff_id;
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
| 1 | 8057 |
| 2 | 7992 |
| 3 | 0 |
| 4 | 0 |

### ❌ `hard_running_total_monthly_payments` — For the most recent year of payments, show each month and the running cumulative revenue through that month.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, date
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 20.5ms · cost 2339 · 1.9MB I/O · 1771KB mem  **vs**  10.3ms · cost 810 · 1.9MB I/O · 886KB mem

**Gold SQL**
```sql
WITH m AS (SELECT EXTRACT(MONTH FROM payment_date) AS month, SUM(amount) AS rev FROM payment WHERE EXTRACT(YEAR FROM payment_date)=(SELECT MAX(EXTRACT(YEAR FROM payment_date)) FROM payment) GROUP BY month) SELECT month, SUM(rev) OVER (ORDER BY month) AS running_rev FROM m
```

**Model SQL**
```sql
WITH all_payments AS (SELECT payment_date, amount FROM payment UNION ALL SELECT payment_date, amount FROM payment_p2022_01 UNION ALL SELECT payment_date, amount FROM payment_p2022_02 UNION ALL SELECT payment_date, amount FROM payment_p2022_03 UNION ALL SELECT payment_date, amount FROM payment_p2022_04 UNION ALL SELECT payment_date, amount FROM payment_p2022_05 UNION ALL SELECT payment_date, amount FROM payment_p2022_06 UNION ALL SELECT payment_date, amount FROM payment_p2022_07), yearly_payments AS (SELECT payment_date, amount FROM all_payments WHERE EXTRACT(YEAR FROM payment_date) = (SELECT MAX(EXTRACT(YEAR FROM payment_date)) FROM all_payments)), monthly_revenue AS (SELECT EXTRACT(MONTH FROM payment_date) AS month, SUM(amount) AS monthly_revenue FROM yearly_payments GROUP BY EXTRACT(MONTH FROM payment_date)) SELECT month, SUM(monthly_revenue) OVER (ORDER BY month ROWS UNBOUNDED PRECEDING) AS cumulative_revenue FROM monthly_revenue ORDER BY month;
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
| month | cumulative_revenue |
| --- | --- |
| 1 | 6189.56 |
| 2 | 26519.50 |
| 3 | 49347.22 |
| 4 | 70866.26 |
| 5 | 93560.82 |

### ❌ `hard_pct_revenue_per_store` — For each store, show the store id and its percentage share of total revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join
- **Outcome:** wrong_result — row count mismatch: expected 2, got 500
- **Efficiency (model vs gold):** 9.9ms · cost 1075 · 1.6MB I/O · 755KB mem  **vs**  12.4ms · cost 1170 · 2.4MB I/O · 755KB mem

**Gold SQL**
```sql
WITH s AS (SELECT i.store_id, SUM(p.amount) AS rev FROM payment p JOIN rental r ON p.rental_id=r.rental_id JOIN inventory i ON r.inventory_id=i.inventory_id GROUP BY i.store_id) SELECT store_id, 100.0*rev/SUM(rev) OVER () AS pct FROM s
```

**Model SQL**
```sql
WITH all_payments AS (
    SELECT rental_id, amount FROM payment_p2022_01
    UNION ALL
    SELECT rental_id, amount FROM payment_p2022_02
),
store_revenue AS (
    SELECT s.store_id, COALESCE(SUM(p.amount), 0) AS revenue
    FROM store s
    LEFT JOIN inventory i ON s.store_id = i.store_id
    LEFT JOIN rental r ON i.inventory_id = r.inventory_id
    LEFT JOIN all_payments p ON r.rental_id = p.rental_id
    GROUP BY s.store_id
),
total_revenue AS (
    SELECT SUM(amount) AS total FROM all_payments
)
SELECT sr.store_id,
       CASE WHEN tr.total > 0 THEN (sr.revenue * 100.0 / tr.total) ELSE 0 END AS percentage_share
FROM store_revenue sr, total_revenue tr
ORDER BY sr.store_id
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
| 1 | 50.8624974075680160 |
| 2 | 49.1375025924319840 |
| 3 | 0E-24 |
| 4 | 0E-24 |

### ❌ `hard_month_over_month_payments` — For the most recent year of payments, show each month, its revenue and the previous month's revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, date
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 22.2ms · cost 2271 · 1.9MB I/O · 1771KB mem  **vs**  10.0ms · cost 810 · 1.9MB I/O · 886KB mem

**Gold SQL**
```sql
WITH m AS (SELECT EXTRACT(MONTH FROM payment_date) AS month, SUM(amount) AS rev FROM payment WHERE EXTRACT(YEAR FROM payment_date)=(SELECT MAX(EXTRACT(YEAR FROM payment_date)) FROM payment) GROUP BY month) SELECT month, rev, LAG(rev) OVER (ORDER BY month) AS prev_rev FROM m
```

**Model SQL**
```sql
WITH all_payments AS (
    SELECT payment_date, amount FROM payment
    UNION ALL
    SELECT payment_date, amount FROM payment_p2022_01
    UNION ALL
    SELECT payment_date, amount FROM payment_p2022_02
    UNION ALL
    SELECT payment_date, amount FROM payment_p2022_03
    UNION ALL
    SELECT payment_date, amount FROM payment_p2022_04
    UNION ALL
    SELECT payment_date, amount FROM payment_p2022_05
    UNION ALL
    SELECT payment_date, amount FROM payment_p2022_06
    UNION ALL
    SELECT payment_date, amount FROM payment_p2022_07
),
recent_year AS (
    SELECT MAX(EXTRACT(YEAR FROM payment_date)) AS max_year FROM all_payments
),
monthly_revenue AS (
    SELECT 
        EXTRACT(MONTH FROM payment_date)::INT AS month,
        SUM(amount) AS revenue
    FROM all_payments, recent_year
    WHERE EXTRACT(YEAR FROM payment_date) = recent_year.max_year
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
| 1 | 6189.56 |  |
| 2 | 20329.94 | 6189.56 |
| 3 | 22827.72 | 20329.94 |
| 4 | 21519.04 | 22827.72 |
| 5 | 22694.56 | 21519.04 |

### ❌ `hard_least_rented_film` — Which film has the fewest rentals? Show the film title and rental count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — row count mismatch: expected 1, got 42
- **Efficiency (model vs gold):** 11.4ms · cost 1911 · 1.9MB I/O · 1053KB mem  **vs**  8.2ms · cost 710 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rentals FROM rental r JOIN inventory i ON r.inventory_id=i.inventory_id JOIN film f ON i.film_id=f.film_id GROUP BY f.film_id, f.title ORDER BY rentals ASC, f.title LIMIT 1
```

**Model SQL**
```sql
WITH film_rentals AS (
    SELECT f.film_id, f.title, COUNT(DISTINCT r.rental_id) AS rental_count
    FROM film f
    LEFT JOIN inventory i ON f.film_id = i.film_id
    LEFT JOIN rental r ON i.inventory_id = r.inventory_id
    GROUP BY f.film_id, f.title
)
SELECT title, rental_count
FROM film_rentals
WHERE rental_count = (SELECT MIN(rental_count) FROM film_rentals)
ORDER BY title
```

**Gold result** (1 rows)
| title | rentals |
| --- | --- |
| HARDLY ROBBERS | 4 |

**Model result** (42 rows)
| title | rental_count |
| --- | --- |
| ALICE FANTASIA | 0 |
| APOLLO TEEN | 0 |
| ARGONAUTS TOWN | 0 |
| ARK RIDGEMONT | 0 |
| ARSENIC INDEPENDENCE | 0 |

## Passes (showing 8 of 114)

### ✅ `easy_count_films` — How many films are there in total?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** 0.1ms · cost 77 · 512KB I/O  **vs**  0.1ms · cost 77 · 512KB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS film_count FROM film
```

**Model SQL**
```sql
SELECT COUNT(*) FROM film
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
SELECT COUNT(*) FROM actor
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
- **Efficiency (model vs gold):** 2.3ms · cost 351 · 1.2MB I/O  **vs**  2.2ms · cost 351 · 1.2MB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS rental_count FROM rental
```

**Model SQL**
```sql
SELECT COUNT(*) FROM rental
```

**Gold result** (1 rows)
| rental_count |
| --- |
| 16044 |

**Model result** (1 rows)
| count |
| --- |
| 16044 |

### ✅ `easy_count_payments` — How many payments are recorded?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** 3.3ms · cost 402 · 968KB I/O  **vs**  3.6ms · cost 402 · 968KB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS payment_count FROM payment
```

**Model SQL**
```sql
SELECT COUNT(*) FROM payment;
```

**Gold result** (1 rows)
| payment_count |
| --- |
| 16049 |

**Model result** (1 rows)
| count |
| --- |
| 16049 |

### ✅ `easy_count_categories` — How many film categories are there?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** 0.0ms · cost 24 · 8KB I/O  **vs**  0.1ms · cost 24 · 8KB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS category_count FROM category
```

**Model SQL**
```sql
SELECT COUNT(*) AS category_count FROM category;
```

**Gold result** (1 rows)
| category_count |
| --- |
| 16 |

**Model result** (1 rows)
| category_count |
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
SELECT COUNT(*) AS store_count FROM store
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
- **Efficiency (model vs gold):** 0.3ms · cost 50 · 248KB I/O  **vs**  0.3ms · cost 50 · 248KB I/O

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
