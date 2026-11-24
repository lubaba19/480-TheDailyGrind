USE coffee_shop;

-- Q1 (Q1): Orders placed by one customer with products, quantity, and line total. [4-table join]
SELECT o.order_id, o.order_datetime, p.product_name, oi.quantity, oi.unit_price,
       oi.quantity * oi.unit_price AS line_total
FROM Customer c
JOIN Orders o     ON o.customer_id = c.customer_id
JOIN OrderItem oi ON oi.order_id   = o.order_id
JOIN Product p    ON p.product_id  = oi.product_id
WHERE c.customer_id = 26
ORDER BY o.order_datetime;

-- Q2 (Q3): Total sales for each product category. [4-table join + GROUP BY]
SELECT cat.category_name, SUM(oi.quantity * oi.unit_price) AS total_sales
FROM OrderItem oi
JOIN Orders o     ON o.order_id      = oi.order_id
JOIN Product p    ON p.product_id    = oi.product_id
JOIN Category cat ON cat.category_id = p.category_id
WHERE o.order_status <> 'Cancelled'
GROUP BY cat.category_id, cat.category_name
ORDER BY total_sales DESC;

-- Q3 (Q2): Most popular products (at least 5 units sold). [GROUP BY + HAVING]
SELECT p.product_name, SUM(oi.quantity) AS total_qty
FROM OrderItem oi
JOIN Product p ON p.product_id = oi.product_id
JOIN Orders o  ON o.order_id   = oi.order_id
WHERE o.order_status <> 'Cancelled'
GROUP BY p.product_id, p.product_name
HAVING SUM(oi.quantity) >= 5
ORDER BY total_qty DESC;

-- Q4 (Q4): Employees who handled at least 3 non-cancelled orders. [GROUP BY + HAVING]
SELECT e.employee_id, e.first_name, e.last_name, COUNT(*) AS orders_handled
FROM Employee e
JOIN Orders o ON o.employee_id = e.employee_id
WHERE o.order_status <> 'Cancelled'
GROUP BY e.employee_id, e.first_name, e.last_name
HAVING COUNT(*) >= 3
ORDER BY orders_handled DESC;

-- Q5 (Q4): Number of orders handled by every employee, including those with none. [LEFT JOIN]
SELECT e.employee_id, e.first_name, e.last_name, COUNT(o.order_id) AS orders_handled
FROM Employee e
LEFT JOIN Orders o ON o.employee_id = e.employee_id
GROUP BY e.employee_id, e.first_name, e.last_name
ORDER BY orders_handled DESC;

-- Q6 (Q5): Customers who have never placed an order. [LEFT JOIN, unmatched rows]
SELECT c.customer_id, c.first_name, c.last_name
FROM Customer c
LEFT JOIN Orders o ON o.customer_id = c.customer_id
WHERE o.order_id IS NULL;

-- Q7 (R9): Most recent order of each customer. [CTE + window function]
WITH ranked AS (
    SELECT customer_id, order_id, order_datetime, order_status,
           ROW_NUMBER() OVER (PARTITION BY customer_id
                              ORDER BY order_datetime DESC) AS rn
    FROM Orders
)
SELECT customer_id, order_id, order_datetime, order_status
FROM ranked
WHERE rn = 1
ORDER BY customer_id;

-- Q8 (Q3): Products ranked by revenue within their category. [CTE + window function]
WITH product_revenue AS (
    SELECT cat.category_name, p.product_name,
           SUM(oi.quantity * oi.unit_price) AS revenue
    FROM OrderItem oi
    JOIN Orders o     ON o.order_id      = oi.order_id
    JOIN Product p    ON p.product_id    = oi.product_id
    JOIN Category cat ON cat.category_id = p.category_id
    WHERE o.order_status <> 'Cancelled'
    GROUP BY cat.category_name, p.product_id, p.product_name
)
SELECT category_name, product_name, revenue,
       RANK() OVER (PARTITION BY category_name ORDER BY revenue DESC) AS rank_in_category
FROM product_revenue;

-- Q9 (R9): Customers who spent more than the average customer. [CTE + subquery]
WITH customer_spend AS (
    SELECT o.customer_id, SUM(oi.quantity * oi.unit_price) AS total_spend
    FROM Orders o
    JOIN OrderItem oi ON oi.order_id = o.order_id
    WHERE o.order_status <> 'Cancelled'
    GROUP BY o.customer_id
)
SELECT c.customer_id, c.first_name, c.last_name, cs.total_spend
FROM customer_spend cs
JOIN Customer c ON c.customer_id = cs.customer_id
WHERE cs.total_spend > (SELECT AVG(total_spend) FROM customer_spend)
ORDER BY cs.total_spend DESC;

-- Q10 (R8): View of each order's total. [CREATE VIEW]
DROP VIEW IF EXISTS v_order_totals;
CREATE VIEW v_order_totals AS
SELECT o.order_id, o.customer_id, o.order_status,
       SUM(oi.quantity * oi.unit_price) AS order_total
FROM Orders o
JOIN OrderItem oi ON oi.order_id = o.order_id
GROUP BY o.order_id, o.customer_id, o.order_status;

-- Q11 (Q1): Top 5 customers by total spend, read from the view. [uses view]
SELECT c.customer_id, c.first_name, c.last_name, SUM(v.order_total) AS total_spend
FROM v_order_totals v
JOIN Customer c ON c.customer_id = v.customer_id
WHERE v.order_status <> 'Cancelled'
GROUP BY c.customer_id, c.first_name, c.last_name
ORDER BY total_spend DESC
LIMIT 5;

-- Q12 (R10): Reassign a pending order to another employee and mark it Preparing. [transaction]
-- Changes order 3; re-run data.sql to reset.
START TRANSACTION;
UPDATE Orders SET employee_id = 5 WHERE order_id = 3;
UPDATE Orders SET order_status = 'Preparing' WHERE order_id = 3;
COMMIT;

-- Q13 (R9, R10, R12): Insert an order and item through foreign keys, then delete them. [INSERT/DELETE via FK]
START TRANSACTION;
INSERT INTO Orders (customer_id, employee_id, order_datetime, order_status)
VALUES (5, 8, '2026-11-23 09:00:00', 'Pending');
INSERT INTO OrderItem (order_id, product_id, quantity, unit_price)
VALUES (LAST_INSERT_ID(), 9, 2, 4.50);

-- DELETE FROM Product WHERE product_id = 1;
DELETE FROM OrderItem WHERE order_id = LAST_INSERT_ID();
DELETE FROM Orders WHERE order_id = LAST_INSERT_ID();
COMMIT;
