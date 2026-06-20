# Text-to-SQL Benchmark — deepseek-v4-pro on pagila

Provider `openai_compatible` · dialect `postgres` · 1 run(s)/case

## Summary

- **Cases:** 150 · **Execution accuracy:** 85.3%
- **By difficulty:** easy 100% · medium 82% · hard 74%
- **Median latency:** 6755 ms · **Failures:** 22
- **Efficiency:** median model/gold execution-time ratio 0.99× over 147 profiled case(s) (1.0× = as fast as the hand-written SQL).

## Failures (22)

### ❌ `medium_top10_films_by_rentals` — Show the 10 most rented films, highest first, with the title and rental count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — row 3 differs from the expected result
- **Efficiency (model vs gold):** 11.3ms · cost 1887 · 1.9MB I/O · 1051KB mem  **vs**  8.1ms · cost 726 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rental_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.film_id, f.title ORDER BY rental_count DESC LIMIT 10
```

**Model SQL**
```sql
SELECT f.title, COUNT(DISTINCT r.rental_id) AS rental_count FROM film f JOIN inventory i ON f.film_id = i.film_id JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY f.film_id, f.title ORDER BY rental_count DESC, f.film_id LIMIT 10;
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
| FORWARD TEMPLE | 32 |
| GRIT CLOCKWORK | 32 |
| JUGGLER HARDLY | 32 |

### ❌ `medium_revenue_per_store` — What is the total payment revenue per store? Show the store id and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 2, got 500
- **Efficiency (model vs gold):** 12.8ms · cost 1258 · 2.4MB I/O · 755KB mem  **vs**  6.5ms · cost 555 · 1.2MB I/O · 75KB mem

**Gold SQL**
```sql
SELECT s.store_id, SUM(p.amount) AS revenue FROM payment p JOIN staff s ON p.staff_id = s.staff_id GROUP BY s.store_id
```

**Model SQL**
```sql
SELECT s.store_id, COALESCE(SUM(p.amount), 0) AS revenue FROM store s LEFT JOIN inventory i ON s.store_id = i.store_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id LEFT JOIN payment p ON r.rental_id = p.rental_id GROUP BY s.store_id ORDER BY s.store_id
```

**Gold result** (2 rows)
| store_id | revenue |
| --- | --- |
| 33 | 33927.04 |
| 25 | 33489.47 |

**Model result** (500 rows)
| store_id | revenue |
| --- | --- |
| 0 | 0 |
| 1 | 33689.74 |
| 2 | 33726.77 |
| 3 | 0 |
| 4 | 0 |

### ❌ `medium_customers_per_store` — How many customers belong to each store? Show the store id and customer count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 2, got 500
- **Efficiency (model vs gold):** 1.3ms · cost 63 · 104KB I/O · 73KB mem  **vs**  0.4ms · cost 18 · 72KB I/O · 24KB mem

**Gold SQL**
```sql
SELECT store_id, COUNT(*) AS customer_count FROM customer GROUP BY store_id
```

**Model SQL**
```sql
SELECT s.store_id, COALESCE(COUNT(c.customer_id), 0) AS customer_count FROM store s LEFT JOIN customer c ON s.store_id = c.store_id GROUP BY s.store_id ORDER BY s.store_id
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
- **Efficiency (model vs gold):** 7.7ms · cost 596 · 1.4MB I/O · 193KB mem  **vs**  4.3ms · cost 391 · 1.2MB I/O · 24KB mem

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
- **Outcome:** wrong_result — row 0 differs from the expected result
- **Efficiency (model vs gold):** 1.0ms · cost 80 · 176KB I/O · 105KB mem  **vs**  1.8ms · cost 80 · 176KB I/O · 105KB mem

**Gold SQL**
```sql
SELECT ci.city, COUNT(*) AS customer_count FROM customer cu JOIN address a ON cu.address_id = a.address_id JOIN city ci ON a.city_id = ci.city_id GROUP BY ci.city_id, ci.city ORDER BY customer_count DESC LIMIT 10
```

**Model SQL**
```sql
SELECT c.city, COUNT(*) AS customer_count FROM customer cu JOIN address a ON cu.address_id = a.address_id JOIN city c ON a.city_id = c.city_id GROUP BY c.city ORDER BY customer_count DESC LIMIT 10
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

### ❌ `medium_inventory_per_store` — How many inventory items does each store hold? Show the store id and inventory count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 2, got 500
- **Efficiency (model vs gold):** 4.2ms · cost 155 · 272KB I/O · 73KB mem  **vs**  2.2ms · cost 99 · 240KB I/O · 24KB mem

**Gold SQL**
```sql
SELECT store_id, COUNT(*) AS inventory_count FROM inventory GROUP BY store_id
```

**Model SQL**
```sql
SELECT s.store_id, COALESCE(COUNT(i.inventory_id), 0) AS inventory_count FROM store s LEFT JOIN inventory i ON s.store_id = i.store_id GROUP BY s.store_id ORDER BY s.store_id;
```

**Gold result** (2 rows)
| store_id | inventory_count |
| --- | --- |
| 1 | 2270 |
| 2 | 2311 |

**Model result** (500 rows)
| store_id | inventory_count |
| --- | --- |
| 0 | 0 |
| 1 | 2270 |
| 2 | 2311 |
| 3 | 0 |
| 4 | 0 |

### ❌ `medium_revenue_per_staff` — What is the total payment revenue handled by each staff member? Show the first name, last name and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 2, got 1500
- **Efficiency (model vs gold):** 8.9ms · cost 568 · 1.2MB I/O · 833KB mem  **vs**  9.7ms · cost 568 · 1.2MB I/O · 92KB mem

**Gold SQL**
```sql
SELECT s.first_name, s.last_name, SUM(p.amount) AS revenue FROM payment p JOIN staff s ON p.staff_id = s.staff_id GROUP BY s.staff_id, s.first_name, s.last_name
```

**Model SQL**
```sql
SELECT s.first_name, s.last_name, COALESCE(SUM(p.amount), 0) AS revenue FROM staff s LEFT JOIN payment p ON s.staff_id = p.staff_id GROUP BY s.staff_id, s.first_name, s.last_name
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

### ❌ `medium_count_rentals_per_film` — How many times has each film been rented? Show the film title and rental count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 958, got 1000
- **Efficiency (model vs gold):** 12.5ms · cost 1918 · 1.9MB I/O · 1053KB mem  **vs**  9.2ms · cost 705 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rental_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.film_id, f.title
```

**Model SQL**
```sql
SELECT f.title, COUNT(DISTINCT r.rental_id) AS rental_count FROM film f LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY f.film_id, f.title ORDER BY f.title;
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

### ❌ `hard_top_film_per_category_by_revenue` — For each category, which film generated the most payment revenue? Show the category name, film title and revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join, aggregation
- **Outcome:** no_sql — model produced no SQL
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
WITH film_revenue AS (SELECT fc.category_id, f.title, SUM(p.amount) AS revenue FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id JOIN film_category fc ON f.film_id = fc.film_id GROUP BY fc.category_id, f.film_id, f.title), ranked AS (SELECT category_id, title, revenue, ROW_NUMBER() OVER (PARTITION BY category_id ORDER BY revenue DESC) AS rn FROM film_revenue) SELECT cat.name, r.title, r.revenue FROM ranked r JOIN category cat ON r.category_id = cat.category_id WHERE r.rn = 1
```

**Model SQL**
```sql
-- (model produced no SQL)
```

**Gold result** (? rows)
_(no rows)_

**Model result** (? rows)
_(no rows)_

### ❌ `hard_films_never_rented` — List the titles of films that have never been rented.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** subquery, anti_join
- **Outcome:** wrong_result — row count mismatch: expected 42, got 43
- **Efficiency (model vs gold):** 7.3ms · cost 614 · 1.9MB I/O · 243KB mem  **vs**  8.2ms · cost 767 · 1.9MB I/O · 693KB mem

**Gold SQL**
```sql
SELECT f.title FROM film f WHERE NOT EXISTS (SELECT 1 FROM inventory i JOIN rental r ON i.inventory_id = r.inventory_id WHERE i.film_id = f.film_id)
```

**Model SQL**
```sql
SELECT f.title FROM film f LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id WHERE r.rental_id IS NULL;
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
| SKY MIRACLE |
| KILL BROTHERHOOD |
| SISTER FREDDY |
| GLADIATOR WESTWARD |

### ❌ `hard_revenue_share_per_category` — For each category, show the category name, its total payment revenue, and that revenue as a percentage of overall revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** window, join, aggregation
- **Outcome:** invalid_sql — generated SQL failed read-only validation
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT cat.name, SUM(p.amount) AS revenue, 100.0 * SUM(p.amount) / SUM(SUM(p.amount)) OVER () AS revenue_percentage FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film_category fc ON i.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id GROUP BY cat.category_id, cat.name
```

**Model SQL**
```sql
WITH overall AS (\n  SELECT SUM(amount) AS total\n  FROM payment\n)\nSELECT \n
```

**Gold result** (? rows)
_(no rows)_

**Model result** (? rows)
_(no rows)_

### ❌ `hard_avg_rental_duration_days_per_film` — What is the average number of days each film is kept before being returned? Show the film title and average days, only for films with returned rentals.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, date, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 9.9ms · cost 787 · 1.9MB I/O · 577KB mem  **vs**  14.2ms · cost 824 · 1.9MB I/O · 577KB mem

**Gold SQL**
```sql
SELECT f.title, AVG(EXTRACT(EPOCH FROM (r.return_date - r.rental_date)) / 86400.0) AS avg_days FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id WHERE r.return_date IS NOT NULL GROUP BY f.film_id, f.title
```

**Model SQL**
```sql
SELECT f.title, AVG(EXTRACT(EPOCH FROM (r.return_date - r.rental_date))) / 86400 AS avg_days FROM film f JOIN inventory i ON f.film_id = i.film_id JOIN rental r ON i.inventory_id = r.inventory_id WHERE r.return_date IS NOT NULL GROUP BY f.film_id, f.title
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
| PAJAMA JAWBREAKER | 4.6913690476190476 |
| EFFECT GLADIATOR | 5.7270543981481481 |
| BALLOON HOMEWARD | 5.5979770531400966 |
| VOYAGE LEGALLY | 5.4620535714285714 |
| BIKINI BORROWERS | 5.9967728758169935 |

### ❌ `hard_staff_above_avg_revenue` — Which staff members handled more revenue than the average staff member? Show the first name, last name and revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, subquery, join, aggregation
- **Outcome:** wrong_result — row count mismatch: expected 1, got 2
- **Efficiency (model vs gold):** 9.0ms · cost 635 · 1.2MB I/O · 833KB mem  **vs**  5.3ms · cost 518 · 1.2MB I/O · 40KB mem

**Gold SQL**
```sql
WITH staff_revenue AS (SELECT staff_id, SUM(amount) AS revenue FROM payment GROUP BY staff_id) SELECT s.first_name, s.last_name, sr.revenue FROM staff_revenue sr JOIN staff s ON sr.staff_id = s.staff_id WHERE sr.revenue > (SELECT AVG(revenue) FROM staff_revenue)
```

**Model SQL**
```sql
WITH staff_revenue AS (
  SELECT s.staff_id, s.first_name, s.last_name, COALESCE(SUM(p.amount), 0) AS revenue
  FROM staff s
  LEFT JOIN payment p ON s.staff_id = p.staff_id
  GROUP BY s.staff_id, s.first_name, s.last_name
)
SELECT first_name, last_name, revenue
FROM staff_revenue
WHERE revenue > (SELECT AVG(revenue) FROM staff_revenue);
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

### ❌ `hard_percentage_unreturned_rentals` — What percentage of all rentals have not yet been returned?

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, conditional
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 3.9ms · cost 391 · 1.2MB I/O  **vs**  2.8ms · cost 391 · 1.2MB I/O

**Gold SQL**
```sql
SELECT 100.0 * SUM(CASE WHEN return_date IS NULL THEN 1 ELSE 0 END) / COUNT(*) AS unreturned_percentage FROM rental
```

**Model SQL**
```sql
SELECT ROUND(100.0 * COUNT(*) FILTER (WHERE return_date IS NULL) / COUNT(*), 2) AS not_returned_percentage FROM rental;
```

**Gold result** (1 rows)
| unreturned_percentage |
| --- |
| 1.14061331338818249813 |

**Model result** (1 rows)
| not_returned_percentage |
| --- |
| 1.14 |

### ❌ `hard_top_actor_per_category` — For each category, which actor appears in the most films of that category? Show the category name, actor first name, actor last name and film count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join, aggregation
- **Outcome:** pipeline_error — pipeline raised TokenError
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
WITH actor_category AS (SELECT fc.category_id, fa.actor_id, COUNT(*) AS film_count FROM film_actor fa JOIN film_category fc ON fa.film_id = fc.film_id GROUP BY fc.category_id, fa.actor_id), ranked AS (SELECT category_id, actor_id, film_count, ROW_NUMBER() OVER (PARTITION BY category_id ORDER BY film_count DESC) AS rn FROM actor_category) SELECT cat.name, a.first_name, a.last_name, r.film_count FROM ranked r JOIN category cat ON r.category_id = cat.category_id JOIN actor a ON r.actor_id = a.actor_id WHERE r.rn = 1
```

**Model SQL**
```sql
-- (model produced no SQL)
```

**Gold result** (? rows)
_(no rows)_

**Model result** (? rows)
_(no rows)_

### ❌ `hard_revenue_per_rating_share` — For each rating, show the rating, the total payment revenue, and that revenue as a percentage of overall revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** window, join, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 12.3ms · cost 1701 · 3.8MB I/O · 755KB mem  **vs**  11.6ms · cost 1299 · 2.9MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT f.rating, SUM(p.amount) AS revenue, 100.0 * SUM(p.amount) / SUM(SUM(p.amount)) OVER () AS revenue_percentage FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.rating
```

**Model SQL**
```sql
SELECT f.rating, SUM(p.amount) AS total_revenue, ROUND(SUM(p.amount) * 100.0 / (SELECT SUM(amount) FROM payment), 2) AS revenue_percentage FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.rating ORDER BY f.rating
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
| rating | total_revenue | revenue_percentage |
| --- | --- | --- |
| G | 11664.23 | 17.30 |
| PG | 13337.91 | 19.78 |
| PG-13 | 15259.16 | 22.63 |
| R | 13270.19 | 19.68 |
| NC-17 | 13885.02 | 20.60 |

### ❌ `hard_longest_film_per_category` — For each category, what is the longest film? Show the category name, film title and length.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 1.9ms · cost 387 · 624KB I/O · 222KB mem  **vs**  1.6ms · cost 381 · 624KB I/O · 213KB mem

**Gold SQL**
```sql
WITH ranked AS (SELECT cat.name AS category_name, f.title, f.length, ROW_NUMBER() OVER (PARTITION BY fc.category_id ORDER BY f.length DESC) AS rn FROM film f JOIN film_category fc ON f.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id) SELECT category_name, title, length FROM ranked WHERE rn = 1
```

**Model SQL**
```sql
WITH ranked AS (
  SELECT c.name AS category_name, f.title, f.length, ROW_NUMBER() OVER (PARTITION BY fc.category_id ORDER BY f.length DESC, f.film_id) AS rn
  FROM category c
  JOIN film_category fc ON c.category_id = fc.category_id
  JOIN film f ON fc.film_id = f.film_id
)
SELECT category_name, title, length
FROM ranked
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

### ❌ `hard_top5_films_by_actor_count` — Show the 5 films with the most actors, highest first, with the title and actor count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — row 1 differs from the expected result
- **Efficiency (model vs gold):** 2.3ms · cost 592 · 752KB I/O · 420KB mem  **vs**  1.2ms · cost 239 · 752KB I/O · 193KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS actor_count FROM film_actor fa JOIN film f ON fa.film_id = f.film_id GROUP BY f.film_id, f.title ORDER BY actor_count DESC LIMIT 5
```

**Model SQL**
```sql
SELECT f.title, COUNT(DISTINCT fa.actor_id) AS actor_count FROM film f JOIN film_actor fa ON f.film_id = fa.film_id GROUP BY f.film_id, f.title ORDER BY actor_count DESC LIMIT 5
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
- **Efficiency (model vs gold):** 5.6ms · cost 721 · 1.9MB I/O · 243KB mem  **vs**  6.6ms · cost 721 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rentals FROM rental r JOIN inventory i ON r.inventory_id=i.inventory_id JOIN film f ON i.film_id=f.film_id GROUP BY f.film_id, f.title ORDER BY rentals ASC LIMIT 5
```

**Model SQL**
```sql
SELECT f.title, COUNT(r.rental_id) AS rental_count FROM film f LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY f.film_id ORDER BY rental_count ASC, f.film_id ASC LIMIT 5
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

### ❌ `hard_films_below_category_avg_rate` — Which films have a rental rate below the average rental rate of their own category? Show film title and rental rate.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** correlated_subquery, join, filter
- **Outcome:** wrong_result — row count mismatch: expected 1133, got 590
- **Efficiency (model vs gold):** 329.6ms · cost 295 · 1424.5MB I/O · 93KB mem  **vs**  334.1ms · cost 251 · 1424.5MB I/O · 66KB mem

**Gold SQL**
```sql
SELECT f.title, f.rental_rate FROM film f JOIN film_category fc ON f.film_id=fc.film_id WHERE f.rental_rate < (SELECT AVG(f2.rental_rate) FROM film f2 JOIN film_category fc2 ON f2.film_id=fc2.film_id WHERE fc2.category_id=fc.category_id)
```

**Model SQL**
```sql
SELECT DISTINCT f.title, f.rental_rate
FROM film f
JOIN film_category fc ON f.film_id = fc.film_id
WHERE f.rental_rate < (
    SELECT AVG(f2.rental_rate)
    FROM film f2
    JOIN film_category fc2 ON f2.film_id = fc2.film_id
    WHERE fc2.category_id = fc.category_id
)
ORDER BY f.title
```

**Gold result** (1133 rows)
| title | rental_rate |
| --- | --- |
| BAREFOOT MANCHURIAN | 2.99 |
| ARMAGEDDON LOST | 0.99 |
| AFRICAN EGG | 2.99 |
| ARIZONA BANG | 2.99 |
| ALASKA PHANTOM | 0.99 |

**Model result** (590 rows)
| title | rental_rate |
| --- | --- |
| ACADEMY DINOSAUR | 0.99 |
| ADAPTATION HOLES | 2.99 |
| AFFAIR PREJUDICE | 2.99 |
| AFRICAN EGG | 2.99 |
| AGENT TRUMAN | 2.99 |

### ❌ `hard_pct_revenue_per_store` — For each store, show the store id and its percentage share of total revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join
- **Outcome:** wrong_result — row count mismatch: expected 2, got 500
- **Efficiency (model vs gold):** 12.1ms · cost 1669 · 3.3MB I/O · 755KB mem  **vs**  8.8ms · cost 1170 · 2.4MB I/O · 755KB mem

**Gold SQL**
```sql
WITH s AS (SELECT i.store_id, SUM(p.amount) AS rev FROM payment p JOIN rental r ON p.rental_id=r.rental_id JOIN inventory i ON r.inventory_id=i.inventory_id GROUP BY i.store_id) SELECT store_id, 100.0*rev/SUM(rev) OVER () AS pct FROM s
```

**Model SQL**
```sql
WITH total_revenue AS (
    SELECT SUM(amount) AS total
    FROM payment
),
store_revenue AS (
    SELECT
        s.store_id,
        COALESCE(SUM(p.amount), 0) AS revenue
    FROM store s
    LEFT JOIN inventory i ON s.store_id = i.store_id
    LEFT JOIN rental r ON i.inventory_id = r.inventory_id
    LEFT JOIN payment p ON r.rental_id = p.rental_id
    GROUP BY s.store_id
)
SELECT
    sr.store_id,
    CASE
        WHEN tr.total = 0 THEN 0
        ELSE (sr.revenue / tr.total) * 100.0
    END AS percentage_share
FROM store_revenue sr
CROSS JOIN total_revenue tr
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
| 0 | 0E-25 |
| 1 | 49.972536400949856348000 |
| 2 | 50.027463599050143652000 |
| 3 | 0E-25 |
| 4 | 0E-25 |

### ❌ `hard_least_rented_film` — Which film has the fewest rentals? Show the film title and rental count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 8.9ms · cost 710 · 1.9MB I/O · 243KB mem  **vs**  9.5ms · cost 710 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rentals FROM rental r JOIN inventory i ON r.inventory_id=i.inventory_id JOIN film f ON i.film_id=f.film_id GROUP BY f.film_id, f.title ORDER BY rentals ASC, f.title LIMIT 1
```

**Model SQL**
```sql
SELECT f.title, COUNT(r.rental_id) AS rental_count FROM film f LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY f.film_id, f.title ORDER BY rental_count ASC, f.film_id ASC LIMIT 1
```

**Gold result** (1 rows)
| title | rentals |
| --- | --- |
| HARDLY ROBBERS | 4 |

**Model result** (1 rows)
| title | rental_count |
| --- | --- |
| ALICE FANTASIA | 0 |

## Passes (showing 8 of 128)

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
SELECT COUNT(*) AS total_films FROM film;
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
- **Efficiency (model vs gold):** 0.2ms · cost 16 · 72KB I/O  **vs**  0.2ms · cost 16 · 72KB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS customer_count FROM customer
```

**Model SQL**
```sql
SELECT COUNT(*) FROM customer
```

**Gold result** (1 rows)
| customer_count |
| --- |
| 599 |

**Model result** (1 rows)
| count |
| --- |
| 599 |

### ✅ `easy_count_actors` — How many actors are there?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** 0.3ms · cost 5 · 16KB I/O  **vs**  0.1ms · cost 5 · 16KB I/O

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
- **Efficiency (model vs gold):** 2.5ms · cost 351 · 1.2MB I/O  **vs**  2.7ms · cost 351 · 1.2MB I/O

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
- **Efficiency (model vs gold):** 4.3ms · cost 402 · 968KB I/O  **vs**  3.3ms · cost 402 · 968KB I/O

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
- **Efficiency (model vs gold):** 0.1ms · cost 24 · 8KB I/O  **vs**  0.1ms · cost 24 · 8KB I/O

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
- **Efficiency (model vs gold):** 0.2ms · cost 10 · 32KB I/O  **vs**  0.1ms · cost 10 · 32KB I/O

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
- **Efficiency (model vs gold):** 0.6ms · cost 50 · 248KB I/O  **vs**  0.5ms · cost 50 · 248KB I/O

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
