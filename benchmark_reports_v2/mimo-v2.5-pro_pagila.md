# Text-to-SQL Benchmark — mimo-v2.5-pro on pagila

Provider `openai_compatible` · dialect `postgres` · 1 run(s)/case

## Summary

- **Cases:** 150 · **Execution accuracy:** 86.0%
- **By difficulty:** easy 100% · medium 86% · hard 72%
- **Median latency:** 4377 ms · **Failures:** 21
- **Efficiency:** median model/gold execution-time ratio 0.91× over 150 profiled case(s) (1.0× = as fast as the hand-written SQL).

## Failures (21)

### ❌ `medium_revenue_per_category` — What is the total payment revenue per film category? Show the category name and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 3.6ms · cost 1214 · 1.1MB I/O · 145KB mem  **vs**  19.9ms · cost 1882 · 2.5MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT cat.name, SUM(p.amount) AS revenue FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film_category fc ON i.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id GROUP BY cat.category_id, cat.name
```

**Model SQL**
```sql
SELECT c.name AS category_name, SUM(p.amount) AS total_revenue FROM category c JOIN film_category fc ON c.category_id = fc.category_id JOIN payment p ON fc.film_id = p.rental_id GROUP BY c.category_id, c.name ORDER BY total_revenue DESC;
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
| category_name | total_revenue |
| --- | --- |
| Documentary | 662.55 |
| Action | 649.51 |
| Animation | 646.52 |
| Music | 643.48 |
| Comedy | 633.57 |

### ❌ `medium_rentals_per_store` — How many rentals came from each store? Show the store id and rental count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 2, got 500
- **Efficiency (model vs gold):** 8.0ms · cost 652 · 1.4MB I/O · 243KB mem  **vs**  6.7ms · cost 566 · 1.4MB I/O · 243KB mem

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
- **Efficiency (model vs gold):** 6.4ms · cost 507 · 1.0MB I/O · 32KB mem  **vs**  7.8ms · cost 555 · 1.2MB I/O · 75KB mem

**Gold SQL**
```sql
SELECT s.store_id, SUM(p.amount) AS revenue FROM payment p JOIN staff s ON p.staff_id = s.staff_id GROUP BY s.store_id
```

**Model SQL**
```sql
SELECT c.store_id, SUM(p.amount) AS total_revenue FROM payment p JOIN customer c ON p.customer_id = c.customer_id GROUP BY c.store_id
```

**Gold result** (2 rows)
| store_id | revenue |
| --- | --- |
| 33 | 33927.04 |
| 25 | 33489.47 |

**Model result** (2 rows)
| store_id | total_revenue |
| --- | --- |
| 1 | 37001.52 |
| 2 | 30414.99 |

### ❌ `medium_top10_cities_by_customers` — Show the top 10 cities by number of customers, highest first, with the city name and customer count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — row 0 differs from the expected result
- **Efficiency (model vs gold):** 1.7ms · cost 80 · 176KB I/O · 105KB mem  **vs**  1.2ms · cost 80 · 176KB I/O · 105KB mem

**Gold SQL**
```sql
SELECT ci.city, COUNT(*) AS customer_count FROM customer cu JOIN address a ON cu.address_id = a.address_id JOIN city ci ON a.city_id = ci.city_id GROUP BY ci.city_id, ci.city ORDER BY customer_count DESC LIMIT 10
```

**Model SQL**
```sql
SELECT c.city, COUNT(cust.customer_id) AS customer_count FROM city c LEFT JOIN address a ON c.city_id = a.city_id LEFT JOIN customer cust ON a.address_id = cust.address_id GROUP BY c.city ORDER BY customer_count DESC LIMIT 10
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

### ❌ `medium_categories_avg_length_over_120` — Which categories have an average film length greater than 120 minutes? Show the category name and average length.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by, having
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 2.6ms · cost 218 · 624KB I/O · 73KB mem  **vs**  2.6ms · cost 200 · 624KB I/O · 73KB mem

**Gold SQL**
```sql
SELECT cat.name, AVG(f.length) AS avg_length FROM film f JOIN film_category fc ON f.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id GROUP BY cat.category_id, cat.name HAVING AVG(f.length) > 120
```

**Model SQL**
```sql
SELECT c.name AS category_name, ROUND(AVG(f.length), 2) AS average_length FROM category c INNER JOIN film_category fc ON c.category_id = fc.category_id INNER JOIN film f ON fc.film_id = f.film_id GROUP BY c.category_id, c.name HAVING AVG(f.length) > 120 ORDER BY average_length DESC;
```

**Gold result** (1 rows)
| name | avg_length |
| --- | --- |
| Music | 120.4934210526315789 |

**Model result** (1 rows)
| category_name | average_length |
| --- | --- |
| Music | 120.49 |

### ❌ `medium_count_rentals_per_film` — How many times has each film been rented? Show the film title and rental count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 958, got 1000
- **Efficiency (model vs gold):** 9.6ms · cost 757 · 1.9MB I/O · 243KB mem  **vs**  10.7ms · cost 705 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rental_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.film_id, f.title
```

**Model SQL**
```sql
SELECT f.title, COUNT(r.rental_id) AS rental_count FROM film f LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY f.title ORDER BY f.title;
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

### ❌ `hard_percentage_films_rated_r` — What percentage of films are rated R?

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, conditional
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 0.5ms · cost 82 · 512KB I/O  **vs**  0.4ms · cost 82 · 512KB I/O

**Gold SQL**
```sql
SELECT 100.0 * SUM(CASE WHEN rating = 'R' THEN 1 ELSE 0 END) / COUNT(*) AS r_percentage FROM film
```

**Model SQL**
```sql
SELECT ROUND(COUNT(CASE WHEN rating = 'R' THEN 1 END) * 100.0 / COUNT(*), 2) AS r_percentage FROM film
```

**Gold result** (1 rows)
| r_percentage |
| --- |
| 19.5000000000000000 |

**Model result** (1 rows)
| r_percentage |
| --- |
| 19.50 |

### ❌ `hard_revenue_share_per_category` — For each category, show the category name, its total payment revenue, and that revenue as a percentage of overall revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** window, join, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 13.9ms · cost 2083 · 3.0MB I/O · 755KB mem  **vs**  15.4ms · cost 1902 · 2.5MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT cat.name, SUM(p.amount) AS revenue, 100.0 * SUM(p.amount) / SUM(SUM(p.amount)) OVER () AS revenue_percentage FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film_category fc ON i.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id GROUP BY cat.category_id, cat.name
```

**Model SQL**
```sql
WITH category_revenue AS (
  SELECT
    c.category_id,
    c.name AS category_name,
    SUM(p.amount) AS total_revenue
  FROM category c
  LEFT JOIN film_category fc ON c.category_id = fc.category_id
  LEFT JOIN film f ON fc.film_id = f.film_id
  LEFT JOIN inventory i ON f.film_id = i.film_id
  LEFT JOIN rental r ON i.inventory_id = r.inventory_id
  LEFT JOIN payment p ON r.rental_id = p.rental_id
  GROUP BY c.category_id, c.name
),
overall AS (
  SELECT SUM(total_revenue) AS overall_revenue FROM category_revenue
)
SELECT
  cr.category_name,
  COALESCE(cr.total_revenue, 0) AS total_payment_revenue,
  ROUND(
    COALESCE(cr.total_revenue, 0) / o.overall_revenue * 100,
    2
  ) AS revenue_percentage
FROM category_revenue cr
CROSS JOIN overall o
ORDER BY cr.category_name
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
| Action | 10289.60 | 6.45 |
| Animation | 10369.55 | 6.50 |
| Children | 10437.05 | 6.54 |
| Classics | 9708.77 | 6.09 |
| Comedy | 9181.93 | 5.76 |

### ❌ `hard_avg_rental_duration_days_per_film` — What is the average number of days each film is kept before being returned? Show the film title and average days, only for films with returned rentals.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, date, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 9.4ms · cost 837 · 1.9MB I/O · 577KB mem  **vs**  13.0ms · cost 824 · 1.9MB I/O · 577KB mem

**Gold SQL**
```sql
SELECT f.title, AVG(EXTRACT(EPOCH FROM (r.return_date - r.rental_date)) / 86400.0) AS avg_days FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id WHERE r.return_date IS NOT NULL GROUP BY f.film_id, f.title
```

**Model SQL**
```sql
SELECT f.title, AVG(EXTRACT(DAY FROM (r.return_date - r.rental_date))) AS avg_days_kept FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id WHERE r.return_date IS NOT NULL GROUP BY f.film_id, f.title ORDER BY f.title;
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

### ❌ `hard_percentage_unreturned_rentals` — What percentage of all rentals have not yet been returned?

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, conditional
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 3.0ms · cost 391 · 1.2MB I/O  **vs**  4.3ms · cost 391 · 1.2MB I/O

**Gold SQL**
```sql
SELECT 100.0 * SUM(CASE WHEN return_date IS NULL THEN 1 ELSE 0 END) / COUNT(*) AS unreturned_percentage FROM rental
```

**Model SQL**
```sql
SELECT ROUND(COUNT(*) FILTER (WHERE return_date IS NULL) * 100.0 / COUNT(*), 2) AS percentage_not_returned FROM rental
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
- **Efficiency (model vs gold):** 24.3ms · cost 2188 · 1.9MB I/O · 1771KB mem  **vs**  10.6ms · cost 809 · 1.9MB I/O · 886KB mem

**Gold SQL**
```sql
SELECT EXTRACT(MONTH FROM payment_date) AS month, SUM(amount) AS revenue FROM payment WHERE EXTRACT(YEAR FROM payment_date) = (SELECT MAX(EXTRACT(YEAR FROM payment_date)) FROM payment) GROUP BY EXTRACT(MONTH FROM payment_date)
```

**Model SQL**
```sql
WITH all_payments AS (SELECT payment_date, amount FROM payment UNION ALL SELECT payment_date, amount FROM payment_p2022_01 UNION ALL SELECT payment_date, amount FROM payment_p2022_02 UNION ALL SELECT payment_date, amount FROM payment_p2022_03 UNION ALL SELECT payment_date, amount FROM payment_p2022_04 UNION ALL SELECT payment_date, amount FROM payment_p2022_05 UNION ALL SELECT payment_date, amount FROM payment_p2022_06 UNION ALL SELECT payment_date, amount FROM payment_p2022_07), latest_year AS (SELECT EXTRACT(YEAR FROM MAX(payment_date)) AS max_year FROM all_payments) SELECT EXTRACT(MONTH FROM ap.payment_date) AS month, SUM(ap.amount) AS revenue FROM all_payments ap CROSS JOIN latest_year ly WHERE EXTRACT(YEAR FROM ap.payment_date) = ly.max_year GROUP BY EXTRACT(MONTH FROM ap.payment_date) ORDER BY month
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
- **Efficiency (model vs gold):** 13.3ms · cost 2345 · 368KB I/O · 1046KB mem  **vs**  6.3ms · cost 767 · 368KB I/O · 369KB mem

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
        COUNT(DISTINCT fa.film_id) AS film_count,
        ROW_NUMBER() OVER (PARTITION BY c.category_id ORDER BY COUNT(DISTINCT fa.film_id) DESC, a.actor_id) AS rn
    FROM category c
    JOIN film_category fc ON c.category_id = fc.category_id
    JOIN film_actor fa ON fc.film_id = fa.film_id
    JOIN actor a ON fa.actor_id = a.actor_id
    GROUP BY c.category_id, c.name, a.actor_id, a.first_name, a.last_name
)
SELECT category_name, first_name, last_name, film_count
FROM actor_category_counts
WHERE rn = 1
ORDER BY category_name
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
- **Efficiency (model vs gold):** 12.0ms · cost 920 · 1.8MB I/O · 32KB mem  **vs**  7.7ms · cost 577 · 1.2MB I/O · 75KB mem

**Gold SQL**
```sql
SELECT s.store_id, SUM(p.amount) AS revenue FROM payment p JOIN staff s ON p.staff_id = s.staff_id GROUP BY s.store_id ORDER BY revenue DESC
```

**Model SQL**
```sql
WITH all_payments AS (SELECT customer_id, amount FROM payment UNION ALL SELECT customer_id, amount FROM payment_p2022_01 UNION ALL SELECT customer_id, amount FROM payment_p2022_02 UNION ALL SELECT customer_id, amount FROM payment_p2022_03 UNION ALL SELECT customer_id, amount FROM payment_p2022_04 UNION ALL SELECT customer_id, amount FROM payment_p2022_05 UNION ALL SELECT customer_id, amount FROM payment_p2022_06) SELECT c.store_id, SUM(p.amount) AS revenue FROM all_payments p JOIN customer c ON p.customer_id = c.customer_id GROUP BY c.store_id ORDER BY revenue DESC;
```

**Gold result** (2 rows)
| store_id | revenue |
| --- | --- |
| 33 | 33927.04 |
| 25 | 33489.47 |

**Model result** (2 rows)
| store_id | revenue |
| --- | --- |
| 1 | 68748.63 |
| 2 | 56371.74 |

### ❌ `hard_revenue_per_rating_share` — For each rating, show the rating, the total payment revenue, and that revenue as a percentage of overall revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** window, join, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 20.0ms · cost 2558 · 5.7MB I/O · 755KB mem  **vs**  13.0ms · cost 1299 · 2.9MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT f.rating, SUM(p.amount) AS revenue, 100.0 * SUM(p.amount) / SUM(SUM(p.amount)) OVER () AS revenue_percentage FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.rating
```

**Model SQL**
```sql
SELECT rating, SUM(amount) AS total_revenue, ROUND(SUM(amount) * 100.0 / (SELECT SUM(amount) FROM film f JOIN inventory i ON f.film_id = i.film_id JOIN rental r ON i.inventory_id = r.inventory_id JOIN payment p ON r.rental_id = p.rental_id), 2) AS revenue_percentage FROM film f JOIN inventory i ON f.film_id = i.film_id JOIN rental r ON i.inventory_id = r.inventory_id JOIN payment p ON r.rental_id = p.rental_id GROUP BY rating ORDER BY rating;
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
- **Efficiency (model vs gold):** 3.6ms · cost 387 · 624KB I/O · 222KB mem  **vs**  3.0ms · cost 381 · 624KB I/O · 213KB mem

**Gold SQL**
```sql
WITH ranked AS (SELECT cat.name AS category_name, f.title, f.length, ROW_NUMBER() OVER (PARTITION BY fc.category_id ORDER BY f.length DESC) AS rn FROM film f JOIN film_category fc ON f.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id) SELECT category_name, title, length FROM ranked WHERE rn = 1
```

**Model SQL**
```sql
WITH ranked_films AS (SELECT c.name AS category_name, f.title AS film_title, f.length, ROW_NUMBER() OVER (PARTITION BY c.category_id ORDER BY f.length DESC, f.film_id) AS rn FROM category c JOIN film_category fc ON c.category_id = fc.category_id JOIN film f ON fc.film_id = f.film_id) SELECT category_name, film_title, length FROM ranked_films WHERE rn = 1 ORDER BY category_name;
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
- **Efficiency (model vs gold):** 5.0ms · cost 592 · 752KB I/O · 420KB mem  **vs**  3.3ms · cost 239 · 752KB I/O · 193KB mem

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
- **Efficiency (model vs gold):** 9.0ms · cost 721 · 1.9MB I/O · 243KB mem  **vs**  10.2ms · cost 721 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rentals FROM rental r JOIN inventory i ON r.inventory_id=i.inventory_id JOIN film f ON i.film_id=f.film_id GROUP BY f.film_id, f.title ORDER BY rentals ASC LIMIT 5
```

**Model SQL**
```sql
SELECT f.title, COUNT(r.rental_id) AS rental_count FROM film f LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY f.title ORDER BY rental_count ASC, f.title LIMIT 5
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
- **Efficiency (model vs gold):** 12.1ms · cost 814 · 1.9MB I/O · 886KB mem  **vs**  13.3ms · cost 810 · 1.9MB I/O · 886KB mem

**Gold SQL**
```sql
WITH m AS (SELECT EXTRACT(MONTH FROM payment_date) AS month, SUM(amount) AS rev FROM payment WHERE EXTRACT(YEAR FROM payment_date)=(SELECT MAX(EXTRACT(YEAR FROM payment_date)) FROM payment) GROUP BY month) SELECT month, SUM(rev) OVER (ORDER BY month) AS running_rev FROM m
```

**Model SQL**
```sql
WITH monthly AS (
  SELECT
    EXTRACT(YEAR FROM payment_date)::INT AS yr,
    EXTRACT(MONTH FROM payment_date)::INT AS mn,
    SUM(amount) AS monthly_revenue
  FROM payment
  WHERE EXTRACT(YEAR FROM payment_date) = (SELECT MAX(EXTRACT(YEAR FROM payment_date)) FROM payment)
  GROUP BY 1, 2
)
SELECT
  yr,
  mn,
  monthly_revenue,
  SUM(monthly_revenue) OVER (ORDER BY mn ROWS UNBOUNDED PRECEDING) AS running_cumulative_revenue
FROM monthly
ORDER BY mn;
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
| yr | mn | monthly_revenue | running_cumulative_revenue |
| --- | --- | --- | --- |
| 2022 | 1 | 3094.78 | 3094.78 |
| 2022 | 2 | 10164.97 | 13259.75 |
| 2022 | 3 | 11413.86 | 24673.61 |
| 2022 | 4 | 10759.52 | 35433.13 |
| 2022 | 5 | 11347.28 | 46780.41 |

### ❌ `hard_pct_revenue_per_store` — For each store, show the store id and its percentage share of total revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join
- **Outcome:** wrong_result — row count mismatch: expected 2, got 500
- **Efficiency (model vs gold):** 1.7ms · cost 167 · 328KB I/O · 297KB mem  **vs**  15.5ms · cost 1170 · 2.4MB I/O · 755KB mem

**Gold SQL**
```sql
WITH s AS (SELECT i.store_id, SUM(p.amount) AS rev FROM payment p JOIN rental r ON p.rental_id=r.rental_id JOIN inventory i ON r.inventory_id=i.inventory_id GROUP BY i.store_id) SELECT store_id, 100.0*rev/SUM(rev) OVER () AS pct FROM s
```

**Model SQL**
```sql
WITH store_revenue AS (
    SELECT
        s.store_id,
        SUM(p.amount) AS total_revenue
    FROM store s
    LEFT JOIN staff st ON s.store_id = st.store_id
    LEFT JOIN payment_p2022_01 p ON st.staff_id = p.staff_id
    GROUP BY s.store_id
),
total AS (
    SELECT SUM(total_revenue) AS overall_total
    FROM store_revenue
)
SELECT
    sr.store_id,
    ROUND(100.0 * sr.total_revenue / t.overall_total, 2) AS revenue_percentage
FROM store_revenue sr
CROSS JOIN total t
ORDER BY sr.store_id;
```

**Gold result** (2 rows)
| store_id | pct |
| --- | --- |
| 1 | 49.9725364009498563 |
| 2 | 50.0274635990501437 |

**Model result** (500 rows)
| store_id | revenue_percentage |
| --- | --- |
| 0 |  |
| 1 |  |
| 2 |  |
| 3 |  |
| 4 |  |

### ❌ `hard_month_over_month_payments` — For the most recent year of payments, show each month, its revenue and the previous month's revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, date
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 6.0ms · cost 537 · 968KB I/O · 40KB mem  **vs**  16.4ms · cost 810 · 1.9MB I/O · 886KB mem

**Gold SQL**
```sql
WITH m AS (SELECT EXTRACT(MONTH FROM payment_date) AS month, SUM(amount) AS rev FROM payment WHERE EXTRACT(YEAR FROM payment_date)=(SELECT MAX(EXTRACT(YEAR FROM payment_date)) FROM payment) GROUP BY month) SELECT month, rev, LAG(rev) OVER (ORDER BY month) AS prev_rev FROM m
```

**Model SQL**
```sql
WITH monthly AS ( SELECT DATE_TRUNC('month', payment_date)::date AS month_start, SUM(amount) AS revenue FROM payment GROUP BY 1 ) SELECT month_start, revenue, LAG(revenue) OVER (ORDER BY month_start) AS prev_month_revenue FROM monthly ORDER BY month_start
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
| month_start | revenue | prev_month_revenue |
| --- | --- | --- |
| 2022-01-01 | 3094.78 |  |
| 2022-02-01 | 10164.97 | 3094.78 |
| 2022-03-01 | 11413.86 | 10164.97 |
| 2022-04-01 | 10759.52 | 11413.86 |
| 2022-05-01 | 11347.28 | 10759.52 |

### ❌ `hard_least_rented_film` — Which film has the fewest rentals? Show the film title and rental count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — row count mismatch: expected 1, got 10
- **Efficiency (model vs gold):** 9.5ms · cost 750 · 1.9MB I/O · 243KB mem  **vs**  11.7ms · cost 710 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rentals FROM rental r JOIN inventory i ON r.inventory_id=i.inventory_id JOIN film f ON i.film_id=f.film_id GROUP BY f.film_id, f.title ORDER BY rentals ASC, f.title LIMIT 1
```

**Model SQL**
```sql
WITH film_rental_counts AS (SELECT f.title, COUNT(r.rental_id) AS rental_count FROM film f LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY f.film_id, f.title) SELECT title, rental_count FROM film_rental_counts WHERE rental_count = (SELECT MIN(rental_count) FROM film_rental_counts) ORDER BY title LIMIT 10;
```

**Gold result** (1 rows)
| title | rentals |
| --- | --- |
| HARDLY ROBBERS | 4 |

**Model result** (10 rows)
| title | rental_count |
| --- | --- |
| ALICE FANTASIA | 0 |
| APOLLO TEEN | 0 |
| ARGONAUTS TOWN | 0 |
| ARK RIDGEMONT | 0 |
| ARSENIC INDEPENDENCE | 0 |

## Passes (showing 8 of 129)

### ✅ `easy_count_films` — How many films are there in total?

- **Difficulty:** easy · **Pass rate:** 100% (1 runs) · **Tags:** aggregation
- **Outcome:** pass — all rows match
- **Efficiency (model vs gold):** 0.3ms · cost 77 · 512KB I/O  **vs**  0.4ms · cost 77 · 512KB I/O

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
SELECT COUNT(*) FROM customer;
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
- **Efficiency (model vs gold):** 2.7ms · cost 351 · 1.2MB I/O  **vs**  3.0ms · cost 351 · 1.2MB I/O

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
- **Efficiency (model vs gold):** 2.6ms · cost 402 · 968KB I/O  **vs**  2.9ms · cost 402 · 968KB I/O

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
