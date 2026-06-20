# Text-to-SQL Benchmark — mimo-v2.5 on pagila

Provider `openai_compatible` · dialect `postgres` · 1 run(s)/case

## Summary

- **Cases:** 150 · **Execution accuracy:** 75.3%
- **By difficulty:** easy 92% · medium 74% · hard 60%
- **Median latency:** 3802 ms · **Failures:** 37
- **Efficiency:** median model/gold execution-time ratio 0.93× over 148 profiled case(s) (1.0× = as fast as the hand-written SQL).

## Failures (37)

### ❌ `easy_count_payments` — How many payments are recorded?

- **Difficulty:** easy · **Pass rate:** 0% (1 runs) · **Tags:** aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 6.1ms · cost 724 · 1.9MB I/O  **vs**  4.0ms · cost 402 · 968KB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS payment_count FROM payment
```

**Model SQL**
```sql
SELECT SUM(cnt) AS total_payments FROM (SELECT COUNT(*) AS cnt FROM payment UNION ALL SELECT COUNT(*) AS cnt FROM payment_p2022_01 UNION ALL SELECT COUNT(*) AS cnt FROM payment_p2022_02 UNION ALL SELECT COUNT(*) AS cnt FROM payment_p2022_03 UNION ALL SELECT COUNT(*) AS cnt FROM payment_p2022_04 UNION ALL SELECT COUNT(*) AS cnt FROM payment_p2022_05 UNION ALL SELECT COUNT(*) AS cnt FROM payment_p2022_06 UNION ALL SELECT COUNT(*) AS cnt FROM payment_p2022_07) sub;
```

**Gold result** (1 rows)
| payment_count |
| --- |
| 16049 |

**Model result** (1 rows)
| total_payments |
| --- |
| 32098 |

### ❌ `easy_total_payment_amount` — What is the total of all payment amounts?

- **Difficulty:** easy · **Pass rate:** 0% (1 runs) · **Tags:** aggregation
- **Outcome:** wrong_result — row count mismatch: expected 1, got 8
- **Efficiency (model vs gold):** 7.3ms · cost 724 · 1.9MB I/O  **vs**  4.9ms · cost 402 · 968KB I/O

**Gold SQL**
```sql
SELECT SUM(amount) AS total_amount FROM payment
```

**Model SQL**
```sql
SELECT SUM(amount) AS total_amount FROM payment UNION ALL SELECT SUM(amount) FROM payment_p2022_01 UNION ALL SELECT SUM(amount) FROM payment_p2022_02 UNION ALL SELECT SUM(amount) FROM payment_p2022_03 UNION ALL SELECT SUM(amount) FROM payment_p2022_04 UNION ALL SELECT SUM(amount) FROM payment_p2022_05 UNION ALL SELECT SUM(amount) FROM payment_p2022_06 UNION ALL SELECT SUM(amount) FROM payment_p2022_07
```

**Gold result** (1 rows)
| total_amount |
| --- |
| 67416.51 |

**Model result** (8 rows)
| total_amount |
| --- |
| 67416.51 |
| 3094.78 |
| 10164.97 |
| 11413.86 |
| 10759.52 |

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

### ❌ `medium_total_paid_per_customer` — What is the total amount paid by each customer? Show the customer id and total.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 599, got 3955
- **Efficiency (model vs gold):** 12.5ms · cost 813 · 1.8MB I/O · 313KB mem  **vs**  7.4ms · cost 444 · 968KB I/O · 313KB mem

**Gold SQL**
```sql
SELECT customer_id, SUM(amount) AS total FROM payment GROUP BY customer_id
```

**Model SQL**
```sql
SELECT customer_id, SUM(amount) AS total_amount FROM payment GROUP BY customer_id UNION ALL SELECT customer_id, SUM(amount) AS total_amount FROM payment_p2022_01 GROUP BY customer_id UNION ALL SELECT customer_id, SUM(amount) AS total_amount FROM payment_p2022_02 GROUP BY customer_id UNION ALL SELECT customer_id, SUM(amount) AS total_amount FROM payment_p2022_03 GROUP BY customer_id UNION ALL SELECT customer_id, SUM(amount) AS total_amount FROM payment_p2022_04 GROUP BY customer_id UNION ALL SELECT customer_id, SUM(amount) AS total_amount FROM payment_p2022_05 GROUP BY customer_id UNION ALL SELECT customer_id, SUM(amount) AS total_amount FROM payment_p2022_06 GROUP BY customer_id
```

**Gold result** (599 rows)
| customer_id | total |
| --- | --- |
| 184 | 90.77 |
| 87 | 145.70 |
| 477 | 109.78 |
| 273 | 157.65 |
| 550 | 159.68 |

**Model result** (3955 rows)
| customer_id | total_amount |
| --- | --- |
| 184 | 90.77 |
| 87 | 145.70 |
| 477 | 109.78 |
| 273 | 157.65 |
| 550 | 159.68 |

### ❌ `medium_top10_films_by_rentals` — Show the 10 most rented films, highest first, with the title and rental count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — row 2 differs from the expected result
- **Efficiency (model vs gold):** 11.4ms · cost 1887 · 1.9MB I/O · 1051KB mem  **vs**  8.7ms · cost 726 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rental_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.film_id, f.title ORDER BY rental_count DESC LIMIT 10
```

**Model SQL**
```sql
SELECT f.title, COUNT(DISTINCT r.rental_id) AS rental_count FROM film f JOIN inventory i ON f.film_id = i.film_id JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY f.film_id, f.title ORDER BY rental_count DESC LIMIT 10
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
- **Efficiency (model vs gold):** 1.5ms · cost 101 · 184KB I/O · 44KB mem  **vs**  1.0ms · cost 67 · 184KB I/O · 32KB mem

**Gold SQL**
```sql
SELECT co.country, COUNT(*) AS customer_count FROM customer cu JOIN address a ON cu.address_id = a.address_id JOIN city ci ON a.city_id = ci.city_id JOIN country co ON ci.country_id = co.country_id GROUP BY co.country_id, co.country
```

**Model SQL**
```sql
SELECT c.country, COUNT(DISTINCT cu.customer_id) AS customer_count FROM country c LEFT JOIN city ci ON c.country_id = ci.country_id LEFT JOIN address a ON ci.city_id = a.city_id LEFT JOIN customer cu ON a.address_id = cu.address_id GROUP BY c.country ORDER BY customer_count DESC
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
| India | 60 |
| China | 53 |
| United States | 36 |
| Japan | 31 |
| Mexico | 30 |

### ❌ `medium_top5_categories_by_revenue` — Show the top 5 categories by payment revenue, highest first, with the category name and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by, order_by, limit
- **Outcome:** wrong_result — row 0 differs from the expected result
- **Efficiency (model vs gold):** 3.6ms · cost 759 · 2.3MB I/O · 73KB mem  **vs**  18.5ms · cost 1901 · 2.5MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT cat.name, SUM(p.amount) AS revenue FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film_category fc ON i.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id GROUP BY cat.category_id, cat.name ORDER BY revenue DESC LIMIT 5
```

**Model SQL**
```sql
SELECT c.name AS category_name, SUM(p.amount) AS revenue FROM category c JOIN film_category fc ON c.category_id = fc.category_id JOIN film f ON fc.film_id = f.film_id JOIN inventory i ON f.film_id = i.film_id JOIN rental r ON i.inventory_id = r.inventory_id JOIN payment_p2022_01 p ON r.rental_id = p.rental_id GROUP BY c.category_id, c.name ORDER BY revenue DESC LIMIT 5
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
| Documentary | 531.70 |
| Sports | 509.74 |
| Drama | 498.85 |
| New | 497.80 |
| Sci-Fi | 475.89 |

### ❌ `medium_revenue_per_store` — What is the total payment revenue per store? Show the store id and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 8.4ms · cost 595 · 1.0MB I/O · 49KB mem  **vs**  7.5ms · cost 555 · 1.2MB I/O · 75KB mem

**Gold SQL**
```sql
SELECT s.store_id, SUM(p.amount) AS revenue FROM payment p JOIN staff s ON p.staff_id = s.staff_id GROUP BY s.store_id
```

**Model SQL**
```sql
SELECT s.store_id, SUM(p.amount) AS total_revenue FROM payment p JOIN customer c ON p.customer_id = c.customer_id JOIN store s ON c.store_id = s.store_id GROUP BY s.store_id ORDER BY s.store_id;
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
- **Outcome:** wrong_result — row 2 differs from the expected result
- **Efficiency (model vs gold):** 1.7ms · cost 109 · 176KB I/O · 44KB mem  **vs**  1.1ms · cost 80 · 176KB I/O · 105KB mem

**Gold SQL**
```sql
SELECT ci.city, COUNT(*) AS customer_count FROM customer cu JOIN address a ON cu.address_id = a.address_id JOIN city ci ON a.city_id = ci.city_id GROUP BY ci.city_id, ci.city ORDER BY customer_count DESC LIMIT 10
```

**Model SQL**
```sql
SELECT c.city, COUNT(DISTINCT cu.customer_id) AS customer_count FROM customer cu JOIN address a ON cu.address_id = a.address_id JOIN city c ON a.city_id = c.city_id GROUP BY c.city ORDER BY customer_count DESC LIMIT 10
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
- **Efficiency (model vs gold):** 1.5ms · cost 239 · 112KB I/O · 169KB mem  **vs**  25.0ms · cost 4255 · 1.5MB I/O · 2798KB mem

**Gold SQL**
```sql
SELECT cat.name, COUNT(DISTINCT i.film_id) AS film_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film_category fc ON i.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id GROUP BY cat.category_id, cat.name
```

**Model SQL**
```sql
SELECT c.name AS category_name, COUNT(DISTINCT fc.film_id) AS distinct_film_count FROM category c LEFT JOIN film_category fc ON c.category_id = fc.category_id GROUP BY c.name ORDER BY distinct_film_count DESC;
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
| Music | 152 |
| Drama | 152 |
| Travel | 151 |
| Foreign | 150 |
| Children | 150 |

### ❌ `medium_avg_payment_per_rating` — What is the average payment amount for rentals of films in each rating? Show the rating and average amount.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 3.1ms · cost 601 · 2.0MB I/O · 48KB mem  **vs**  16.9ms · cost 1299 · 2.9MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT f.rating, AVG(p.amount) AS avg_amount FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.rating
```

**Model SQL**
```sql
SELECT f.rating, AVG(p.amount) AS average_payment FROM film f JOIN inventory i ON f.film_id = i.film_id JOIN rental r ON i.inventory_id = r.inventory_id JOIN payment_p2022_01 p ON r.rental_id = p.rental_id GROUP BY f.rating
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
| rating | average_payment |
| --- | --- |
| PG | 4.3085925925925926 |
| R | 4.2805405405405405 |
| NC-17 | 4.1833333333333333 |
| PG-13 | 4.5147530864197531 |
| G | 4.0680468750000000 |

### ❌ `medium_revenue_per_staff` — What is the total payment revenue handled by each staff member? Show the first name, last name and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 2, got 1500
- **Efficiency (model vs gold):** 10.0ms · cost 651 · 1.2MB I/O · 833KB mem  **vs**  11.7ms · cost 568 · 1.2MB I/O · 92KB mem

**Gold SQL**
```sql
SELECT s.first_name, s.last_name, SUM(p.amount) AS revenue FROM payment p JOIN staff s ON p.staff_id = s.staff_id GROUP BY s.staff_id, s.first_name, s.last_name
```

**Model SQL**
```sql
SELECT s.first_name, s.last_name, SUM(p.amount) AS revenue FROM staff s LEFT JOIN payment p ON s.staff_id = p.staff_id GROUP BY s.staff_id, s.first_name, s.last_name ORDER BY revenue DESC
```

**Gold result** (2 rows)
| first_name | last_name | revenue |
| --- | --- | --- |
| Lavone | O'Reilly | 33927.04 |
| Warner | Hudson | 33489.47 |

**Model result** (1500 rows)
| first_name | last_name | revenue |
| --- | --- | --- |
| Domenic | Walter |  |
| Zackary | Lebsack |  |
| Dan | Hills |  |
| Chery | Howell |  |
| Everett | Blanda |  |

### ❌ `medium_top5_films_by_revenue` — Show the top 5 films by total payment revenue, highest first, with the title and revenue.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by, order_by, limit
- **Outcome:** wrong_result — row 0 differs from the expected result
- **Efficiency (model vs gold):** 10.5ms · cost 3245 · 12.9MB I/O · 577KB mem  **vs**  11.9ms · cost 1328 · 2.9MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT f.title, SUM(p.amount) AS revenue FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.film_id, f.title ORDER BY revenue DESC LIMIT 5
```

**Model SQL**
```sql
SELECT f.title, SUM(p.amount) AS revenue FROM film f JOIN inventory i ON f.film_id = i.film_id JOIN rental r ON i.inventory_id = r.inventory_id JOIN payment_p2022_01 p ON r.rental_id = p.rental_id GROUP BY f.title UNION ALL SELECT f.title, SUM(p.amount) AS revenue FROM film f JOIN inventory i ON f.film_id = i.film_id JOIN rental r ON i.inventory_id = r.inventory_id JOIN payment_p2022_02 p ON r.rental_id = p.rental_id GROUP BY f.title UNION ALL SELECT f.title, SUM(p.amount) AS revenue FROM film f JOIN inventory i ON f.film_id = i.film_id JOIN rental r ON i.inventory_id = r.inventory_id JOIN payment_p2022_03 p ON r.rental_id = p.rental_id GROUP BY f.title UNION ALL SELECT f.title, SUM(p.amount) AS revenue FROM film f JOIN inventory i ON f.film_id = i.film_id JOIN rental r ON i.inventory_id = r.inventory_id JOIN payment_p2022_04 p ON r.rental_id = p.rental_id GROUP BY f.title UNION ALL SELECT f.title, SUM(p.amount) AS revenue FROM film f JOIN inventory i ON f.film_id = i.film_id JOIN rental r ON i.inventory_id = r.inventory_id JOIN payment_p2022_05 p ON r.rental_id = p.rental_id GROUP BY f.title UNION ALL SELECT f.title, SUM(p.amount) AS revenue FROM film f JOIN inventory i ON f.film_id = i.film_id JOIN rental r ON i.inventory_id = r.inventory_id JOIN payment_p2022_06 p ON r.rental_id = p.rental_id GROUP BY f.title ORDER BY revenue DESC LIMIT 5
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
| DOGMA FAMILY | 74.89 |
| SECRETS PARADISE | 71.92 |
| GOODFELLAS SALUTE | 70.90 |
| ZORRO ARK | 64.91 |
| FLAMINGOS CONNECTICUT | 64.90 |

### ❌ `medium_count_rentals_per_film` — How many times has each film been rented? Show the film title and rental count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by
- **Outcome:** wrong_result — row count mismatch: expected 958, got 1000
- **Efficiency (model vs gold):** 6.3ms · cost 757 · 1.9MB I/O · 243KB mem  **vs**  6.6ms · cost 705 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rental_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.film_id, f.title
```

**Model SQL**
```sql
SELECT f.title, COUNT(r.rental_id) AS rental_count FROM film f LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY f.film_id, f.title ORDER BY rental_count DESC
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
| SCALAWAG DUCK | 32 |
| GRIT CLOCKWORK | 32 |
| FORWARD TEMPLE | 32 |

### ❌ `medium_payments_above_avg_count` — How many payments are above the overall average payment amount?

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** subquery, aggregation
- **Outcome:** wrong_result — row count mismatch: expected 1, got 8
- **Efficiency (model vs gold):** 6.1ms · cost 724 · 1.9MB I/O  **vs**  8.0ms · cost 764 · 1.9MB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS count FROM payment WHERE amount > (SELECT AVG(amount) FROM payment)
```

**Model SQL**
```sql
SELECT COUNT(*) FROM payment UNION ALL SELECT COUNT(*) FROM payment_p2022_01 UNION ALL SELECT COUNT(*) FROM payment_p2022_02 UNION ALL SELECT COUNT(*) FROM payment_p2022_03 UNION ALL SELECT COUNT(*) FROM payment_p2022_04 UNION ALL SELECT COUNT(*) FROM payment_p2022_05 UNION ALL SELECT COUNT(*) FROM payment_p2022_06 UNION ALL SELECT COUNT(*) FROM payment_p2022_07
```

**Gold result** (1 rows)
| count |
| --- |
| 7746 |

**Model result** (8 rows)
| count |
| --- |
| 16049 |
| 723 |
| 2401 |
| 2713 |
| 2547 |

### ❌ `hard_top_film_per_category_by_revenue` — For each category, which film generated the most payment revenue? Show the category name, film title and revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 38.2ms · cost 1039 · 754.5MB I/O · 6945KB mem  **vs**  13.1ms · cost 4053 · 3.2MB I/O · 1809KB mem

**Gold SQL**
```sql
WITH film_revenue AS (SELECT fc.category_id, f.title, SUM(p.amount) AS revenue FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id JOIN film_category fc ON f.film_id = fc.film_id GROUP BY fc.category_id, f.film_id, f.title), ranked AS (SELECT category_id, title, revenue, ROW_NUMBER() OVER (PARTITION BY category_id ORDER BY revenue DESC) AS rn FROM film_revenue) SELECT cat.name, r.title, r.revenue FROM ranked r JOIN category cat ON r.category_id = cat.category_id WHERE r.rn = 1
```

**Model SQL**
```sql
WITH payment_summary AS (SELECT rental_id, SUM(amount) AS revenue FROM payment GROUP BY rental_id), film_revenue AS (SELECT fc.film_id, fc.category_id, ps.revenue FROM payment_summary ps JOIN rental r ON ps.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film_category fc ON i.film_id = fc.film_id), category_ranked AS (SELECT c.name AS category_name, f.title, fr.revenue, ROW_NUMBER() OVER (PARTITION BY c.category_id ORDER BY fr.revenue DESC) AS rank FROM film_revenue fr JOIN film f ON fr.film_id = f.film_id JOIN category c ON fr.category_id = c.category_id) SELECT category_name, title, revenue FROM category_ranked WHERE rank = 1 ORDER BY category_name;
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
| category_name | title | revenue |
| --- | --- | --- |
| Action | TRAP GUYS | 11.99 |
| Animation | JUNGLE CLOSER | 13.94 |
| Children | FLINTSTONES HAPPINESS | 11.99 |
| Classics | VIRTUAL SPOILERS | 11.99 |
| Comedy | FLINTSTONES HAPPINESS | 11.99 |

### ❌ `hard_revenue_share_per_category` — For each category, show the category name, its total payment revenue, and that revenue as a percentage of overall revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** window, join, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 15.2ms · cost 2442 · 3.9MB I/O · 755KB mem  **vs**  14.6ms · cost 1902 · 2.5MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT cat.name, SUM(p.amount) AS revenue, 100.0 * SUM(p.amount) / SUM(SUM(p.amount)) OVER () AS revenue_percentage FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film_category fc ON i.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id GROUP BY cat.category_id, cat.name
```

**Model SQL**
```sql
SELECT c.name AS category_name, SUM(p.amount) AS total_payment_revenue, (SUM(p.amount) / (SELECT SUM(amount) FROM payment) * 100) AS percentage_of_overall_revenue FROM category c JOIN film_category fc ON c.category_id = fc.category_id JOIN film f ON fc.film_id = f.film_id JOIN inventory i ON f.film_id = i.film_id JOIN rental r ON i.inventory_id = r.inventory_id JOIN payment p ON r.rental_id = p.rental_id GROUP BY c.category_id, c.name ORDER BY total_payment_revenue DESC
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
| category_name | total_payment_revenue | percentage_of_overall_revenue |
| --- | --- | --- |
| Foreign | 10507.67 | 15.58619691229937592400 |
| Children | 10437.05 | 15.48144512375381045400 |
| Animation | 10369.55 | 15.38132128168604396800 |
| Documentary | 10307.29 | 15.28897001639509372400 |
| Action | 10289.60 | 15.26273015319244499600 |

### ❌ `hard_top5_customers_by_rentals` — Show the top 5 customers by number of rentals, highest first, with first name, last name and rental count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — row 2 differs from the expected result
- **Efficiency (model vs gold):** 6.2ms · cost 472 · 1.2MB I/O · 105KB mem  **vs**  7.7ms · cost 472 · 1.2MB I/O · 105KB mem

**Gold SQL**
```sql
SELECT c.first_name, c.last_name, COUNT(*) AS rental_count FROM rental r JOIN customer c ON r.customer_id = c.customer_id GROUP BY c.customer_id, c.first_name, c.last_name ORDER BY rental_count DESC LIMIT 5
```

**Model SQL**
```sql
SELECT c.first_name, c.last_name, COUNT(r.rental_id) AS rental_count FROM customer c LEFT JOIN rental r ON c.customer_id = r.customer_id GROUP BY c.customer_id, c.first_name, c.last_name ORDER BY rental_count DESC, c.customer_id LIMIT 5;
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

### ❌ `hard_highest_revenue_category` — Which category generated the most payment revenue? Show the category name and revenue.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, aggregation, group_by, order_by, limit
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 21.3ms · cost 2881 · 3.8MB I/O · 755KB mem  **vs**  13.3ms · cost 1887 · 2.5MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT cat.name, SUM(p.amount) AS revenue FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film_category fc ON i.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id GROUP BY cat.category_id, cat.name ORDER BY revenue DESC LIMIT 1
```

**Model SQL**
```sql
SELECT c.name AS category_name, SUM(p.amount) AS revenue FROM category c LEFT JOIN film_category fc ON c.category_id = fc.category_id LEFT JOIN film f ON fc.film_id = f.film_id LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id LEFT JOIN (SELECT rental_id, amount FROM payment UNION ALL SELECT rental_id, amount FROM payment_p2022_01 UNION ALL SELECT rental_id, amount FROM payment_p2022_02 UNION ALL SELECT rental_id, amount FROM payment_p2022_03 UNION ALL SELECT rental_id, amount FROM payment_p2022_04 UNION ALL SELECT rental_id, amount FROM payment_p2022_05 UNION ALL SELECT rental_id, amount FROM payment_p2022_06) p ON r.rental_id = p.rental_id GROUP BY c.name ORDER BY revenue DESC LIMIT 1
```

**Gold result** (1 rows)
| name | revenue |
| --- | --- |
| Foreign | 10507.67 |

**Model result** (1 rows)
| category_name | revenue |
| --- | --- |
| Foreign | 19528.87 |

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
WITH all_payments AS ( SELECT customer_id, amount FROM payment UNION ALL SELECT customer_id, amount FROM payment_p2022_01 UNION ALL SELECT customer_id, amount FROM payment_p2022_02 UNION ALL SELECT customer_id, amount FROM payment_p2022_03 UNION ALL SELECT customer_id, amount FROM payment_p2022_04 UNION ALL SELECT customer_id, amount FROM payment_p2022_05 UNION ALL SELECT customer_id, amount FROM payment_p2022_06 UNION ALL SELECT customer_id, amount FROM payment_p2022_07 ) SELECT country.country, SUM(all_payments.amount) AS revenue FROM all_payments JOIN customer ON all_payments.customer_id = customer.customer_id JOIN address ON customer.address_id = address.address_id JOIN city ON address.city_id = city.city_id JOIN country ON city.country_id = country.country_id GROUP BY country.country ORDER BY revenue DESC LIMIT 3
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
- **Efficiency (model vs gold):** 19.3ms · cost 2342 · 1.9MB I/O · 2022KB mem  **vs**  10.4ms · cost 809 · 1.9MB I/O · 886KB mem

**Gold SQL**
```sql
SELECT EXTRACT(MONTH FROM payment_date) AS month, SUM(amount) AS revenue FROM payment WHERE EXTRACT(YEAR FROM payment_date) = (SELECT MAX(EXTRACT(YEAR FROM payment_date)) FROM payment) GROUP BY EXTRACT(MONTH FROM payment_date)
```

**Model SQL**
```sql
WITH all_payments AS (SELECT amount, payment_date FROM payment UNION ALL SELECT amount, payment_date FROM payment_p2022_01 UNION ALL SELECT amount, payment_date FROM payment_p2022_02 UNION ALL SELECT amount, payment_date FROM payment_p2022_03 UNION ALL SELECT amount, payment_date FROM payment_p2022_04 UNION ALL SELECT amount, payment_date FROM payment_p2022_05 UNION ALL SELECT amount, payment_date FROM payment_p2022_06 UNION ALL SELECT amount, payment_date FROM payment_p2022_07), most_recent_year AS (SELECT EXTRACT(YEAR FROM MAX(payment_date))::INT AS year FROM all_payments) SELECT EXTRACT(MONTH FROM payment_date)::INT AS month, SUM(amount) AS total_revenue FROM all_payments WHERE EXTRACT(YEAR FROM payment_date) = (SELECT year FROM most_recent_year) GROUP BY EXTRACT(MONTH FROM payment_date) ORDER BY month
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
| month | total_revenue |
| --- | --- |
| 1 | 6189.56 |
| 2 | 20329.94 |
| 3 | 22827.72 |
| 4 | 21519.04 |
| 5 | 22694.56 |

### ❌ `hard_top_actor_per_category` — For each category, which actor appears in the most films of that category? Show the category name, actor first name, actor last name and film count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join, aggregation
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 11.3ms · cost 1741 · 15.7MB I/O · 257KB mem  **vs**  5.3ms · cost 767 · 368KB I/O · 369KB mem

**Gold SQL**
```sql
WITH actor_category AS (SELECT fc.category_id, fa.actor_id, COUNT(*) AS film_count FROM film_actor fa JOIN film_category fc ON fa.film_id = fc.film_id GROUP BY fc.category_id, fa.actor_id), ranked AS (SELECT category_id, actor_id, film_count, ROW_NUMBER() OVER (PARTITION BY category_id ORDER BY film_count DESC) AS rn FROM actor_category) SELECT cat.name, a.first_name, a.last_name, r.film_count FROM ranked r JOIN category cat ON r.category_id = cat.category_id JOIN actor a ON r.actor_id = a.actor_id WHERE r.rn = 1
```

**Model SQL**
```sql
WITH actor_category_counts AS (SELECT fc.category_id, fa.actor_id, COUNT(DISTINCT fc.film_id) AS film_count FROM film_category fc JOIN film_actor fa ON fc.film_id = fa.film_id GROUP BY fc.category_id, fa.actor_id), ranked_actors AS (SELECT c.name AS category_name, a.first_name, a.last_name, acc.film_count, ROW_NUMBER() OVER (PARTITION BY acc.category_id ORDER BY acc.film_count DESC) AS rn FROM actor_category_counts acc JOIN category c ON acc.category_id = c.category_id JOIN actor a ON acc.actor_id = a.actor_id) SELECT category_name, first_name, last_name, film_count FROM ranked_actors WHERE rn = 1 ORDER BY category_name;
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
| Children | EWAN | GOODING | 9 |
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
SELECT s.store_id, SUM(p.amount) AS revenue FROM store s LEFT JOIN payment p ON s.store_id = p.store_id GROUP BY s.store_id ORDER BY revenue DESC;
```

**Gold result** (? rows)
_(no rows)_

**Model result** (? rows)
_(no rows)_

### ❌ `hard_most_popular_category_per_store` — For each store, which film category was rented the most times? Show the store id, category name and rental count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join, aggregation
- **Outcome:** wrong_result — row count mismatch: expected 2, got 32
- **Efficiency (model vs gold):** 11.6ms · cost 1453 · 2.0MB I/O · 261KB mem  **vs**  11.6ms · cost 1326 · 1.5MB I/O · 261KB mem

**Gold SQL**
```sql
WITH store_category AS (SELECT i.store_id, fc.category_id, COUNT(*) AS rental_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film_category fc ON i.film_id = fc.film_id GROUP BY i.store_id, fc.category_id), ranked AS (SELECT store_id, category_id, rental_count, ROW_NUMBER() OVER (PARTITION BY store_id ORDER BY rental_count DESC) AS rn FROM store_category) SELECT r.store_id, cat.name, r.rental_count FROM ranked r JOIN category cat ON r.category_id = cat.category_id WHERE r.rn = 1
```

**Model SQL**
```sql
SELECT i.store_id, c.name AS category_name, COUNT(r.rental_id) AS rental_count FROM rental r JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id JOIN film_category fc ON f.film_id = fc.film_id JOIN category c ON fc.category_id = c.category_id GROUP BY i.store_id, c.name ORDER BY i.store_id, rental_count DESC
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
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 23.1ms · cost 3232 · 3.8MB I/O · 755KB mem  **vs**  11.6ms · cost 1299 · 2.9MB I/O · 755KB mem

**Gold SQL**
```sql
SELECT f.rating, SUM(p.amount) AS revenue, 100.0 * SUM(p.amount) / SUM(SUM(p.amount)) OVER () AS revenue_percentage FROM payment p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.rating
```

**Model SQL**
```sql
WITH all_payments AS (SELECT * FROM payment UNION ALL SELECT * FROM payment_p2022_01 UNION ALL SELECT * FROM payment_p2022_02 UNION ALL SELECT * FROM payment_p2022_03 UNION ALL SELECT * FROM payment_p2022_04 UNION ALL SELECT * FROM payment_p2022_05 UNION ALL SELECT * FROM payment_p2022_06 UNION ALL SELECT * FROM payment_p2022_07), revenue_by_rating AS (SELECT f.rating, SUM(p.amount) AS total_revenue FROM all_payments p JOIN rental r ON p.rental_id = r.rental_id JOIN inventory i ON r.inventory_id = i.inventory_id JOIN film f ON i.film_id = f.film_id GROUP BY f.rating), overall AS (SELECT SUM(amount) AS overall_revenue FROM all_payments) SELECT rb.rating, rb.total_revenue, ROUND(rb.total_revenue / o.overall_revenue * 100, 2) AS percentage_of_overall FROM revenue_by_rating rb CROSS JOIN overall o ORDER BY rb.rating;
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
| rating | total_revenue | percentage_of_overall |
| --- | --- | --- |
| G | 23328.46 | 17.30 |
| PG | 26675.82 | 19.78 |
| PG-13 | 30518.32 | 22.63 |
| R | 26540.38 | 19.68 |
| NC-17 | 27770.04 | 20.60 |

### ❌ `hard_longest_film_per_category` — For each category, what is the longest film? Show the category name, film title and length.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join
- **Outcome:** wrong_result — row count mismatch: expected 16, got 27
- **Efficiency (model vs gold):** 341.7ms · cost 14515 · 1441.2MB I/O · 62KB mem  **vs**  1.0ms · cost 381 · 624KB I/O · 213KB mem

**Gold SQL**
```sql
WITH ranked AS (SELECT cat.name AS category_name, f.title, f.length, ROW_NUMBER() OVER (PARTITION BY fc.category_id ORDER BY f.length DESC) AS rn FROM film f JOIN film_category fc ON f.film_id = fc.film_id JOIN category cat ON fc.category_id = cat.category_id) SELECT category_name, title, length FROM ranked WHERE rn = 1
```

**Model SQL**
```sql
SELECT category.name AS category_name, film.title AS film_title, film.length FROM category JOIN film_category ON category.category_id = film_category.category_id JOIN film ON film_category.film_id = film.film_id WHERE film.length = (SELECT MAX(f2.length) FROM film f2 JOIN film_category fc2 ON f2.film_id = fc2.film_id WHERE fc2.category_id = film_category.category_id) ORDER BY category.name, film.title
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
| category_name | film_title | length |
| --- | --- | --- |
| Action | CRYSTAL BREAKING | 184 |
| Action | THEORY MERMAID | 184 |
| Animation | CONTROL ANTHEM | 185 |
| Children | WORST BANGER | 185 |
| Classics | CHICAGO NORTH | 185 |

### ❌ `hard_actors_never_in_r_film` — List the distinct first and last names of actors who have never appeared in an R-rated film.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** correlated_subquery, anti_join, filter
- **Outcome:** wrong_result — row count mismatch: expected 1, got 199
- **Efficiency (model vs gold):** 4.5ms · cost 242 · 768KB I/O · 64KB mem  **vs**  1.5ms · cost 197 · 768KB I/O · 53KB mem

**Gold SQL**
```sql
SELECT a.first_name, a.last_name FROM actor a WHERE NOT EXISTS (SELECT 1 FROM film_actor fa JOIN film f ON fa.film_id = f.film_id WHERE fa.actor_id = a.actor_id AND f.rating = 'R')
```

**Model SQL**
```sql
SELECT DISTINCT a.first_name, a.last_name FROM actor a LEFT JOIN film_actor fa ON a.actor_id = fa.actor_id LEFT JOIN film f ON fa.film_id = f.film_id WHERE f.rating != 'R' OR f.rating IS NULL GROUP BY a.actor_id, a.first_name, a.last_name HAVING COUNT(CASE WHEN f.rating = 'R' THEN 1 END) = 0;
```

**Gold result** (1 rows)
| first_name | last_name |
| --- | --- |
| JANE | JACKMAN |

**Model result** (199 rows)
| first_name | last_name |
| --- | --- |
| ADAM | GRANT |
| ADAM | HOPPER |
| AL | GARLAND |
| ALAN | DREYFUSS |
| ALBERT | JOHANSSON |

### ❌ `hard_top5_films_by_actor_count` — Show the 5 films with the most actors, highest first, with the title and actor count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — row 1 differs from the expected result
- **Efficiency (model vs gold):** 3.3ms · cost 239 · 752KB I/O · 193KB mem  **vs**  3.3ms · cost 239 · 752KB I/O · 193KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS actor_count FROM film_actor fa JOIN film f ON fa.film_id = f.film_id GROUP BY f.film_id, f.title ORDER BY actor_count DESC LIMIT 5
```

**Model SQL**
```sql
SELECT f.title, COUNT(fa.actor_id) AS actor_count FROM film f LEFT JOIN film_actor fa ON f.film_id = fa.film_id GROUP BY f.film_id, f.title ORDER BY actor_count DESC, f.title LIMIT 5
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
- **Efficiency (model vs gold):** 10.5ms · cost 1517 · 2.1MB I/O · 243KB mem  **vs**  17.0ms · cost 1970 · 2.5MB I/O · 755KB mem

**Gold SQL**
```sql
WITH c AS (SELECT cat.name, SUM(p.amount) AS rev FROM payment p JOIN rental r ON p.rental_id=r.rental_id JOIN inventory i ON r.inventory_id=i.inventory_id JOIN film_category fc ON i.film_id=fc.film_id JOIN category cat ON fc.category_id=cat.category_id GROUP BY cat.category_id, cat.name) SELECT name, rev, RANK() OVER (ORDER BY rev DESC) AS rnk FROM c
```

**Model SQL**
```sql
SELECT c.name AS category_name, SUM(p.amount) AS revenue, RANK() OVER (ORDER BY SUM(p.amount) DESC) AS rank FROM category c LEFT JOIN film_category fc ON c.category_id = fc.category_id LEFT JOIN film f ON fc.film_id = f.film_id LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id LEFT JOIN payment_p2022_01 p ON r.rental_id = p.rental_id GROUP BY c.category_id, c.name ORDER BY revenue DESC;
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
| Documentary | 531.70 | 1 |
| Sports | 509.74 | 2 |
| Drama | 498.85 | 3 |
| New | 497.80 | 4 |
| Sci-Fi | 475.89 | 5 |

### ❌ `easy_min_replacement_cost` — What is the lowest film replacement cost?

- **Difficulty:** easy · **Pass rate:** 0% (1 runs) · **Tags:** aggregation
- **Outcome:** pipeline_error — pipeline raised TokenError
- **Efficiency (model vs gold):** —  **vs**  —

**Gold SQL**
```sql
SELECT MIN(replacement_cost) AS m FROM film
```

**Model SQL**
```sql
-- (model produced no SQL)
```

**Gold result** (? rows)
_(no rows)_

**Model result** (? rows)
_(no rows)_

### ❌ `medium_bottom5_films_by_rentals` — Which 5 films have the fewest rentals? Show film title and rental count.

- **Difficulty:** medium · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 6.2ms · cost 721 · 1.9MB I/O · 243KB mem  **vs**  8.7ms · cost 721 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rentals FROM rental r JOIN inventory i ON r.inventory_id=i.inventory_id JOIN film f ON i.film_id=f.film_id GROUP BY f.film_id, f.title ORDER BY rentals ASC LIMIT 5
```

**Model SQL**
```sql
SELECT f.title, COUNT(r.rental_id) AS rental_count FROM film f LEFT JOIN inventory i ON i.film_id = f.film_id LEFT JOIN rental r ON r.inventory_id = i.inventory_id GROUP BY f.film_id, f.title ORDER BY rental_count ASC LIMIT 5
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

### ❌ `hard_shortest_film_per_category` — For each category, which film is the shortest? Show category name, film title and length.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, join
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 2.4ms · cost 368 · 872KB I/O · 191KB mem  **vs**  2.9ms · cost 387 · 624KB I/O · 211KB mem

**Gold SQL**
```sql
WITH r AS (SELECT cat.name AS category, f.title, f.length, ROW_NUMBER() OVER (PARTITION BY cat.category_id ORDER BY f.length ASC, f.title) AS rn FROM film f JOIN film_category fc ON f.film_id=fc.film_id JOIN category cat ON fc.category_id=cat.category_id) SELECT category, title, length FROM r WHERE rn=1
```

**Model SQL**
```sql
WITH shortest AS (SELECT fc.category_id, f.title, f.length, ROW_NUMBER() OVER (PARTITION BY fc.category_id ORDER BY f.length ASC) AS rn FROM film f JOIN film_category fc ON f.film_id = fc.film_id WHERE f.length IS NOT NULL) SELECT c.name AS category_name, s.title AS film_title, s.length AS film_length FROM shortest s JOIN category c ON s.category_id = c.category_id WHERE s.rn = 1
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
| category_name | film_title | film_length |
| --- | --- | --- |
| Action | LABYRINTH LEAGUE | 46 |
| Animation | KWAI HOMEWARD | 46 |
| Children | ALIEN CENTER | 46 |
| Classics | HALL CASSIDY | 51 |
| Comedy | ALIEN CENTER | 46 |

### ❌ `hard_running_total_monthly_payments` — For the most recent year of payments, show each month and the running cumulative revenue through that month.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, window, date
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 7.8ms · cost 370 · 992KB I/O · 886KB mem  **vs**  14.9ms · cost 810 · 1.9MB I/O · 886KB mem

**Gold SQL**
```sql
WITH m AS (SELECT EXTRACT(MONTH FROM payment_date) AS month, SUM(amount) AS rev FROM payment WHERE EXTRACT(YEAR FROM payment_date)=(SELECT MAX(EXTRACT(YEAR FROM payment_date)) FROM payment) GROUP BY month) SELECT month, SUM(rev) OVER (ORDER BY month) AS running_rev FROM m
```

**Model SQL**
```sql
WITH monthly_revenue AS ( SELECT date_trunc('month', payment_date) AS month, SUM(amount) AS revenue FROM payment WHERE EXTRACT(YEAR FROM payment_date) = (SELECT EXTRACT(YEAR FROM MAX(payment_date)) FROM payment) GROUP BY date_trunc('month', payment_date) ) SELECT month, revenue, SUM(revenue) OVER (ORDER BY month) AS cumulative_revenue FROM monthly_revenue ORDER BY month;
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
- **Efficiency (model vs gold):** 0.5ms · cost 41 · 120KB I/O · 32KB mem  **vs**  17.7ms · cost 1170 · 2.4MB I/O · 755KB mem

**Gold SQL**
```sql
WITH s AS (SELECT i.store_id, SUM(p.amount) AS rev FROM payment p JOIN rental r ON p.rental_id=r.rental_id JOIN inventory i ON r.inventory_id=i.inventory_id GROUP BY i.store_id) SELECT store_id, 100.0*rev/SUM(rev) OVER () AS pct FROM s
```

**Model SQL**
```sql
WITH store_revenue AS (SELECT customer.store_id, SUM(payment_p2022_01.amount) AS revenue FROM payment_p2022_01 JOIN customer ON payment_p2022_01.customer_id = customer.customer_id GROUP BY customer.store_id), total_revenue AS (SELECT SUM(revenue) AS total FROM store_revenue) SELECT store_revenue.store_id, ROUND((store_revenue.revenue / total_revenue.total) * 100, 2) AS percentage_share FROM store_revenue, total_revenue ORDER BY percentage_share DESC;
```

**Gold result** (2 rows)
| store_id | pct |
| --- | --- |
| 1 | 49.9725364009498563 |
| 2 | 50.0274635990501437 |

**Model result** (2 rows)
| store_id | percentage_share |
| --- | --- |
| 1 | 55.23 |
| 2 | 44.77 |

### ❌ `hard_customers_below_avg_spend` — Which customers spent less than the average total customer spend? Show customer id and total spent.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** cte, subquery, aggregation
- **Outcome:** wrong_result — row count mismatch: expected 314, got 317
- **Efficiency (model vs gold):** 9.9ms · cost 844 · 1.8MB I/O · 313KB mem  **vs**  6.4ms · cost 453 · 968KB I/O · 313KB mem

**Gold SQL**
```sql
WITH c AS (SELECT customer_id, SUM(amount) AS spent FROM payment GROUP BY customer_id) SELECT customer_id, spent FROM c WHERE spent < (SELECT AVG(spent) FROM c)
```

**Model SQL**
```sql
WITH customer_totals AS (SELECT customer_id, SUM(amount) AS total_spent FROM payment_p2022_01 GROUP BY customer_id UNION ALL SELECT customer_id, SUM(amount) AS total_spent FROM payment_p2022_02 GROUP BY customer_id UNION ALL SELECT customer_id, SUM(amount) AS total_spent FROM payment_p2022_03 GROUP BY customer_id UNION ALL SELECT customer_id, SUM(amount) AS total_spent FROM payment_p2022_04 GROUP BY customer_id UNION ALL SELECT customer_id, SUM(amount) AS total_spent FROM payment_p2022_05 GROUP BY customer_id UNION ALL SELECT customer_id, SUM(amount) AS total_spent FROM payment_p2022_06 GROUP BY customer_id UNION ALL SELECT customer_id, SUM(amount) AS total_spent FROM payment GROUP BY customer_id), customer_spend AS (SELECT customer_id, SUM(total_spent) AS total_spent FROM customer_totals GROUP BY customer_id) SELECT customer_id, total_spent FROM customer_spend WHERE total_spent < (SELECT AVG(total_spent) FROM customer_spend) ORDER BY customer_id;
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
- **Efficiency (model vs gold):** 5.4ms · cost 495 · 968KB I/O · 40KB mem  **vs**  14.9ms · cost 810 · 1.9MB I/O · 886KB mem

**Gold SQL**
```sql
WITH m AS (SELECT EXTRACT(MONTH FROM payment_date) AS month, SUM(amount) AS rev FROM payment WHERE EXTRACT(YEAR FROM payment_date)=(SELECT MAX(EXTRACT(YEAR FROM payment_date)) FROM payment) GROUP BY month) SELECT month, rev, LAG(rev) OVER (ORDER BY month) AS prev_rev FROM m
```

**Model SQL**
```sql
WITH monthly_payments AS ( SELECT DATE_TRUNC('month', payment_date) AS month, SUM(amount) AS revenue FROM payment GROUP BY DATE_TRUNC('month', payment_date) ), latest_year AS ( SELECT MAX(EXTRACT(YEAR FROM month)) AS max_year FROM monthly_payments ) SELECT TO_CHAR(mp.month, 'YYYY-MM') AS month, mp.revenue, LAG(mp.revenue) OVER (ORDER BY mp.month) AS previous_month_revenue FROM monthly_payments mp, latest_year ly WHERE EXTRACT(YEAR FROM mp.month) = ly.max_year ORDER BY mp.month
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
| 2022-01 | 3094.78 |  |
| 2022-02 | 10164.97 | 3094.78 |
| 2022-03 | 11413.86 | 10164.97 |
| 2022-04 | 10759.52 | 11413.86 |
| 2022-05 | 11347.28 | 10759.52 |

### ❌ `hard_least_rented_film` — Which film has the fewest rentals? Show the film title and rental count.

- **Difficulty:** hard · **Pass rate:** 0% (1 runs) · **Tags:** join, group_by, order_by, limit
- **Outcome:** wrong_result — results contain rows that do not match the expected result
- **Efficiency (model vs gold):** 8.0ms · cost 710 · 1.9MB I/O · 243KB mem  **vs**  9.6ms · cost 710 · 1.9MB I/O · 243KB mem

**Gold SQL**
```sql
SELECT f.title, COUNT(*) AS rentals FROM rental r JOIN inventory i ON r.inventory_id=i.inventory_id JOIN film f ON i.film_id=f.film_id GROUP BY f.film_id, f.title ORDER BY rentals ASC, f.title LIMIT 1
```

**Model SQL**
```sql
SELECT f.title, COUNT(r.rental_id) AS rental_count FROM film f LEFT JOIN inventory i ON f.film_id = i.film_id LEFT JOIN rental r ON i.inventory_id = r.inventory_id GROUP BY f.film_id, f.title ORDER BY rental_count ASC, f.title LIMIT 1
```

**Gold result** (1 rows)
| title | rentals |
| --- | --- |
| HARDLY ROBBERS | 4 |

**Model result** (1 rows)
| title | rental_count |
| --- | --- |
| ALICE FANTASIA | 0 |

## Passes (showing 8 of 113)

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
- **Efficiency (model vs gold):** 0.1ms · cost 16 · 72KB I/O  **vs**  0.2ms · cost 16 · 72KB I/O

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
- **Efficiency (model vs gold):** 0.1ms · cost 5 · 16KB I/O  **vs**  0.0ms · cost 5 · 16KB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS actor_count FROM actor
```

**Model SQL**
```sql
SELECT COUNT(actor_id) FROM actor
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
- **Efficiency (model vs gold):** 2.7ms · cost 351 · 1.2MB I/O  **vs**  2.2ms · cost 351 · 1.2MB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS rental_count FROM rental
```

**Model SQL**
```sql
SELECT COUNT(rental_id) AS total_rentals FROM rental
```

**Gold result** (1 rows)
| rental_count |
| --- |
| 16044 |

**Model result** (1 rows)
| total_rentals |
| --- |
| 16044 |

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
- **Efficiency (model vs gold):** 0.2ms · cost 50 · 248KB I/O  **vs**  0.2ms · cost 50 · 248KB I/O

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
- **Efficiency (model vs gold):** 0.1ms · cost 13 · 40KB I/O  **vs**  0.2ms · cost 13 · 40KB I/O

**Gold SQL**
```sql
SELECT COUNT(*) AS city_count FROM city
```

**Model SQL**
```sql
SELECT COUNT(*) FROM city
```

**Gold result** (1 rows)
| city_count |
| --- |
| 600 |

**Model result** (1 rows)
| count |
| --- |
| 600 |
