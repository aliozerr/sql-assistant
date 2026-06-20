# Text-to-SQL Benchmark — mimo-v2.5 on pagila

Provider `openai_compatible` · dialect `postgres` · 1 run(s)/case

## Summary

- **Cases:** 150 · **Execution accuracy:** 84.0%
- **By difficulty:** easy 94% · medium 86% · hard 72%
- **Median latency:** 4526 ms · **Failures:** 24
- **Efficiency:** median model/gold execution-time ratio 0.92× over 146 profiled case(s) (1.0× = as fast as the hand-written SQL).

## Failures (24)

### ❌ `easy_count_customers` — How many customers are there?

- **Difficulty:** easy · **Pass rate:** 0% (1 runs) · **Tags:** aggregation
- **Outcome:** pipeline_error — pipeline raised TokenError
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT COUNT(*) AS customer_count FROM customer
```

**Model SQL**
```sql
-- (model produced no SQL)
```

**Gold result** (? rows)
_(no rows)_

**Model result** (? rows)
_(no rows)_

### ❌ `easy_total_payment_amount` — What is the total of all payment amounts?

- **Difficulty:** easy · **Pass rate:** 0% (1 runs) · **Tags:** aggregation
- **Outcome:** wrong_result — row count mismatch: expected 1, got 8
- **Efficiency (model vs gold):** 7.7ms · cost 724 · 1.9MB I/O  **vs**  5.1ms · cost 402 · 968KB I/O

**Gold SQL**
```sql
SELECT SUM(amount) AS total_amount FROM payment
```

**Model SQL**
```sql
SELECT SUM(amount) AS total_payment_amount FROM payment UNION ALL SELECT SUM(amount) AS total_payment_amount FROM payment_p2022_01 UNION ALL SELECT SUM(amount) AS total_payment_amount FROM payment_p2022_02 UNION ALL SELECT SUM(amount) AS total_payment_amount FROM payment_p2022_03 UNION ALL SELECT SUM(amount) AS total_payment_amount FROM payment_p2022_04 UNION ALL SELECT SUM(amount) AS total_payment_amount FROM payment_p2022_05 UNION ALL SELECT SUM(amount) AS total_payment_amount FROM payment_p2022_06 UNION ALL SELECT SUM(amount) AS total_payment_amount FROM payment_p2022_07
```

**Gold result** (1 rows)
| total_amount |
| --- |
| 67416.51 |

**Model result** (8 rows)
| total_payment_amount |
| --- |
| 67416.51 |
| 3094.78 |
| 10164.97 |
| 11413.86 |
| 10759.52 |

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
SELECT first_name, last_name FROM customer WHERE activebool IS TRUE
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

### ❌ `medium_top5_categories_by_revenue` — Show the top 5 categories by payment revenue, highest first, with the category name and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by, order_by, limit
- **Outcome:** wrong_result — row 0 differs from the expected result
- **Efficiency (model vs gold):** 23.0ms · cost 2883 · 3.8MB I/O · 755KB mem  **vs**  13.7ms · cost 1901 · 2.5MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT cat.name, SUM(p.amount) AS revenue FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film_category fc ON i.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id GROUP BY cat.category_id, cat.name ORDER BY revenue DESC LIMIT 5
```

**Model SQL**
```sql
WITH all_payments AS ( SELECT rental_id, amount FROM payment UNION ALL SELECT rental_id, amount FROM payment_p2022_01 UNION ALL SELECT rental_id, amount FROM payment_p2022_02 UNION ALL SELECT rental_id, amount FROM payment_p2022_03 UNION ALL SELECT rental_id, amount FROM payment_p2022_04 UNION ALL SELECT rental_id, amount FROM payment_p2022_05 UNION ALL SELECT rental_id, amount FROM payment_p2022_06 ) SELECT c.name AS category_name, SUM(ap.amount) AS total_revenue FROM all_payments ap JOIN rental r ON ap.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id JOIN film_category fc ON f.film_id = fc.film_id JOIN category c ON fc.category_id = c.category_id GROUP BY c.name ORDER BY total_revenue DESC LIMIT 5;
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
| category_name | total_revenue |
| --- | --- |
| Foreign | 19528.87 |
| Children | 19344.68 |
| Animation | 19310.45 |
| Documentary | 19216.97 |
| Action | 19074.56 |

### ❌ `medium_revenue_per_store` — What is the total payment revenue per store? Show the store id and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 6.0ms · cost 595 · 1.0MB I/O · 49KB mem  **vs**  5.3ms · cost 555 · 1.2MB I/O · 75KB mem

**Gold SQL**
```sql
SELECT s.store_id, SUM(p.amount) AS revenue FROM payment p JOIN staff s ON p.staff_id = s.staff_id GROUP BY s.store_id
```

**Model SQL**
```sql
SELECT s.store_id, SUM(p.amount) AS revenue FROM payment p JOIN customer c ON p.customer_id = c.customer_id JOIN store s ON c.store_id = s.store_id GROUP BY s.store_id ORDER BY s.store_id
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
- **Outcome:** wrong_result — row 0 differs from the expected result
- **Efficiency (model vs gold):** 1.5ms · cost 80 · 176KB I/O · 105KB mem  **vs**  2.0ms · cost 80 · 176KB I/O · 105KB mem

**Gold SQL**
```sql
SELECT ci.city, COUNT(*) AS customer_count FROM customer cu JOIN address a ON cu.address_id = a.address_id JOIN city ci ON a.city_id = ci.city_id GROUP BY ci.city_id, ci.city ORDER BY customer_count DESC LIMIT 10
```

**Model SQL**
```sql
SELECT city.city, COUNT(customer.customer_id) AS customer_count FROM customer JOIN address ON customer.address_id = address.address_id JOIN city ON address.city_id = city.city_id GROUP BY city.city ORDER BY customer_count DESC LIMIT 10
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
| London | 2 |
| Aurora | 2 |
| Tokat | 1 |
| Mukateve | 1 |
| Pontianak | 1 |

### ❌ `medium_distinct_films_rented_per_category` — How many distinct films have been rented in each category? Show the category name and distinct film count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, distinct, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 1.2ms · cost 300 · 112KB I/O · 175KB mem  **vs**  23.7ms · cost 4255 · 1.5MB I/O · 2798KB mem

**Gold SQL**
```sql
SELECT cat.name, COUNT(DISTINCT i.film_id) AS film_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film_category fc ON i.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id GROUP BY cat.category_id, cat.name
```

**Model SQL**
```sql
SELECT c.name AS category_name, COUNT(DISTINCT fc.film_id) AS distinct_film_count FROM category c LEFT JOIN film_category fc ON c.category_id = fc.category_id GROUP BY c.category_id, c.name ORDER BY c.name;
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

### ❌ `medium_revenue_per_staff` — What is the total payment revenue handled by each staff member? Show the first name, last name and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 2, got 1500
- **Efficiency (model vs gold):** 12.0ms · cost 981 · 2.0MB I/O · 833KB mem  **vs**  8.1ms · cost 568 · 1.2MB I/O · 92KB mem

**Gold SQL**
```sql
SELECT s.first_name, s.last_name, SUM(p.amount) AS revenue FROM payment p JOIN staff s ON p.staff_id = s.staff_id GROUP BY s.staff_id, s.first_name, s.last_name
```

**Model SQL**
```sql
SELECT s.first_name, s.last_name, COALESCE(SUM(p.amount), 0) AS revenue FROM staff s LEFT JOIN (SELECT staff_id, amount FROM payment UNION ALL SELECT staff_id, amount FROM payment_p2022_01 UNION ALL SELECT staff_id, amount FROM payment_p2022_02 UNION ALL SELECT staff_id, amount FROM payment_p2022_03 UNION ALL SELECT staff_id, amount FROM payment_p2022_04 UNION ALL SELECT staff_id, amount FROM payment_p2022_05 UNION ALL SELECT staff_id, amount FROM payment_p2022_06) p ON s.staff_id = p.staff_id GROUP BY s.staff_id, s.first_name, s.last_name;
```

**Gold result** (2 rows)
| first_name | last_name | revenue |
| --- | --- | --- |
| Lavone | O'Reilly | 33927.04 |
| Warner | Hudson | 33489.47 |

**Model result** (1500 rows)
| first_name | last_name | revenue |
| --- | --- | --- |
| Lexie | Von | 0 |
| Zackary | Lebsack | 0 |
| Dan | Hills | 0 |
| Chery | Howell | 0 |
| Everett | Blanda | 0 |

### ❌ `medium_top5_films_by_revenue` — Show the top 5 films by total payment revenue, highest first, with the title and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by, order_by, limit
- **Outcome:** wrong_result — row 0 differs from the expected result
- **Efficiency (model vs gold):** 3.4ms · cost 622 · 2.0MB I/O · 297KB mem  **vs**  18.4ms · cost 1328 · 2.9MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT f.title, SUM(p.amount) AS revenue FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.film_id, f.title ORDER BY revenue DESC LIMIT 5
```

**Model SQL**
```sql
SELECT f.title, SUM(p.amount) AS revenue FROM film f JOIN inventory i ON f.film_id = i.film_id JOIN rental r ON i.inventory_id = r.inventory_id JOIN payment_p2022_01 p ON r.rental_id = p.rental_id GROUP BY f.film_id, f.title ORDER BY revenue DESC LIMIT 5;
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
| EYES DRIVING | 27.95 |
| FLINTSTONES HAPPINESS | 25.97 |
| MASSACRE USUAL | 24.96 |
| PITY BOUND | 22.97 |
| KISSING DOLLS | 20.97 |

### ❌ `hard_revenue_share_per_category` — For each category, show the category name, its total payment revenue, and that revenue as a percentage of overall revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** window, join, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 30.1ms · cost 4098 · 5.5MB I/O · 755KB mem  **vs**  13.3ms · cost 1902 · 2.5MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT cat.name, SUM(p.amount) AS revenue, 100.0 * SUM(p.amount) / SUM(SUM(p.amount)) OVER () AS revenue_percentage FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film_category fc ON i.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id GROUP BY cat.category_id, cat.name
```

**Model SQL**
```sql
WITH total_revenue AS (SELECT SUM(amount) AS overall FROM payment UNION ALL SELECT SUM(amount) AS overall FROM payment_p2022_01 UNION ALL SELECT SUM(amount) AS overall FROM payment_p2022_02 UNION ALL SELECT SUM(amount) AS overall FROM payment_p2022_03 UNION ALL SELECT SUM(amount) AS overall FROM payment_p2022_04 UNION ALL SELECT SUM(amount) AS overall FROM payment_p2022_05 UNION ALL SELECT SUM(amount) AS overall FROM payment_p2022_06), category_payments AS (SELECT c.category_id, c.name AS category_name, SUM(p.amount) AS total_payment_revenue FROM category c LEFT JOIN film_category fc ON c.category_id = fc.category_id LEFT JOIN film f ON fc.film_id = f.film_id LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id LEFT JOIN payment p ON r.rental_id = p.rental_id LEFT JOIN payment_p2022_01 p1 ON r.rental_id = p1.rental_id LEFT JOIN payment_p2022_02 p2 ON r.rental_id = p2.rental_id LEFT JOIN payment_p2022_03 p3 ON r.rental_id = p3.rental_id LEFT JOIN payment_p2022_04 p4 ON r.rental_id = p4.rental_id LEFT JOIN payment_p2022_05 p5 ON r.rental_id = p5.rental_id LEFT JOIN payment_p2022_06 p6 ON r.rental_id = p6.rental_id GROUP BY c.category_id, c.name) SELECT cp.category_name, COALESCE(cp.total_payment_revenue, 0) AS total_payment_revenue, CASE WHEN (SELECT SUM(overall) FROM total_revenue) = 0 THEN 0 ELSE ROUND(COALESCE(cp.total_payment_revenue, 0) / (SELECT SUM(overall) FROM total_revenue) * 100, 2) END AS revenue_percentage FROM category_payments cp ORDER BY cp.category_name;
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
| category_name | total_payment_revenue | revenue_percentage |
| --- | --- | --- |
| Action | 10289.60 | 8.22 |
| Animation | 10369.55 | 8.29 |
| Children | 10437.05 | 8.34 |
| Classics | 9708.77 | 7.76 |
| Comedy | 9181.93 | 7.34 |

### ❌ `hard_top3_countries_by_revenue` — Show the top 3 customer countries by total payment revenue, highest first, with the country and revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by, order_by, limit
- **Outcome:** wrong_result — row 0 differs from the expected result
- **Efficiency (model vs gold):** 1.0ms · cost 93 · 232KB I/O · 80KB mem  **vs**  16.7ms · cost 682 · 1.1MB I/O · 80KB mem

**Gold SQL**
```sql
SELECT co.country, SUM(p.amount) AS revenue FROM payment p JOIN customer cu ON p.customer_id = cu.customer_id JOIN address a ON cu.address_id = a.address_id JOIN city ci ON a.city_id = ci.city_id JOIN country co ON ci.country_id = co.country_id GROUP BY co.country_id, co.country ORDER BY revenue DESC LIMIT 3
```

**Model SQL**
```sql
SELECT c.country, SUM(p.amount) AS revenue FROM payment_p2022_01 p JOIN customer cu ON p.customer_id = cu.customer_id JOIN address a ON cu.address_id = a.address_id JOIN city ci ON a.city_id = ci.city_id JOIN country c ON ci.country_id = c.country_id GROUP BY c.country ORDER BY revenue DESC LIMIT 3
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
| India | 320.19 |
| China | 198.53 |
| Russian Federation | 168.57 |

### ❌ `hard_top_actor_per_category` — For each category, which actor appears in the most films of that category? Show the category name, actor first name, actor last name and film count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 15.9ms · cost 2485 · 368KB I/O · 944KB mem  **vs**  3.8ms · cost 767 · 368KB I/O · 369KB mem

**Gold SQL**
```sql
WITH actor_category AS (SELECT fc.category_id, fa.actor_id, COUNT(*) AS film_count FROM film_actor fa JOIN film_category fc ON fa.film_id = fc.film_id GROUP BY fc.category_id, fa.actor_id), ranked AS (SELECT category_id, actor_id, film_count, ROW_NUMBER() OVER (PARTITION BY category_id ORDER BY film_count DESC) AS rn FROM actor_category) SELECT cat.name, a.first_name, a.last_name, r.film_count FROM ranked r JOIN category cat ON r.category_id = cat.category_id JOIN actor a ON r.actor_id = a.actor_id WHERE r.rn = 1
```

**Model SQL**
```sql
WITH actor_category_counts AS (SELECT c.name AS category_name, a.first_name, a.last_name, COUNT(DISTINCT fa.film_id) AS film_count FROM category c JOIN film_category fc ON c.category_id = fc.category_id JOIN film_actor fa ON fc.film_id = fa.film_id JOIN actor a ON fa.actor_id = a.actor_id GROUP BY c.name, a.first_name, a.last_name), ranked_actors AS (SELECT category_name, first_name, last_name, film_count, ROW_NUMBER() OVER (PARTITION BY category_name ORDER BY film_count DESC) AS rank FROM actor_category_counts) SELECT category_name, first_name, last_name, film_count FROM ranked_actors WHERE rank = 1 ORDER BY category_name;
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
| Action | SUSAN | DAVIS | 10 |
| Animation | JAYNE | NOLTE | 10 |
| Children | SIDNEY | CROWE | 9 |
| Classics | KENNETH | TORN | 10 |
| Comedy | GINA | DEGENERES | 11 |

### ❌ `hard_revenue_rank_per_store` — Rank stores by total payment revenue, highest first. Show the store id and revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by, order_by
- **Outcome:** exec_error — generated SQL failed: Read-only SQL execution failed: ProgrammingError
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT s.store_id, SUM(p.amount) AS revenue FROM payment p JOIN staff s ON p.staff_id = s.staff_id GROUP BY s.store_id ORDER BY revenue DESC
```

**Model SQL**
```sql
SELECT store_id, SUM(amount) AS revenue FROM payment GROUP BY store_id ORDER BY revenue DESC
```

**Gold result** (? rows)
_(no rows)_

**Model result** (? rows)
_(no rows)_

### ❌ `hard_most_popular_category_per_store` — For each store, which film category was rented the most times? Show the store id, category name and rental count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join, aggregation
- **Outcome:** wrong_result — row count mismatch: expected 2, got 32
- **Efficiency (model vs gold):** 11.6ms · cost 1453 · 2.0MB I/O · 261KB mem  **vs**  11.5ms · cost 1326 · 1.5MB I/O · 261KB mem

**Gold SQL**
```sql
WITH store_category AS (SELECT i.store_id, fc.category_id, COUNT(*) AS rental_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film_category fc ON i.film_id = fc.film_id GROUP BY i.store_id, fc.category_id), ranked AS (SELECT store_id, category_id, rental_count, ROW_NUMBER() OVER (PARTITION BY store_id ORDER BY rental_count DESC) AS rn FROM store_category) SELECT r.store_id, cat.name, r.rental_count FROM ranked r JOIN category cat ON r.category_id = cat.category_id WHERE r.rn = 1
```

**Model SQL**
```sql
SELECT i.store_id, c.name AS category_name, COUNT(r.rental_id) AS rental_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id JOIN film_category fc ON f.film_id = fc.film_id JOIN category c ON fc.category_id = c.category_id GROUP BY i.store_id, c.name ORDER BY i.store_id, rental_count DESC;
```

**Gold result** (2 rows)
| store_id | name | rental_count |
| --- | --- | --- |
| 1 | Documentary | 1282 |
| 2 | New | 1285 |

**Model result** (32 rows)
| store_id | category_name | rental_count |
| --- | --- | --- |
| 1 | Documentary | 1282 |
| 1 | Family | 1258 |
| 1 | Foreign | 1234 |
| 1 | Sci-Fi | 1214 |
| 1 | Travel | 1203 |

### ❌ `hard_revenue_per_rating_share` — For each rating, show the rating, the total payment revenue, and that revenue as a percentage of overall revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** window, join, aggregation
- **Outcome:** exec_error — generated SQL failed: Read-only SQL execution failed: ProgrammingError
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT f.rating, SUM(p.amount) AS revenue, 100.0 * SUM(p.amount) / SUM(SUM(p.amount)) OVER () AS revenue_percentage FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.rating
```

**Model SQL**
```sql
SELECT rating, SUM(amount) AS total_payment_revenue, (SUM(amount) * 100.0 / (SELECT SUM(amount) FROM payment UNION ALL SELECT amount FROM payment_p2022_01 UNION ALL SELECT amount FROM payment_p2022_02 UNION ALL SELECT amount FROM payment_p2022_03 UNION ALL SELECT amount FROM payment_p2022_04 UNION ALL SELECT amount FROM payment_p2022_05 UNION ALL SELECT amount FROM payment_p2022_06 UNION ALL SELECT amount FROM payment_p2022_07)) AS revenue_percentage FROM payment JOIN rental ON payment.rental_id = rental.rental_id JOIN inventory ON rental.inventory_id = inventory.inventory_id JOIN film ON inventory.film_id = film.film_id GROUP BY rating ORDER BY rating
```

**Gold result** (? rows)
_(no rows)_

**Model result** (? rows)
_(no rows)_

### ❌ `hard_longest_film_per_category` — For each category, what is the longest film? Show the category name, film title and length.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join
- **Outcome:** wrong_result — row count mismatch: expected 16, got 27
- **Efficiency (model vs gold):** 355.6ms · cost 14626 · 1441.0MB I/O · 62KB mem  **vs**  1.0ms · cost 381 · 624KB I/O · 213KB mem

**Gold SQL**
```sql
WITH ranked AS (SELECT cat.name AS category_name, f.title, f.length, ROW_NUMBER() OVER (PARTITION BY fc.category_id ORDER BY f.length DESC) AS rn FROM film f JOIN film_category fc ON f.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id) SELECT category_name, title, length FROM ranked WHERE rn = 1
```

**Model SQL**
```sql
SELECT c.name AS category_name, f.title, f.length FROM category c JOIN film_category fc ON c.category_id = fc.category_id JOIN film f ON fc.film_id = f.film_id WHERE f.length = (SELECT MAX(f2.length) FROM film f2 JOIN film_category fc2 ON f2.film_id = fc2.film_id WHERE fc2.category_id = c.category_id) ORDER BY c.name;
```

**Gold result** (16 rows)
| category_name | title | length |
| --- | --- | --- |
| Action | CRYSTAL BREAKING | 184 |
| Animation | CONTROL ANTHEM | 185 |
| Children | WORST BANGER | 185 |
| Classics | CHICAGO NORTH | 185 |
| Comedy | CONTROL ANTHEM | 185 |

**Model result** (27 rows)
| category_name | title | length |
| --- | --- | --- |
| Action | THEORY MERMAID | 184 |
| Action | CRYSTAL BREAKING | 184 |
| Animation | CONTROL ANTHEM | 185 |
| Children | WORST BANGER | 185 |
| Classics | CHICAGO NORTH | 185 |

### ❌ `hard_actor_pair_most_films` — Which pair of actors has appeared together in the most films? Show the two actor ids and the number of shared films.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** self_join, group_by, order_by, limit
- **Outcome:** exec_error — generated SQL failed: Read-only SQL execution failed: ProgrammingError
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT fa1.actor_id AS actor_a, fa2.actor_id AS actor_b, COUNT(*) AS shared_films FROM film_actor fa1 JOIN film_actor fa2 ON fa1.film_id = fa2.film_id AND fa1.actor_id < fa2.actor_id GROUP BY fa1.actor_id, fa2.actor_id ORDER BY shared_films DESC LIMIT 1
```

**Model SQL**
```sql
SELECT a1.actor_id AS actor1_id, a2.actor_id AS actor2_id, COUNT(*) AS shared_films FROM film_actor fa1 JOIN film_actor fa2 ON fa1.film_id = fa2.film_id AND fa1.actor_id < fa2.actor_id GROUP BY a1.actor_id, a2.actor_id ORDER BY shared_films DESC LIMIT 1;
```

**Gold result** (? rows)
_(no rows)_

**Model result** (? rows)
_(no rows)_

### ❌ `medium_bottom5_films_by_rentals` — Which 5 films have the fewest rentals? Show film title and rental count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 8.7ms · cost 721 · 1.9MB I/O · 243KB mem  **vs**  9.5ms · cost 721 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rentals FROM rental r JOIN inventory i ON r.inventory_id=i.inventory_id JOIN film f ON i.film_id=f.film_id GROUP BY f.film_id, f.title ORDER BY rentals ASC LIMIT 5
```

**Model SQL**
```sql
SELECT f.title, COUNT(r.rental_id) AS rental_count FROM film f LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY f.film_id, f.title ORDER BY rental_count ASC LIMIT 5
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

### ❌ `hard_lowest_revenue_category` — Which category has the lowest total revenue? Show the category name and revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 3.2ms · cost 639 · 1.8MB I/O · 40KB mem  **vs**  19.1ms · cost 1887 · 2.5MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT cat.name, SUM(p.amount) AS revenue FROM payment p JOIN rental r ON p.rental_id=r.rental_id JOIN inventory i ON r.inventory_id=i.inventory_id JOIN film_category fc ON i.film_id=fc.film_id JOIN category cat ON fc.category_id=cat.category_id GROUP BY cat.category_id, cat.name ORDER BY revenue ASC LIMIT 1
```

**Model SQL**
```sql
SELECT c.name AS category_name, SUM(p.amount) AS total_revenue FROM category c JOIN film_category fc ON c.category_id = fc.category_id JOIN inventory i ON fc.film_id = i.film_id JOIN rental r ON i.inventory_id = r.inventory_id JOIN payment_p2022_01 p ON r.rental_id = p.rental_id GROUP BY c.name ORDER BY total_revenue ASC LIMIT 1
```

**Gold result** (1 rows)
| name | revenue |
| --- | --- |
| Comedy | 9181.93 |

**Model result** (1 rows)
| category_name | total_revenue |
| --- | --- |
| Foreign | 415.06 |

### ❌ `hard_shortest_film_per_category` — For each category, which film is the shortest? Show category name, film title and length.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 1.9ms · cost 381 · 624KB I/O · 213KB mem  **vs**  2.4ms · cost 387 · 624KB I/O · 211KB mem

**Gold SQL**
```sql
WITH r AS (SELECT cat.name AS category, f.title, f.length, ROW_NUMBER() OVER (PARTITION BY cat.category_id ORDER BY f.length ASC, f.title) AS rn FROM film f JOIN film_category fc ON f.film_id=fc.film_id JOIN category cat ON fc.category_id=cat.category_id) SELECT category, title, length FROM r WHERE rn=1
```

**Model SQL**
```sql
WITH shortest_films AS (SELECT c.name AS category_name, f.title, f.length, ROW_NUMBER() OVER (PARTITION BY c.category_id ORDER BY f.length ASC) AS rn FROM category c JOIN film_category fc ON c.category_id = fc.category_id JOIN film f ON fc.film_id = f.film_id WHERE f.length IS NOT NULL) SELECT category_name, title, length FROM shortest_films WHERE rn = 1 ORDER BY category_name;
```

**Gold result** (16 rows)
| category | title | length |
| --- | --- | --- |
| Action | IRON MOON | 46 |
| Animation | KWAI HOMEWARD | 46 |
| Children | ALIEN CENTER | 46 |
| Classics | CHAMPION FLATLINERS | 51 |
| Comedy | ALIEN CENTER | 46 |

**Model result** (16 rows)
| category_name | title | length |
| --- | --- | --- |
| Action | LABYRINTH LEAGUE | 46 |
| Animation | KWAI HOMEWARD | 46 |
| Children | ALIEN CENTER | 46 |
| Classics | HALL CASSIDY | 51 |
| Comedy | ALIEN CENTER | 46 |

### ❌ `hard_running_total_monthly_payments` — For the most recent year of payments, show each month and the running cumulative revenue through that month.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, date
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 7.6ms · cost 410 · 992KB I/O · 886KB mem  **vs**  13.9ms · cost 810 · 1.9MB I/O · 886KB mem

**Gold SQL**
```sql
WITH m AS (SELECT EXTRACT(MONTH FROM payment_date) AS month, SUM(amount) AS rev FROM payment WHERE EXTRACT(YEAR FROM payment_date)=(SELECT MAX(EXTRACT(YEAR FROM payment_date)) FROM payment) GROUP BY month) SELECT month, SUM(rev) OVER (ORDER BY month) AS running_rev FROM m
```

**Model SQL**
```sql
WITH monthly_revenue AS (SELECT DATE_TRUNC('month', payment_date) AS month, SUM(amount) AS revenue FROM payment GROUP BY DATE_TRUNC('month', payment_date)) SELECT month, revenue, SUM(revenue) OVER (ORDER BY month) AS cumulative_revenue FROM monthly_revenue WHERE DATE_TRUNC('year', month) = (SELECT DATE_TRUNC('year', MAX(payment_date)) FROM payment) ORDER BY month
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
| month | revenue | cumulative_revenue |
| --- | --- | --- |
| 2022-01-01 00:00:00+00:00 | 3094.78 | 3094.78 |
| 2022-02-01 00:00:00+00:00 | 10164.97 | 13259.75 |
| 2022-03-01 00:00:00+00:00 | 11413.86 | 24673.61 |
| 2022-04-01 00:00:00+00:00 | 10759.52 | 35433.13 |
| 2022-05-01 00:00:00+00:00 | 11347.28 | 46780.41 |

### ❌ `hard_pct_revenue_per_store` — For each store, show the store id and its percentage share of total revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 1.9ms · cost 181 · 296KB I/O · 49KB mem  **vs**  14.0ms · cost 1170 · 2.4MB I/O · 755KB mem

**Gold SQL**
```sql
WITH s AS (SELECT i.store_id, SUM(p.amount) AS rev FROM payment p JOIN rental r ON p.rental_id=r.rental_id JOIN inventory i ON r.inventory_id=i.inventory_id GROUP BY i.store_id) SELECT store_id, 100.0*rev/SUM(rev) OVER () AS pct FROM s
```

**Model SQL**
```sql
SELECT s.store_id, SUM(COALESCE(p.amount, 0) + COALESCE(p2.amount, 0)) / SUM(SUM(COALESCE(p.amount, 0) + COALESCE(p2.amount, 0))) OVER () * 100 AS percentage_share FROM store s JOIN customer c ON s.store_id = c.store_id LEFT JOIN payment_p2022_01 p ON c.customer_id = p.customer_id LEFT JOIN payment_p2022_02 p2 ON c.customer_id = p2.customer_id GROUP BY s.store_id;
```

**Gold result** (2 rows)
| store_id | pct |
| --- | --- |
| 1 | 49.9725364009498563 |
| 2 | 50.0274635990501437 |

**Model result** (2 rows)
| store_id | percentage_share |
| --- | --- |
| 2 | 47.44963885055582160400 |
| 1 | 52.55036114944417839600 |

### ❌ `hard_top2_films_per_category_by_rentals` — For each category, show the 2 most rented films (category name, film title, rental count).

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 12.3ms · cost 5839 · 2.0MB I/O · 1809KB mem  **vs**  11.8ms · cost 6313 · 2.0MB I/O · 1809KB mem

**Gold SQL**
```sql
WITH r AS (SELECT cat.category_id, cat.name AS category, f.title, COUNT(*) AS rentals FROM rental rt JOIN inventory i ON rt.inventory_id=i.inventory_id JOIN film f ON i.film_id=f.film_id JOIN film_category fc ON f.film_id=fc.film_id JOIN category cat ON fc.category_id=cat.category_id GROUP BY cat.category_id, cat.name, f.film_id, f.title), ranked AS (SELECT category, title, rentals, ROW_NUMBER() OVER (PARTITION BY category_id ORDER BY rentals DESC, title) AS rn FROM r) SELECT category, title, rentals FROM ranked WHERE rn <= 2
```

**Model SQL**
```sql
WITH rental_counts AS (SELECT c.name AS category_name, f.title AS film_title, COUNT(r.rental_id) AS rental_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id JOIN film_category fc ON f.film_id = fc.film_id JOIN category c ON fc.category_id = c.category_id GROUP BY c.name, f.title) SELECT category_name, film_title, rental_count FROM (SELECT category_name, film_title, rental_count, ROW_NUMBER() OVER (PARTITION BY category_name ORDER BY rental_count DESC) AS rn FROM rental_counts) ranked WHERE rn <= 2 ORDER BY category_name, rental_count DESC;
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
| Animation | ENGLISH BULWORTH | 30 |
| Children | JUGGLER HARDLY | 32 |

### ❌ `hard_least_rented_film` — Which film has the fewest rentals? Show the film title and rental count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 8.0ms · cost 710 · 1.9MB I/O · 243KB mem  **vs**  9.8ms · cost 710 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rentals FROM rental r JOIN inventory i ON r.inventory_id=i.inventory_id JOIN film f ON i.film_id=f.film_id GROUP BY f.film_id, f.title ORDER BY rentals ASC, f.title LIMIT 1
```

**Model SQL**
```sql
SELECT f.title, COUNT(r.rental_id) AS rental_count FROM film f LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY f.film_id, f.title ORDER BY rental_count ASC LIMIT 1;
```

**Gold result** (1 rows)
| title | rentals |
| --- | --- |
| HARDLY ROBBERS | 4 |

**Model result** (1 rows)
| title | rental_count |
| --- | --- |
| TADPOLE PARK | 0 |

## Passes (showing 8 of 126)

### ✅ `easy_count_films` — How many films are there in total?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** 0.2ms · cost 77 · 512KB I/O  **vs**  0.3ms · cost 77 · 512KB I/O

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
SELECT COUNT(*) AS actor_count FROM actor
```

**Gold result** (1 rows)
| actor_count |
| --- |
| 200 |

**Model result** (1 rows)
| actor_count |
| --- |
| 200 |

### ✅ `easy_count_rentals` — How many rentals have there been in total?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** 1.6ms · cost 351 · 1.2MB I/O  **vs**  1.7ms · cost 351 · 1.2MB I/O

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
- **Efficiency (model vs gold):** 3.9ms · cost 402 · 968KB I/O  **vs**  3.6ms · cost 402 · 968KB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS payment_count FROM payment
```

**Model SQL**
```sql
SELECT COUNT(*) FROM payment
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
SELECT COUNT(*) FROM store
```

**Gold result** (1 rows)
| store_count |
| --- |
| 500 |

**Model result** (1 rows)
| count |
| --- |
| 500 |

### ✅ `easy_count_staff` — How many staff members are there?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** 0.4ms · cost 50 · 248KB I/O  **vs**  0.2ms · cost 50 · 248KB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS staff_count FROM staff
```

**Model SQL**
```sql
SELECT COUNT(*) FROM staff
```

**Gold result** (1 rows)
| staff_count |
| --- |
| 1500 |

**Model result** (1 rows)
| count |
| --- |
| 1500 |

### ✅ `easy_count_cities` — How many cities are in the data?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** 0.2ms · cost 13 · 40KB I/O  **vs**  0.1ms · cost 13 · 40KB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS city_count FROM city
```

**Model SQL**
```sql
SELECT COUNT(*) AS city_count FROM city
```

**Gold result** (1 rows)
| city_count |
| --- |
| 600 |

**Model result** (1 rows)
| city_count |
| --- |
| 600 |
