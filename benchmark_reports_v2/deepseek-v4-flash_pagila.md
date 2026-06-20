# Text-to-SQL Benchmark — deepseek-v4-flash on pagila

Provider `openai_compatible` · dialect `postgres` · 1 run(s)/case

## Summary

- **Cases:** 150 · **Execution accuracy:** 88.0%
- **By difficulty:** easy 98% · medium 88% · hard 78%
- **Median latency:** 3726 ms · **Failures:** 18
- **Efficiency:** median model/gold execution-time ratio 0.96× over 150 profiled case(s) (1.0× = as fast as the hand-written SQL).

## Failures (18)

### ❌ `easy_active_customers` — List the first and last names of active customers.

- **Difficulty:** easy · **Pass rate:** 0% (1 runs) · **Tags:** filter
- **Outcome:** wrong_result — row count mismatch: expected 584, got 599
- **Efficiency (model vs gold):** 0.1ms · cost 15 · 72KB I/O  **vs**  0.1ms · cost 16 · 72KB I/O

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

### ❌ `medium_rentals_per_store` — How many rentals came from each store? Show the store id and rental count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 2, got 500
- **Efficiency (model vs gold):** 8.1ms · cost 652 · 1.4MB I/O · 243KB mem  **vs**  7.4ms · cost 566 · 1.4MB I/O · 243KB mem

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

### ❌ `medium_revenue_per_store` — What is the total payment revenue per store? Show the store id and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 13.2ms · cost 1258 · 2.4MB I/O · 755KB mem  **vs**  7.2ms · cost 555 · 1.2MB I/O · 75KB mem

**Gold SQL**
```sql
SELECT s.store_id, SUM(p.amount) AS revenue FROM payment p JOIN staff s ON p.staff_id = s.staff_id GROUP BY s.store_id
```

**Model SQL**
```sql
SELECT s.store_id, SUM(p.amount) AS revenue FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN store s ON i.store_id = s.store_id GROUP BY s.store_id ORDER BY s.store_id;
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

### ❌ `medium_top10_cities_by_customers` — Show the top 10 cities by number of customers, highest first, with the city name and customer count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — row 0 differs from the expected result
- **Efficiency (model vs gold):** 1.2ms · cost 80 · 176KB I/O · 105KB mem  **vs**  1.4ms · cost 80 · 176KB I/O · 105KB mem

**Gold SQL**
```sql
SELECT ci.city, COUNT(*) AS customer_count FROM customer cu JOIN address a ON cu.address_id = a.address_id JOIN city ci ON a.city_id = ci.city_id GROUP BY ci.city_id, ci.city ORDER BY customer_count DESC LIMIT 10
```

**Model SQL**
```sql
SELECT c.city, COUNT(cu.customer_id) AS customer_count FROM customer cu JOIN address a ON cu.address_id = a.address_id JOIN city c ON a.city_id = c.city_id GROUP BY c.city ORDER BY customer_count DESC LIMIT 10;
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

### ❌ `medium_revenue_per_staff` — What is the total payment revenue handled by each staff member? Show the first name, last name and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 2, got 1500
- **Efficiency (model vs gold):** 8.8ms · cost 651 · 1.2MB I/O · 833KB mem  **vs**  9.5ms · cost 568 · 1.2MB I/O · 92KB mem

**Gold SQL**
```sql
SELECT s.first_name, s.last_name, SUM(p.amount) AS revenue FROM payment p JOIN staff s ON p.staff_id = s.staff_id GROUP BY s.staff_id, s.first_name, s.last_name
```

**Model SQL**
```sql
SELECT s.first_name, s.last_name, COALESCE(SUM(p.amount), 0) AS revenue FROM staff s LEFT JOIN payment p ON s.staff_id = p.staff_id GROUP BY s.staff_id, s.first_name, s.last_name ORDER BY s.staff_id;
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
| Warner | Hudson | 33489.47 |
| Lavone | O'Reilly | 33927.04 |
| Louie | Walter | 0 |
| Domenica | Armstrong | 0 |

### ❌ `medium_count_rentals_per_film` — How many times has each film been rented? Show the film title and rental count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 958, got 1000
- **Efficiency (model vs gold):** 9.6ms · cost 757 · 1.9MB I/O · 243KB mem  **vs**  10.8ms · cost 705 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rental_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.film_id, f.title
```

**Model SQL**
```sql
SELECT f.title, COALESCE(COUNT(r.rental_id), 0) AS rental_count FROM film f LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY f.film_id, f.title ORDER BY f.title;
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

### ❌ `hard_films_above_category_avg_rate` — List the films whose rental rate is above the average rental rate of their own category. Show the film title and rental rate.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** correlated_subquery, join, filter
- **Outcome:** wrong_result — row count mismatch: expected 1138, got 582
- **Efficiency (model vs gold):** 1.8ms · cost 322 · 1.2MB I/O · 95KB mem  **vs**  356.4ms · cost 251 · 1424.5MB I/O · 66KB mem

**Gold SQL**
```sql
SELECT f.title, f.rental_rate FROM film f JOIN film_category fc ON f.film_id = fc.film_id WHERE f.rental_rate > (SELECT AVG(f2.rental_rate) FROM film f2 JOIN film_category fc2 ON f2.film_id = fc2.film_id WHERE fc2.category_id = fc.category_id)
```

**Model SQL**
```sql
WITH category_avg AS (SELECT fc.category_id, AVG(f.rental_rate) AS avg_rate FROM film f JOIN film_category fc ON f.film_id = fc.film_id GROUP BY fc.category_id) SELECT DISTINCT f.title, f.rental_rate FROM film f JOIN film_category fc ON f.film_id = fc.film_id JOIN category_avg ca ON fc.category_id = ca.category_id WHERE f.rental_rate > ca.avg_rate ORDER BY f.title;
```

**Gold result** (1138 rows)
| title | rental_rate |
| --- | --- |
| BED HIGHBALL | 2.99 |
| BREAKFAST GOLDFINGER | 4.99 |
| ACE GOLDFINGER | 4.99 |
| BOWFINGER GABLES | 4.99 |
| BRANNIGAN SUNRISE | 4.99 |

**Model result** (582 rows)
| title | rental_rate |
| --- | --- |
| ACE GOLDFINGER | 4.99 |
| ADAPTATION HOLES | 2.99 |
| AFFAIR PREJUDICE | 2.99 |
| AFRICAN EGG | 2.99 |
| AGENT TRUMAN | 2.99 |

### ❌ `hard_revenue_share_per_category` — For each category, show the category name, its total payment revenue, and that revenue as a percentage of overall revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** window, join, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 15.5ms · cost 2423 · 3.9MB I/O · 755KB mem  **vs**  15.0ms · cost 1902 · 2.5MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT cat.name, SUM(p.amount) AS revenue, 100.0 * SUM(p.amount) / SUM(SUM(p.amount)) OVER () AS revenue_percentage FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film_category fc ON i.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id GROUP BY cat.category_id, cat.name
```

**Model SQL**
```sql
SELECT c.name AS category_name, COALESCE(SUM(p.amount), 0) AS total_revenue, COALESCE(SUM(p.amount), 0) * 100.0 / (SELECT SUM(amount) FROM payment) AS percentage_of_total FROM category c LEFT JOIN film_category fc ON c.category_id = fc.category_id LEFT JOIN film f ON fc.film_id = f.film_id LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id LEFT JOIN payment p ON r.rental_id = p.rental_id GROUP BY c.category_id, c.name ORDER BY c.name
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
| category_name | total_revenue | percentage_of_total |
| --- | --- | --- |
| Action | 10289.60 | 15.2627301531924450 |
| Animation | 10369.55 | 15.3813212816860440 |
| Children | 10437.05 | 15.4814451237538105 |
| Classics | 9708.77 | 14.4011756170706552 |
| Comedy | 9181.93 | 13.6197053214412909 |

### ❌ `hard_avg_rental_duration_days_per_film` — What is the average number of days each film is kept before being returned? Show the film title and average days, only for films with returned rentals.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, date, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 9.2ms · cost 877 · 1.9MB I/O · 321KB mem  **vs**  13.2ms · cost 824 · 1.9MB I/O · 577KB mem

**Gold SQL**
```sql
SELECT f.title, AVG(EXTRACT(EPOCH FROM (r.return_date - r.rental_date)) / 86400.0) AS avg_days FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id WHERE r.return_date IS NOT NULL GROUP BY f.film_id, f.title
```

**Model SQL**
```sql
SELECT f.title, AVG((r.return_date::date - r.rental_date::date)) AS avg_days FROM film f JOIN inventory i ON f.film_id = i.film_id JOIN rental r ON i.inventory_id = r.inventory_id WHERE r.return_date IS NOT NULL GROUP BY f.film_id, f.title ORDER BY f.title;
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
| title | avg_days |
| --- | --- |
| ACADEMY DINOSAUR | 5.0909090909090909 |
| ACE GOLDFINGER | 5.6666666666666667 |
| ADAPTATION HOLES | 3.4166666666666667 |
| AFFAIR PREJUDICE | 4.8181818181818182 |
| AFRICAN EGG | 7.0909090909090909 |

### ❌ `hard_staff_above_avg_revenue` — Which staff members handled more revenue than the average staff member? Show the first name, last name and revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, subquery, join, aggregation
- **Outcome:** wrong_result — row count mismatch: expected 1, got 2
- **Efficiency (model vs gold):** 10.3ms · cost 674 · 1.2MB I/O · 833KB mem  **vs**  6.1ms · cost 518 · 1.2MB I/O · 40KB mem

**Gold SQL**
```sql
WITH staff_revenue AS (SELECT staff_id, SUM(amount) AS revenue FROM payment GROUP BY staff_id) SELECT s.first_name, s.last_name, sr.revenue FROM staff_revenue sr JOIN staff s ON sr.staff_id = s.staff_id WHERE sr.revenue > (SELECT AVG(revenue) FROM staff_revenue)
```

**Model SQL**
```sql
WITH staff_revenue AS (SELECT s.staff_id, s.first_name, s.last_name, COALESCE(SUM(p.amount), 0) AS revenue FROM staff s LEFT JOIN payment p ON s.staff_id = p.staff_id GROUP BY s.staff_id, s.first_name, s.last_name), avg_revenue AS (SELECT AVG(revenue) AS avg_rev FROM staff_revenue) SELECT sr.first_name, sr.last_name, sr.revenue FROM staff_revenue sr, avg_revenue ar WHERE sr.revenue > ar.avg_rev ORDER BY sr.revenue DESC;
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
- **Efficiency (model vs gold):** 11.7ms · cost 1632 · 1.2MB I/O · 1023KB mem  **vs**  7.4ms · cost 472 · 1.2MB I/O · 105KB mem

**Gold SQL**
```sql
SELECT c.first_name, c.last_name, COUNT(*) AS rental_count FROM rental r JOIN customer c ON r.customer_id = c.customer_id GROUP BY c.customer_id, c.first_name, c.last_name ORDER BY rental_count DESC LIMIT 5
```

**Model SQL**
```sql
SELECT c.first_name, c.last_name, COUNT(DISTINCT r.rental_id) AS rental_count FROM customer c JOIN rental r ON c.customer_id = r.customer_id GROUP BY c.customer_id, c.first_name, c.last_name ORDER BY rental_count DESC LIMIT 5;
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
- **Efficiency (model vs gold):** 1.2ms · cost 391 · 1.2MB I/O  **vs**  1.2ms · cost 391 · 1.2MB I/O

**Gold SQL**
```sql
SELECT 100.0 * SUM(CASE WHEN return_date IS NULL THEN 1 ELSE 0 END) / COUNT(*) AS unreturned_percentage FROM rental
```

**Model SQL**
```sql
SELECT ROUND(100.0 * COUNT(*) FILTER (WHERE return_date IS NULL) / COUNT(*), 2) AS percentage_not_returned FROM rental;
```

**Gold result** (1 rows)
| unreturned_percentage |
| --- |
| 1.14061331338818249813 |

**Model result** (1 rows)
| percentage_not_returned |
| --- |
| 1.14 |

### ❌ `hard_top_actor_per_category` — For each category, which actor appears in the most films of that category? Show the category name, actor first name, actor last name and film count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 8.5ms · cost 1935 · 368KB I/O · 913KB mem  **vs**  5.5ms · cost 767 · 368KB I/O · 369KB mem

**Gold SQL**
```sql
WITH actor_category AS (SELECT fc.category_id, fa.actor_id, COUNT(*) AS film_count FROM film_actor fa JOIN film_category fc ON fa.film_id = fc.film_id GROUP BY fc.category_id, fa.actor_id), ranked AS (SELECT category_id, actor_id, film_count, ROW_NUMBER() OVER (PARTITION BY category_id ORDER BY film_count DESC) AS rn FROM actor_category) SELECT cat.name, a.first_name, a.last_name, r.film_count FROM ranked r JOIN category cat ON r.category_id = cat.category_id JOIN actor a ON r.actor_id = a.actor_id WHERE r.rn = 1
```

**Model SQL**
```sql
WITH actor_category_counts AS (SELECT c.category_id, c.name AS category_name, a.actor_id, a.first_name, a.last_name, COUNT(*) AS film_count FROM film_actor fa JOIN film_category fc ON fa.film_id = fc.film_id JOIN category c ON fc.category_id = c.category_id JOIN actor a ON fa.actor_id = a.actor_id GROUP BY c.category_id, c.name, a.actor_id, a.first_name, a.last_name), ranked AS (SELECT *, ROW_NUMBER() OVER (PARTITION BY category_id ORDER BY film_count DESC, actor_id) AS rn FROM actor_category_counts) SELECT category_name, first_name, last_name, film_count FROM ranked WHERE rn = 1 ORDER BY category_name;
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
- **Outcome:** wrong_result — row 0 differs from the expected result
- **Efficiency (model vs gold):** 8.0ms · cost 507 · 1.0MB I/O · 32KB mem  **vs**  9.4ms · cost 577 · 1.2MB I/O · 75KB mem

**Gold SQL**
```sql
SELECT s.store_id, SUM(p.amount) AS revenue FROM payment p JOIN staff s ON p.staff_id = s.staff_id GROUP BY s.store_id ORDER BY revenue DESC
```

**Model SQL**
```sql
SELECT c.store_id, SUM(p.amount) AS revenue FROM payment p JOIN customer c ON p.customer_id = c.customer_id GROUP BY c.store_id ORDER BY revenue DESC;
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

### ❌ `hard_longest_film_per_category` — For each category, what is the longest film? Show the category name, film title and length.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join
- **Outcome:** wrong_result — row count mismatch: expected 16, got 27
- **Efficiency (model vs gold):** 5.0ms · cost 226 · 56.2MB I/O · 48KB mem  **vs**  3.1ms · cost 381 · 624KB I/O · 213KB mem

**Gold SQL**
```sql
WITH ranked AS (SELECT cat.name AS category_name, f.title, f.length, ROW_NUMBER() OVER (PARTITION BY fc.category_id ORDER BY f.length DESC) AS rn FROM film f JOIN film_category fc ON f.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id) SELECT category_name, title, length FROM ranked WHERE rn = 1
```

**Model SQL**
```sql
SELECT c.name AS category_name, f.title, f.length FROM category c JOIN film_category fc ON c.category_id = fc.category_id JOIN film f ON fc.film_id = f.film_id WHERE (fc.category_id, f.length) IN (SELECT fc2.category_id, MAX(f2.length) FROM film_category fc2 JOIN film f2 ON fc2.film_id = f2.film_id GROUP BY fc2.category_id)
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
| Sci-Fi | CHICAGO NORTH | 185 |
| Music | DARN FORRESTER | 185 |
| Animation | CONTROL ANTHEM | 185 |
| Travel | GANGS PRIDE | 185 |
| Horror | HOME PITY | 185 |

### ❌ `hard_top5_films_by_actor_count` — Show the 5 films with the most actors, highest first, with the title and actor count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — row 1 differs from the expected result
- **Efficiency (model vs gold):** 3.3ms · cost 239 · 752KB I/O · 193KB mem  **vs**  3.9ms · cost 239 · 752KB I/O · 193KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS actor_count FROM film_actor fa JOIN film f ON fa.film_id = f.film_id GROUP BY f.film_id, f.title ORDER BY actor_count DESC LIMIT 5
```

**Model SQL**
```sql
SELECT f.title, COUNT(fa.actor_id) AS actor_count FROM film f JOIN film_actor fa ON f.film_id = fa.film_id GROUP BY f.film_id, f.title ORDER BY actor_count DESC, f.film_id LIMIT 5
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
- **Efficiency (model vs gold):** 8.5ms · cost 721 · 1.9MB I/O · 243KB mem  **vs**  9.6ms · cost 721 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rentals FROM rental r JOIN inventory i ON r.inventory_id=i.inventory_id JOIN film f ON i.film_id=f.film_id GROUP BY f.film_id, f.title ORDER BY rentals ASC LIMIT 5
```

**Model SQL**
```sql
SELECT f.title, COUNT(r.rental_id) AS rental_count
FROM film f
LEFT JOIN inventory i ON f.film_id = i.film_id
LEFT JOIN rental r ON i.inventory_id = r.inventory_id
GROUP BY f.film_id, f.title
ORDER BY rental_count ASC, f.title ASC
LIMIT 5;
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

### ❌ `hard_pct_revenue_per_store` — For each store, show the store id and its percentage share of total revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join
- **Outcome:** wrong_result — row count mismatch: expected 2, got 500
- **Efficiency (model vs gold):** 9.7ms · cost 1188 · 2.0MB I/O · 297KB mem  **vs**  14.4ms · cost 1170 · 2.4MB I/O · 755KB mem

**Gold SQL**
```sql
WITH s AS (SELECT i.store_id, SUM(p.amount) AS rev FROM payment p JOIN rental r ON p.rental_id=r.rental_id JOIN inventory i ON r.inventory_id=i.inventory_id GROUP BY i.store_id) SELECT store_id, 100.0*rev/SUM(rev) OVER () AS pct FROM s
```

**Model SQL**
```sql
WITH total_revenue AS (SELECT SUM(amount) AS total FROM payment) SELECT s.store_id, COALESCE(SUM(p.amount), 0) * 100.0 / tr.total AS percentage_share FROM store s LEFT JOIN customer c ON s.store_id = c.store_id LEFT JOIN payment p ON c.customer_id = p.customer_id CROSS JOIN total_revenue tr GROUP BY s.store_id, tr.total ORDER BY s.store_id;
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
| 1 | 54.8849532555156000 |
| 2 | 45.1150467444844000 |
| 3 | 0E-24 |
| 4 | 0E-24 |

## Passes (showing 8 of 132)

### ✅ `easy_count_films` — How many films are there in total?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** 0.4ms · cost 77 · 512KB I/O  **vs**  0.3ms · cost 77 · 512KB I/O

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
- **Efficiency (model vs gold):** 2.4ms · cost 351 · 1.2MB I/O  **vs**  1.9ms · cost 351 · 1.2MB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS rental_count FROM rental
```

**Model SQL**
```sql
SELECT COUNT(*) FROM rental;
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
- **Efficiency (model vs gold):** 3.4ms · cost 402 · 968KB I/O  **vs**  4.1ms · cost 402 · 968KB I/O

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
- **Efficiency (model vs gold):** 0.1ms · cost 24 · 8KB I/O  **vs**  0.1ms · cost 24 · 8KB I/O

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
SELECT COUNT(*) FROM store;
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
- **Efficiency (model vs gold):** 0.3ms · cost 50 · 248KB I/O  **vs**  0.2ms · cost 50 · 248KB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS staff_count FROM staff
```

**Model SQL**
```sql
SELECT COUNT(*) AS staff_count FROM staff;
```

**Gold result** (1 rows)
| staff_count |
| --- |
| 1500 |

**Model result** (1 rows)
| staff_count |
| --- |
| 1500 |
