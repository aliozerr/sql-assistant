# Text-to-SQL Benchmark — mimo-v2.5-pro on pagila

Provider `openai_compatible` · dialect `postgres` · 1 run(s)/case

## Summary

- **Cases:** 150 · **Execution accuracy:** 80.7%
- **By difficulty:** easy 96% · medium 82% · hard 64%
- **Median latency:** 3758 ms · **Failures:** 29
- **Efficiency:** median model/gold execution-time ratio 0.97× over 149 profiled case(s) (1.0× = as fast as the hand-written SQL).

## Failures (29)

### ❌ `easy_count_cities` — How many cities are in the data?

- **Difficulty:** easy · **Pass rate:** 0% (1 runs) · **Tags:** aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 0.6ms · cost 42 · 40KB I/O · 25KB mem  **vs**  0.1ms · cost 13 · 40KB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS city_count FROM city
```

**Model SQL**
```sql
SELECT COUNT(DISTINCT city) FROM city
```

**Gold result** (1 rows)
| city_count |
| --- |
| 600 |

**Model result** (1 rows)
| count |
| --- |
| 599 |

### ❌ `easy_active_customers` — List the first and last names of active customers.

- **Difficulty:** easy · **Pass rate:** 0% (1 runs) · **Tags:** filter
- **Outcome:** wrong_result — row count mismatch: expected 584, got 599
- **Efficiency (model vs gold):** 0.2ms · cost 16 · 72KB I/O  **vs**  0.2ms · cost 16 · 72KB I/O

**Gold SQL**
```sql
SELECT first_name, last_name FROM customer WHERE active = 1
```

**Model SQL**
```sql
SELECT first_name, last_name FROM customer WHERE activebool = true OR active = 1;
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

### ❌ `medium_top10_films_by_rentals` — Show the 10 most rented films, highest first, with the title and rental count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — row 2 differs from the expected result
- **Efficiency (model vs gold):** 17.1ms · cost 1887 · 1.9MB I/O · 995KB mem  **vs**  6.9ms · cost 726 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rental_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.film_id, f.title ORDER BY rental_count DESC LIMIT 10
```

**Model SQL**
```sql
SELECT f.title, COUNT(DISTINCT r.rental_id) AS rental_count FROM film f JOIN inventory i ON f.film_id = i.film_id JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY f.title ORDER BY rental_count DESC LIMIT 10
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
- **Efficiency (model vs gold):** 19.6ms · cost 2167 · 1.8MB I/O · 769KB mem  **vs**  10.1ms · cost 809 · 1.9MB I/O · 385KB mem

**Gold SQL**
```sql
SELECT EXTRACT(MONTH FROM payment_date) AS month, COUNT(*) AS count FROM payment WHERE EXTRACT(YEAR FROM payment_date) = (SELECT MAX(EXTRACT(YEAR FROM payment_date)) FROM payment) GROUP BY EXTRACT(MONTH FROM payment_date)
```

**Model SQL**
```sql
WITH all_payments AS (SELECT payment_date FROM payment UNION ALL SELECT payment_date FROM payment_p2022_01 UNION ALL SELECT payment_date FROM payment_p2022_02 UNION ALL SELECT payment_date FROM payment_p2022_03 UNION ALL SELECT payment_date FROM payment_p2022_04 UNION ALL SELECT payment_date FROM payment_p2022_05 UNION ALL SELECT payment_date FROM payment_p2022_06) SELECT TO_CHAR(payment_date, 'YYYY-MM') AS month, COUNT(*) AS payment_count FROM all_payments WHERE EXTRACT(YEAR FROM payment_date) = (SELECT MAX(EXTRACT(YEAR FROM payment_date)) FROM all_payments) GROUP BY TO_CHAR(payment_date, 'YYYY-MM') ORDER BY month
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
| 2022-01 | 1446 |
| 2022-02 | 4802 |
| 2022-03 | 5426 |
| 2022-04 | 5094 |
| 2022-05 | 5354 |

### ❌ `medium_revenue_per_store` — What is the total payment revenue per store? Show the store id and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 4.3ms · cost 507 · 1.0MB I/O · 32KB mem  **vs**  6.8ms · cost 555 · 1.2MB I/O · 75KB mem

**Gold SQL**
```sql
SELECT s.store_id, SUM(p.amount) AS revenue FROM payment p JOIN staff s ON p.staff_id = s.staff_id GROUP BY s.store_id
```

**Model SQL**
```sql
SELECT customer.store_id, SUM(payment.amount) AS revenue FROM payment INNER JOIN customer ON payment.customer_id = customer.customer_id GROUP BY customer.store_id ORDER BY customer.store_id
```

**Gold result** (2 rows)
| store_id | revenue |
| --- | --- |
| 33 | 33927.04 |
| 25 | 33489.47 |

**Model result** (2 rows)
| store_id | revenue |
| --- | --- |
| 1 | 37001.52 |
| 2 | 30414.99 |

### ❌ `medium_top10_cities_by_customers` — Show the top 10 cities by number of customers, highest first, with the city name and customer count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — row 2 differs from the expected result
- **Efficiency (model vs gold):** 1.3ms · cost 109 · 176KB I/O · 44KB mem  **vs**  1.3ms · cost 80 · 176KB I/O · 105KB mem

**Gold SQL**
```sql
SELECT ci.city, COUNT(*) AS customer_count FROM customer cu JOIN address a ON cu.address_id = a.address_id JOIN city ci ON a.city_id = ci.city_id GROUP BY ci.city_id, ci.city ORDER BY customer_count DESC LIMIT 10
```

**Model SQL**
```sql
SELECT city.city, COUNT(DISTINCT customer.customer_id) AS customer_count FROM city JOIN address ON city.city_id = address.city_id JOIN customer ON address.address_id = customer.address_id GROUP BY city.city ORDER BY customer_count DESC LIMIT 10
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
| A Corua (La Corua) | 1 |
| Adana | 1 |
| Addis Abeba | 1 |

### ❌ `medium_distinct_films_rented_per_category` — How many distinct films have been rented in each category? Show the category name and distinct film count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, distinct, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 1.5ms · cost 393 · 624KB I/O · 175KB mem  **vs**  24.7ms · cost 4255 · 1.5MB I/O · 2798KB mem

**Gold SQL**
```sql
SELECT cat.name, COUNT(DISTINCT i.film_id) AS film_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film_category fc ON i.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id GROUP BY cat.category_id, cat.name
```

**Model SQL**
```sql
SELECT c.name AS category_name, COUNT(DISTINCT f.film_id) AS distinct_film_count FROM category c LEFT JOIN film_category fc ON c.category_id = fc.category_id LEFT JOIN film f ON fc.film_id = f.film_id GROUP BY c.category_id, c.name ORDER BY c.name
```

**Gold result** (16 rows)
| name | film_count |
| --- | --- |
| Action | 142 |
| Animation | 143 |
| Children | 143 |
| Classics | 141 |
| Comedy | 136 |

**Model result** (16 rows)
| category_name | distinct_film_count |
| --- | --- |
| Action | 149 |
| Animation | 148 |
| Children | 150 |
| Classics | 147 |
| Comedy | 143 |

### ❌ `medium_avg_payment_per_rating` — What is the average payment amount for rentals of films in each rating? Show the rating and average amount.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 11.5ms · cost 1299 · 2.9MB I/O · 755KB mem  **vs**  12.5ms · cost 1299 · 2.9MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT f.rating, AVG(p.amount) AS avg_amount FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.rating
```

**Model SQL**
```sql
SELECT f.rating, ROUND(AVG(p.amount), 2) AS average_amount FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.rating ORDER BY f.rating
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
| rating | average_amount |
| --- | --- |
| G | 4.21 |
| PG | 4.15 |
| PG-13 | 4.26 |
| R | 4.17 |
| NC-17 | 4.21 |

### ❌ `medium_revenue_per_staff` — What is the total payment revenue handled by each staff member? Show the first name, last name and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 2, got 1499
- **Efficiency (model vs gold):** 10.6ms · cost 669 · 1.2MB I/O · 577KB mem  **vs**  9.2ms · cost 568 · 1.2MB I/O · 92KB mem

**Gold SQL**
```sql
SELECT s.first_name, s.last_name, SUM(p.amount) AS revenue FROM payment p JOIN staff s ON p.staff_id = s.staff_id GROUP BY s.staff_id, s.first_name, s.last_name
```

**Model SQL**
```sql
SELECT s.first_name, s.last_name, SUM(p.amount) AS total_revenue FROM staff s LEFT JOIN payment p ON s.staff_id = p.staff_id GROUP BY s.first_name, s.last_name ORDER BY total_revenue DESC
```

**Gold result** (2 rows)
| first_name | last_name | revenue |
| --- | --- | --- |
| Lavone | O'Reilly | 33927.04 |
| Warner | Hudson | 33489.47 |

**Model result** (1499 rows)
| first_name | last_name | total_revenue |
| --- | --- | --- |
| Jerri | Rice |  |
| Sabra | Daniel |  |
| Hortensia | Raynor |  |
| Jamison | Ziemann |  |
| Morgan | Olson |  |

### ❌ `medium_top5_films_by_revenue` — Show the top 5 films by total payment revenue, highest first, with the title and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by, order_by, limit
- **Outcome:** wrong_result — row 0 differs from the expected result
- **Efficiency (model vs gold):** 17.3ms · cost 1814 · 3.7MB I/O · 755KB mem  **vs**  11.4ms · cost 1328 · 2.9MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT f.title, SUM(p.amount) AS revenue FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.film_id, f.title ORDER BY revenue DESC LIMIT 5
```

**Model SQL**
```sql
WITH all_payments AS (SELECT rental_id, amount FROM payment UNION ALL SELECT rental_id, amount FROM payment_p2022_01 UNION ALL SELECT rental_id, amount FROM payment_p2022_02 UNION ALL SELECT rental_id, amount FROM payment_p2022_03 UNION ALL SELECT rental_id, amount FROM payment_p2022_04 UNION ALL SELECT rental_id, amount FROM payment_p2022_05 UNION ALL SELECT rental_id, amount FROM payment_p2022_06) SELECT f.title, SUM(ap.amount) AS revenue FROM film f JOIN inventory i ON f.film_id = i.film_id JOIN rental r ON i.inventory_id = r.inventory_id JOIN all_payments ap ON r.rental_id = ap.rental_id GROUP BY f.title ORDER BY revenue DESC LIMIT 5;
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

### ❌ `hard_films_never_rented` — List the titles of films that have never been rented.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** subquery, anti_join
- **Outcome:** wrong_result — row count mismatch: expected 42, got 43
- **Efficiency (model vs gold):** 6.9ms · cost 614 · 1.9MB I/O · 243KB mem  **vs**  7.8ms · cost 767 · 1.9MB I/O · 693KB mem

**Gold SQL**
```sql
SELECT f.title FROM film f WHERE NOT EXISTS (SELECT 1 FROM inventory i JOIN rental r ON i.inventory_id = r.inventory_id WHERE i.film_id = f.film_id)
```

**Model SQL**
```sql
SELECT f.title FROM film f LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id WHERE r.rental_id IS NULL ORDER BY f.title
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
SELECT ROUND(COUNT(CASE WHEN rating = 'R' THEN 1 END) * 100.0 / COUNT(*), 2) AS percentage_rated_r FROM film
```

**Gold result** (1 rows)
| r_percentage |
| --- |
| 19.5000000000000000 |

**Model result** (1 rows)
| percentage_rated_r |
| --- |
| 19.50 |

### ❌ `hard_revenue_share_per_category` — For each category, show the category name, its total payment revenue, and that revenue as a percentage of overall revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** window, join, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 11.2ms · cost 1618 · 66.6MB I/O · 451KB mem  **vs**  17.9ms · cost 1902 · 2.5MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT cat.name, SUM(p.amount) AS revenue, 100.0 * SUM(p.amount) / SUM(SUM(p.amount)) OVER () AS revenue_percentage FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film_category fc ON i.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id GROUP BY cat.category_id, cat.name
```

**Model SQL**
```sql
WITH category_payments AS (SELECT c.name AS category_name, SUM(p.amount) AS total_revenue FROM category c LEFT JOIN film_category fc ON c.category_id = fc.category_id LEFT JOIN rental r ON fc.film_id = r.inventory_id LEFT JOIN payment p ON r.rental_id = p.rental_id GROUP BY c.category_id, c.name), overall AS (SELECT SUM(amount) AS grand_total FROM payment) SELECT cp.category_name, COALESCE(cp.total_revenue, 0) AS total_payment_revenue, ROUND(COALESCE(cp.total_revenue, 0) * 100.0 / o.grand_total, 2) AS percentage_of_overall FROM category_payments cp CROSS JOIN overall o ORDER BY total_payment_revenue DESC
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
| category_name | total_payment_revenue | percentage_of_overall |
| --- | --- | --- |
| Children | 2386.72 | 3.54 |
| Drama | 2357.58 | 3.50 |
| New | 2329.10 | 3.45 |
| Music | 2284.61 | 3.39 |
| Sports | 2217.74 | 3.29 |

### ❌ `hard_avg_rental_duration_days_per_film` — What is the average number of days each film is kept before being returned? Show the film title and average days, only for films with returned rentals.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, date, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 9.7ms · cost 837 · 1.9MB I/O · 577KB mem  **vs**  13.3ms · cost 824 · 1.9MB I/O · 577KB mem

**Gold SQL**
```sql
SELECT f.title, AVG(EXTRACT(EPOCH FROM (r.return_date - r.rental_date)) / 86400.0) AS avg_days FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id WHERE r.return_date IS NOT NULL GROUP BY f.film_id, f.title
```

**Model SQL**
```sql
SELECT f.title, AVG(EXTRACT(DAY FROM (r.return_date - r.rental_date))) AS avg_days_kept FROM film f JOIN inventory i ON f.film_id = i.film_id JOIN rental r ON i.inventory_id = r.inventory_id WHERE r.return_date IS NOT NULL GROUP BY f.film_id, f.title ORDER BY f.title;
```

**Gold result** (958 rows)
| title | avg_days |
| --- | --- |
| PAJAMA JAWBREAKER | 4.6913690476190476 |
| EFFECT GLADIATOR | 5.72705439814814814769 |
| BALLOON HOMEWARD | 5.59797705314009661208 |
| VOYAGE LEGALLY | 5.46205357142857142579 |
| BIKINI BORROWERS | 5.99677287581699347059 |

**Model result** (958 rows)
| title | avg_days_kept |
| --- | --- |
| ACADEMY DINOSAUR | 4.5454545454545455 |
| ACE GOLDFINGER | 5.3333333333333333 |
| ADAPTATION HOLES | 2.8333333333333333 |
| AFFAIR PREJUDICE | 4.3636363636363636 |
| AFRICAN EGG | 6.7272727272727273 |

### ❌ `hard_top5_customers_by_rentals` — Show the top 5 customers by number of rentals, highest first, with first name, last name and rental count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — row 2 differs from the expected result
- **Efficiency (model vs gold):** 11.3ms · cost 1632 · 1.2MB I/O · 1023KB mem  **vs**  6.3ms · cost 472 · 1.2MB I/O · 105KB mem

**Gold SQL**
```sql
SELECT c.first_name, c.last_name, COUNT(*) AS rental_count FROM rental r JOIN customer c ON r.customer_id = c.customer_id GROUP BY c.customer_id, c.first_name, c.last_name ORDER BY rental_count DESC LIMIT 5
```

**Model SQL**
```sql
SELECT c.first_name, c.last_name, COUNT(DISTINCT r.rental_id) AS rental_count FROM customer c JOIN rental r ON c.customer_id = r.customer_id GROUP BY c.customer_id, c.first_name, c.last_name ORDER BY rental_count DESC, c.customer_id LIMIT 5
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

### ❌ `hard_percentage_unreturned_rentals` — What percentage of all rentals have not yet been returned?

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, conditional
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 3.0ms · cost 391 · 1.2MB I/O  **vs**  3.0ms · cost 391 · 1.2MB I/O

**Gold SQL**
```sql
SELECT 100.0 * SUM(CASE WHEN return_date IS NULL THEN 1 ELSE 0 END) / COUNT(*) AS unreturned_percentage FROM rental
```

**Model SQL**
```sql
SELECT ROUND(100.0 * COUNT(CASE WHEN return_date IS NULL THEN 1 END) / COUNT(*), 2) AS percentage_not_returned FROM rental;
```

**Gold result** (1 rows)
| unreturned_percentage |
| --- |
| 1.14061331338818249813 |

**Model result** (1 rows)
| percentage_not_returned |
| --- |
| 1.14 |

### ❌ `hard_monthly_revenue_recent_year` — For the most recent year of payments, what is the total revenue in each month? Show the month and revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, group_by, date, subquery
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 23.5ms · cost 2339 · 1.9MB I/O · 2022KB mem  **vs**  9.5ms · cost 809 · 1.9MB I/O · 886KB mem

**Gold SQL**
```sql
SELECT EXTRACT(MONTH FROM payment_date) AS month, SUM(amount) AS revenue FROM payment WHERE EXTRACT(YEAR FROM payment_date) = (SELECT MAX(EXTRACT(YEAR FROM payment_date)) FROM payment) GROUP BY EXTRACT(MONTH FROM payment_date)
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
latest_year AS (
  SELECT MAX(EXTRACT(YEAR FROM payment_date)) AS max_year FROM all_payments
)
SELECT 
  TO_CHAR(payment_date, 'Month') AS month,
  SUM(amount) AS revenue
FROM all_payments
WHERE EXTRACT(YEAR FROM payment_date) = (SELECT max_year FROM latest_year)
GROUP BY TO_CHAR(payment_date, 'Month'), EXTRACT(MONTH FROM payment_date)
ORDER BY EXTRACT(MONTH FROM payment_date)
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
| January   | 6189.56 |
| February  | 20329.94 |
| March     | 22827.72 |
| April     | 21519.04 |
| May       | 22694.56 |

### ❌ `hard_top_actor_per_category` — For each category, which actor appears in the most films of that category? Show the category name, actor first name, actor last name and film count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 14.3ms · cost 2646 · 368KB I/O · 1013KB mem  **vs**  4.3ms · cost 767 · 368KB I/O · 369KB mem

**Gold SQL**
```sql
WITH actor_category AS (SELECT fc.category_id, fa.actor_id, COUNT(*) AS film_count FROM film_actor fa JOIN film_category fc ON fa.film_id = fc.film_id GROUP BY fc.category_id, fa.actor_id), ranked AS (SELECT category_id, actor_id, film_count, ROW_NUMBER() OVER (PARTITION BY category_id ORDER BY film_count DESC) AS rn FROM actor_category) SELECT cat.name, a.first_name, a.last_name, r.film_count FROM ranked r JOIN category cat ON r.category_id = cat.category_id JOIN actor a ON r.actor_id = a.actor_id WHERE r.rn = 1
```

**Model SQL**
```sql
WITH actor_category_counts AS (
  SELECT 
    c.name AS category_name,
    a.first_name,
    a.last_name,
    COUNT(DISTINCT fa.film_id) AS film_count
  FROM category c
  JOIN film_category fc ON c.category_id = fc.category_id
  JOIN film_actor fa ON fc.film_id = fa.film_id
  JOIN actor a ON fa.actor_id = a.actor_id
  GROUP BY c.name, a.actor_id, a.first_name, a.last_name
),
ranked AS (
  SELECT 
    category_name,
    first_name,
    last_name,
    film_count,
    ROW_NUMBER() OVER (PARTITION BY category_name ORDER BY film_count DESC, first_name, last_name) AS rn
  FROM actor_category_counts
)
SELECT 
  category_name,
  first_name,
  last_name,
  film_count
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
| Animation | JAYNE | NOLTE | 10 |
| Children | EWAN | GOODING | 9 |
| Classics | KENNETH | TORN | 10 |
| Comedy | GINA | DEGENERES | 11 |

### ❌ `hard_revenue_rank_per_store` — Rank stores by total payment revenue, highest first. Show the store id and revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by, order_by
- **Outcome:** exec_error — generated SQL failed: Read-only SQL execution failed: OperationalError
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT s.store_id, SUM(p.amount) AS revenue FROM payment p JOIN staff s ON p.staff_id = s.staff_id GROUP BY s.store_id ORDER BY revenue DESC
```

**Model SQL**
```sql
SELECT s.store_id, COALESCE(SUM(p.amount), 0) AS revenue FROM store s LEFT JOIN ( SELECT customer_id, amount FROM payment UNION ALL SELECT customer_id, amount FROM payment_p2022_01 UNION ALL SELECT customer_id, amount FROM payment_p2022_02 UNION ALL SELECT customer_id, amount FROM payment_p2022_03 UNION ALL SELECT customer_id, amount FROM payment_p2022_04 UNION ALL SELECT customer_id, amount FROM payment_p2022_05 UNION ALL SELECT customer_id, amount FROM payment_p2022_06 ) p ON p.customer_id IN (SELECT customer_id FROM customer WHERE store_id = s.store_id) GROUP BY s.store_id ORDER BY revenue DESC
```

**Gold result** (? rows)
_(no rows)_

**Model result** (? rows)
_(no rows)_

### ❌ `hard_films_in_both_stores` — List the titles of films that are held in the inventory of both stores.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, having, distinct
- **Outcome:** wrong_result — row count mismatch: expected 563, got 0
- **Efficiency (model vs gold):** 3.3ms · cost 510 · 784KB I/O · 383KB mem  **vs**  3.8ms · cost 500 · 752KB I/O · 383KB mem

**Gold SQL**
```sql
SELECT f.title FROM film f JOIN inventory i ON f.film_id = i.film_id GROUP BY f.film_id, f.title HAVING COUNT(DISTINCT i.store_id) = 2
```

**Model SQL**
```sql
SELECT f.title FROM inventory i JOIN film f ON i.film_id = f.film_id GROUP BY f.film_id, f.title HAVING COUNT(DISTINCT i.store_id) = (SELECT COUNT(*) FROM store) ORDER BY f.title;
```

**Gold result** (563 rows)
| title |
| --- |
| ACADEMY DINOSAUR |
| AFFAIR PREJUDICE |
| AGENT TRUMAN |
| AIRPLANE SIERRA |
| ALABAMA DEVIL |

**Model result** (0 rows)
_(no rows)_

### ❌ `hard_revenue_per_rating_share` — For each rating, show the rating, the total payment revenue, and that revenue as a percentage of overall revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** window, join, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 15.0ms · cost 1701 · 3.8MB I/O · 755KB mem  **vs**  12.4ms · cost 1299 · 2.9MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT f.rating, SUM(p.amount) AS revenue, 100.0 * SUM(p.amount) / SUM(SUM(p.amount)) OVER () AS revenue_percentage FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.rating
```

**Model SQL**
```sql
SELECT f.rating, SUM(p.amount) AS total_payment_revenue, ROUND(SUM(p.amount) * 100.0 / (SELECT SUM(amount) FROM payment), 2) AS revenue_percentage FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.rating ORDER BY f.rating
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
| rating | total_payment_revenue | revenue_percentage |
| --- | --- | --- |
| G | 11664.23 | 17.30 |
| PG | 13337.91 | 19.78 |
| PG-13 | 15259.16 | 22.63 |
| R | 13270.19 | 19.68 |
| NC-17 | 13885.02 | 20.60 |

### ❌ `hard_longest_film_per_category` — For each category, what is the longest film? Show the category name, film title and length.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 1.8ms · cost 387 · 624KB I/O · 222KB mem  **vs**  1.8ms · cost 381 · 624KB I/O · 213KB mem

**Gold SQL**
```sql
WITH ranked AS (SELECT cat.name AS category_name, f.title, f.length, ROW_NUMBER() OVER (PARTITION BY fc.category_id ORDER BY f.length DESC) AS rn FROM film f JOIN film_category fc ON f.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id) SELECT category_name, title, length FROM ranked WHERE rn = 1
```

**Model SQL**
```sql
WITH ranked_films AS (
  SELECT 
    c.name AS category_name,
    f.title AS film_title,
    f.length,
    ROW_NUMBER() OVER (PARTITION BY c.category_id ORDER BY f.length DESC, f.film_id) AS rn
  FROM category c
  INNER JOIN film_category fc ON c.category_id = fc.category_id
  INNER JOIN film f ON fc.film_id = f.film_id
  WHERE f.length IS NOT NULL
)
SELECT category_name, film_title, length
FROM ranked_films
WHERE rn = 1
ORDER BY category_name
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
| category_name | film_title | length |
| --- | --- | --- |
| Action | CRYSTAL BREAKING | 184 |
| Animation | CONTROL ANTHEM | 185 |
| Children | WORST BANGER | 185 |
| Classics | CHICAGO NORTH | 185 |
| Comedy | CONTROL ANTHEM | 185 |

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
SELECT f.title, COUNT(DISTINCT fa.actor_id) AS actor_count FROM film f JOIN film_actor fa ON f.film_id = fa.film_id GROUP BY f.film_id, f.title ORDER BY actor_count DESC, f.title LIMIT 5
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

### ❌ `medium_bottom5_films_by_rentals` — Which 5 films have the fewest rentals? Show film title and rental count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 11.6ms · cost 1882 · 1.9MB I/O · 1053KB mem  **vs**  8.6ms · cost 721 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rentals FROM rental r JOIN inventory i ON r.inventory_id=i.inventory_id JOIN film f ON i.film_id=f.film_id GROUP BY f.film_id, f.title ORDER BY rentals ASC LIMIT 5
```

**Model SQL**
```sql
SELECT f.title, COUNT(DISTINCT r.rental_id) AS rental_count FROM film f LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY f.film_id, f.title ORDER BY rental_count ASC, f.film_id LIMIT 5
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
| ALICE FANTASIA | 0 |
| APOLLO TEEN | 0 |
| ARGONAUTS TOWN | 0 |
| ARK RIDGEMONT | 0 |
| ARSENIC INDEPENDENCE | 0 |

### ❌ `hard_running_total_monthly_payments` — For the most recent year of payments, show each month and the running cumulative revenue through that month.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, date
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 6.9ms · cost 373 · 992KB I/O · 886KB mem  **vs**  14.0ms · cost 810 · 1.9MB I/O · 886KB mem

**Gold SQL**
```sql
WITH m AS (SELECT EXTRACT(MONTH FROM payment_date) AS month, SUM(amount) AS rev FROM payment WHERE EXTRACT(YEAR FROM payment_date)=(SELECT MAX(EXTRACT(YEAR FROM payment_date)) FROM payment) GROUP BY month) SELECT month, SUM(rev) OVER (ORDER BY month) AS running_rev FROM m
```

**Model SQL**
```sql
WITH latest_year AS (SELECT EXTRACT(YEAR FROM MAX(payment_date)) AS max_year FROM payment), monthly_revenue AS (SELECT DATE_TRUNC('month', payment_date) AS month, SUM(amount) AS revenue FROM payment WHERE EXTRACT(YEAR FROM payment_date) = (SELECT max_year FROM latest_year) GROUP BY DATE_TRUNC('month', payment_date)) SELECT TO_CHAR(month, 'YYYY-MM') AS month, SUM(revenue) OVER (ORDER BY month) AS cumulative_revenue FROM monthly_revenue ORDER BY month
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
| 2022-01 | 3094.78 |
| 2022-02 | 13259.75 |
| 2022-03 | 24673.61 |
| 2022-04 | 35433.13 |
| 2022-05 | 46780.41 |

### ❌ `hard_pct_revenue_per_store` — For each store, show the store id and its percentage share of total revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join
- **Outcome:** wrong_result — row count mismatch: expected 2, got 500
- **Efficiency (model vs gold):** 8.2ms · cost 605 · 1.0MB I/O · 297KB mem  **vs**  14.3ms · cost 1170 · 2.4MB I/O · 755KB mem

**Gold SQL**
```sql
WITH s AS (SELECT i.store_id, SUM(p.amount) AS rev FROM payment p JOIN rental r ON p.rental_id=r.rental_id JOIN inventory i ON r.inventory_id=i.inventory_id GROUP BY i.store_id) SELECT store_id, 100.0*rev/SUM(rev) OVER () AS pct FROM s
```

**Model SQL**
```sql
WITH store_revenue AS (SELECT s.store_id, SUM(p.amount) AS revenue FROM store s LEFT JOIN customer c ON s.store_id = c.store_id LEFT JOIN payment p ON c.customer_id = p.customer_id GROUP BY s.store_id) SELECT store_id, revenue, ROUND(100.0 * revenue / SUM(revenue) OVER(), 2) AS percentage_share FROM store_revenue ORDER BY store_id;
```

**Gold result** (2 rows)
| store_id | pct |
| --- | --- |
| 1 | 49.9725364009498563 |
| 2 | 50.0274635990501437 |

**Model result** (500 rows)
| store_id | revenue | percentage_share |
| --- | --- | --- |
| 0 |  |  |
| 1 | 37001.52 | 54.88 |
| 2 | 30414.99 | 45.12 |
| 3 |  |  |
| 4 |  |  |

### ❌ `hard_top2_films_per_category_by_rentals` — For each category, show the 2 most rented films (category name, film title, rental count).

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 10.8ms · cost 8842 · 2.0MB I/O · 1809KB mem  **vs**  13.0ms · cost 6313 · 2.0MB I/O · 1809KB mem

**Gold SQL**
```sql
WITH r AS (SELECT cat.category_id, cat.name AS category, f.title, COUNT(*) AS rentals FROM rental rt JOIN inventory i ON rt.inventory_id=i.inventory_id JOIN film f ON i.film_id=f.film_id JOIN film_category fc ON f.film_id=fc.film_id JOIN category cat ON fc.category_id=cat.category_id GROUP BY cat.category_id, cat.name, f.film_id, f.title), ranked AS (SELECT category, title, rentals, ROW_NUMBER() OVER (PARTITION BY category_id ORDER BY rentals DESC, title) AS rn FROM r) SELECT category, title, rentals FROM ranked WHERE rn <= 2
```

**Model SQL**
```sql
WITH ranked_films AS (
    SELECT 
        c.name AS category_name,
        f.title AS film_title,
        COUNT(r.rental_id) AS rental_count,
        ROW_NUMBER() OVER (PARTITION BY c.category_id ORDER BY COUNT(r.rental_id) DESC) AS rank
    FROM category c
    INNER JOIN film_category fc ON c.category_id = fc.category_id
    INNER JOIN film f ON fc.film_id = f.film_id
    INNER JOIN inventory i ON f.film_id = i.film_id
    INNER JOIN rental r ON i.inventory_id = r.inventory_id
    GROUP BY c.category_id, c.name, f.film_id, f.title
)
SELECT 
    category_name,
    film_title,
    rental_count
FROM ranked_films
WHERE rank <= 2
ORDER BY category_name, rental_count DESC
```

**Gold result** (32 rows)
| category | title | rentals |
| --- | --- | --- |
| Action | GOODFELLAS SALUTE | 31 |
| Action | TIMBERLAND SKY | 31 |
| Animation | GRIT CLOCKWORK | 32 |
| Animation | ENGLISH BULWORTH | 30 |
| Children | JUGGLER HARDLY | 32 |

**Model result** (32 rows)
| category_name | film_title | rental_count |
| --- | --- | --- |
| Action | GOODFELLAS SALUTE | 31 |
| Action | TIMBERLAND SKY | 31 |
| Animation | GRIT CLOCKWORK | 32 |
| Animation | SUSPECTS QUILLS | 30 |
| Children | JUGGLER HARDLY | 32 |

### ❌ `hard_month_over_month_payments` — For the most recent year of payments, show each month, its revenue and the previous month's revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, date
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 9.7ms · cost 810 · 1.9MB I/O · 886KB mem  **vs**  13.7ms · cost 810 · 1.9MB I/O · 886KB mem

**Gold SQL**
```sql
WITH m AS (SELECT EXTRACT(MONTH FROM payment_date) AS month, SUM(amount) AS rev FROM payment WHERE EXTRACT(YEAR FROM payment_date)=(SELECT MAX(EXTRACT(YEAR FROM payment_date)) FROM payment) GROUP BY month) SELECT month, rev, LAG(rev) OVER (ORDER BY month) AS prev_rev FROM m
```

**Model SQL**
```sql
WITH monthly_revenue AS (
  SELECT
    DATE_TRUNC('month', payment_date) AS month,
    SUM(amount) AS revenue
  FROM payment
  WHERE DATE_TRUNC('year', payment_date) = (SELECT MAX(DATE_TRUNC('year', payment_date)) FROM payment)
  GROUP BY DATE_TRUNC('month', payment_date)
)
SELECT
  month,
  revenue,
  LAG(revenue, 1) OVER (ORDER BY month) AS previous_month_revenue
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
| month | revenue | previous_month_revenue |
| --- | --- | --- |
| 2022-01-01 00:00:00+00:00 | 3094.78 |  |
| 2022-02-01 00:00:00+00:00 | 10164.97 | 3094.78 |
| 2022-03-01 00:00:00+00:00 | 11413.86 | 10164.97 |
| 2022-04-01 00:00:00+00:00 | 10759.52 | 11413.86 |
| 2022-05-01 00:00:00+00:00 | 11347.28 | 10759.52 |

### ❌ `hard_least_rented_film` — Which film has the fewest rentals? Show the film title and rental count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 8.7ms · cost 710 · 1.9MB I/O · 243KB mem  **vs**  10.3ms · cost 710 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rentals FROM rental r JOIN inventory i ON r.inventory_id=i.inventory_id JOIN film f ON i.film_id=f.film_id GROUP BY f.film_id, f.title ORDER BY rentals ASC, f.title LIMIT 1
```

**Model SQL**
```sql
SELECT f.title, COUNT(r.rental_id) AS rental_count FROM film f LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY f.film_id, f.title ORDER BY rental_count ASC, f.film_id LIMIT 1;
```

**Gold result** (1 rows)
| title | rentals |
| --- | --- |
| HARDLY ROBBERS | 4 |

**Model result** (1 rows)
| title | rental_count |
| --- | --- |
| ALICE FANTASIA | 0 |

## Passes (showing 8 of 121)

### ✅ `easy_count_films` — How many films are there in total?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** 0.2ms · cost 77 · 512KB I/O  **vs**  0.2ms · cost 77 · 512KB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS film_count FROM film
```

**Model SQL**
```sql
SELECT COUNT(*) AS total_films FROM film
```

**Gold result** (1 rows)
| film_count |
| --- |
| 1000 |

**Model result** (1 rows)
| total_films |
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
SELECT COUNT(*) AS customer_count FROM customer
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
- **Efficiency (model vs gold):** 2.2ms · cost 351 · 1.2MB I/O  **vs**  2.3ms · cost 351 · 1.2MB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS rental_count FROM rental
```

**Model SQL**
```sql
SELECT COUNT(*) AS total_rentals FROM rental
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
- **Efficiency (model vs gold):** 3.5ms · cost 402 · 968KB I/O  **vs**  3.4ms · cost 402 · 968KB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS payment_count FROM payment
```

**Model SQL**
```sql
SELECT COUNT(*) AS payment_count FROM payment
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
SELECT COUNT(*) FROM category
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
SELECT COUNT(*) AS staff_count FROM staff
```

**Gold result** (1 rows)
| staff_count |
| --- |
| 1500 |

**Model result** (1 rows)
| staff_count |
| --- |
| 1500 |
