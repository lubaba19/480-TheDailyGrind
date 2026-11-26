USE coffee_shop;

-- Q1 (R15): Orders placed by one customer with products, quantity, and line total. [4-table join]
SELECT o.order_id, o.order_datetime, p.product_name, oi.quantity, oi.unit_price,
       oi.quantity * oi.unit_price AS line_total
FROM Customer c
JOIN Orders o     ON o.customer_id = c.customer_id
JOIN OrderItem oi ON oi.order_id   = o.order_id
JOIN Product p    ON p.product_id  = oi.product_id
WHERE c.customer_id = 26
ORDER BY o.order_datetime, p.product_name;

-- Q2 (R17): Total sales for each product category. [4-table join + GROUP BY]
SELECT cat.category_name, SUM(oi.quantity * oi.unit_price) AS total_sales
FROM OrderItem oi
JOIN Orders o     ON o.order_id      = oi.order_id
JOIN Product p    ON p.product_id    = oi.product_id
JOIN Category cat ON cat.category_id = p.category_id
WHERE o.order_status <> 'Cancelled'
GROUP BY cat.category_id, cat.category_name
ORDER BY total_sales DESC;

-- Q3 (R16): Most popular products (at least 5 units sold). [GROUP BY + HAVING]
SELECT p.product_name, SUM(oi.quantity) AS total_qty
FROM OrderItem oi
JOIN Product p ON p.product_id = oi.product_id
JOIN Orders o  ON o.order_id   = oi.order_id
WHERE o.order_status <> 'Cancelled'
GROUP BY p.product_id, p.product_name
HAVING SUM(oi.quantity) >= 5
ORDER BY total_qty DESC, p.product_name;

-- Q4 (R18): Employees who handled at least 3 non-cancelled orders. [GROUP BY + HAVING]
SELECT e.employee_id, e.first_name, e.last_name, COUNT(*) AS orders_handled
FROM Employee e
JOIN Orders o ON o.employee_id = e.employee_id
WHERE o.order_status <> 'Cancelled'
GROUP BY e.employee_id, e.first_name, e.last_name
HAVING COUNT(*) >= 3
ORDER BY orders_handled DESC, e.employee_id;

-- Q5 (R18): Number of orders handled by every employee, including those with none. [LEFT JOIN]
SELECT e.employee_id, e.first_name, e.last_name, COUNT(o.order_id) AS orders_handled
FROM Employee e
LEFT JOIN Orders o ON o.employee_id = e.employee_id
GROUP BY e.employee_id, e.first_name, e.last_name
ORDER BY orders_handled DESC, e.employee_id;

-- Q6 (R19): Customers who have never placed an order. [LEFT JOIN, unmatched rows]
SELECT c.customer_id, c.first_name, c.last_name
FROM Customer c
LEFT JOIN Orders o ON o.customer_id = c.customer_id
WHERE o.order_id IS NULL
ORDER BY c.customer_id;

-- Q7 (R20): Most recent order of each customer. [CTE + window function]
WITH ranked AS (
    SELECT customer_id, order_id, order_datetime, order_status,
           ROW_NUMBER() OVER (PARTITION BY customer_id
                              ORDER BY order_datetime DESC, order_id DESC) AS rn
    FROM Orders
)
SELECT customer_id, order_id, order_datetime, order_status
FROM ranked
WHERE rn = 1
ORDER BY customer_id;

-- Q8 (R17): Products ranked by revenue within their category. [CTE + window function]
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
FROM product_revenue
ORDER BY category_name, rank_in_category, product_name;

-- Q9 (R21): Customers who spent more than the average customer. [CTE + subquery]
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
ORDER BY cs.total_spend DESC, c.customer_id;

-- Q10 (R22): View of each order's total, then its first rows. [CREATE VIEW]
DROP VIEW IF EXISTS v_order_totals;
CREATE VIEW v_order_totals AS
SELECT o.order_id, o.customer_id, o.order_status,
       SUM(oi.quantity * oi.unit_price) AS order_total
FROM Orders o
JOIN OrderItem oi ON oi.order_id = o.order_id
GROUP BY o.order_id, o.customer_id, o.order_status;

SELECT order_id, customer_id, order_status, order_total
FROM v_order_totals
ORDER BY order_id
LIMIT 5;

-- Q11 (R22): Top 5 customers by total spend, read from the view. [uses view]
SELECT c.customer_id, c.first_name, c.last_name, SUM(v.order_total) AS total_spend
FROM v_order_totals v
JOIN Customer c ON c.customer_id = v.customer_id
WHERE v.order_status <> 'Cancelled'
GROUP BY c.customer_id, c.first_name, c.last_name
ORDER BY total_spend DESC, c.customer_id
LIMIT 5;

-- Q12 (R23): Reassign a pending order to another employee and mark it Preparing. [transaction]
-- Changes order 3 (only while it is still Pending, so re-running does nothing).
START TRANSACTION;
SELECT order_id, employee_id, order_status FROM Orders WHERE order_id = 3;   -- before
UPDATE Orders SET employee_id = 5
WHERE order_id = 3 AND order_status = 'Pending';
UPDATE Orders SET order_status = 'Preparing'
WHERE order_id = 3 AND order_status = 'Pending';
SELECT order_id, employee_id, order_status FROM Orders WHERE order_id = 3;   -- after
COMMIT;

-- Q13 (R9, R10, R12): Insert an order and an item through foreign keys, then delete the order
-- and show what ON DELETE CASCADE did to its item. [INSERT/DELETE via FK, transaction]
START TRANSACTION;
INSERT INTO Orders (customer_id, employee_id, order_datetime, order_status)
VALUES (5, 8, '2026-11-23 09:00:00', 'Pending');
SET @new_order = LAST_INSERT_ID();
INSERT INTO OrderItem (order_id, product_id, quantity, unit_price)
VALUES (@new_order, 9, 2, 4.50);

SELECT COUNT(*) AS items_before_delete FROM OrderItem WHERE order_id = @new_order;
DELETE FROM Orders WHERE order_id = @new_order;
SELECT COUNT(*) AS items_after_delete FROM OrderItem WHERE order_id = @new_order;
COMMIT;
