"""The Daily Grind - Flask backend that serves the front end and a JSON API over MySQL.

Every SQL statement in this file is one fixed string literal. Values from the
user are never joined into SQL text; they are always passed separately as
%s parameters, so mysql-connector sends them as prepared values.

Run from the repository root:
    app\\venv\\Scripts\\python app\\app.py      (Windows)
    app/venv/bin/python app/app.py           (macOS / Linux)
then open http://127.0.0.1:5000
"""
import os
from datetime import datetime

import mysql.connector
from mysql.connector import errorcode
from flask import Flask, jsonify, request, send_from_directory

import db

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
app = Flask(__name__, static_folder=STATIC_DIR, static_url_path="")

ORDER_STATUSES = ["Pending", "Preparing", "Completed", "Cancelled"]


class ApiError(Exception):
    """A problem with the request itself (missing field, bad number, not found)."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


@app.errorhandler(ApiError)
def handle_api_error(err):
    return jsonify(error=err.message), err.status


# A plain-English hint for common MySQL errors. The response always also
# carries MySQL's own error text in "db_error", and the page shows both.
DB_HINTS = {
    errorcode.ER_ACCESS_DENIED_ERROR: (500, "MySQL refused the login. Check DB_USER and DB_PASSWORD in app/.env."),
    errorcode.ER_BAD_DB_ERROR: (500, "The coffee_shop database does not exist. Load db/schema.sql and db/sample_data.sql."),
    errorcode.ER_NO_REFERENCED_ROW_2: (400, "Foreign key violation: that customer, employee, product, or category does not exist."),
    errorcode.ER_ROW_IS_REFERENCED_2: (409, "Foreign key violation: this row is used by existing orders, so it cannot be deleted."),
    errorcode.ER_DUP_ENTRY: (409, "Duplicate key: that record already exists."),
    3819: (400, "Check constraint violation: prices must be >= 0 and quantities > 0."),
}


@app.errorhandler(mysql.connector.Error)
def handle_db_error(err):
    if isinstance(err, mysql.connector.errors.InterfaceError) and err.errno in (2003, 2005, 2013, -1):
        return jsonify(error="Cannot reach MySQL. Is the MySQL80 service running?", db_error=str(err)), 500
    status, hint = DB_HINTS.get(err.errno, (500, "The database rejected the request."))
    return jsonify(error=hint, db_error=str(err)), status


def body():
    return request.get_json(silent=True) or {}


def require_text(data, key, max_len, label):
    value = str(data.get(key, "")).strip()
    if not value:
        raise ApiError(f"{label} is required.")
    if len(value) > max_len:
        raise ApiError(f"{label} must be at most {max_len} characters.")
    return value


def require_int(value, label):
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ApiError(f"{label} must be a whole number.")


# =========================================================================== pages

@app.get("/")
def index():
    return send_from_directory(STATIC_DIR, "index.html")


# =========================================================================== lookups

@app.get("/api/meta")
def meta():
    return jsonify(
        statuses=ORDER_STATUSES,
        categories=db.query("SELECT category_id, category_name FROM Category ORDER BY category_name"),
        employees=db.query(
            "SELECT employee_id, first_name, last_name, job_position FROM Employee ORDER BY first_name, last_name"
        ),
    )


# =========================================================================== dashboard

SQL_DASHBOARD_KPIS = """
    SELECT
      (SELECT COALESCE(SUM(oi.quantity * oi.unit_price), 0)
         FROM OrderItem oi JOIN Orders o ON o.order_id = oi.order_id
        WHERE o.order_status <> 'Cancelled')                          AS revenue,
      (SELECT COUNT(*) FROM Orders WHERE order_status <> 'Cancelled')  AS orders,
      (SELECT COUNT(*) FROM Orders
        WHERE order_status IN ('Pending', 'Preparing'))                AS open_orders,
      (SELECT COUNT(*) FROM Customer)                                  AS customers
"""

SQL_SALES_BY_CATEGORY = """
    SELECT cat.category_name AS label, SUM(oi.quantity * oi.unit_price) AS value
    FROM OrderItem oi
    JOIN Orders o     ON o.order_id      = oi.order_id
    JOIN Product p    ON p.product_id    = oi.product_id
    JOIN Category cat ON cat.category_id = p.category_id
    WHERE o.order_status <> 'Cancelled'
    GROUP BY cat.category_id, cat.category_name
    ORDER BY value DESC
"""

SQL_TOP_PRODUCTS = """
    SELECT p.product_name AS label, SUM(oi.quantity) AS value
    FROM OrderItem oi
    JOIN Product p ON p.product_id = oi.product_id
    JOIN Orders o  ON o.order_id   = oi.order_id
    WHERE o.order_status <> 'Cancelled'
    GROUP BY p.product_id, p.product_name
    ORDER BY value DESC, p.product_name
    LIMIT 8
"""

SQL_TOP_CUSTOMERS = """
    SELECT c.customer_id, CONCAT(c.first_name, ' ', c.last_name) AS label,
           SUM(oi.quantity * oi.unit_price) AS value
    FROM Orders o
    JOIN OrderItem oi ON oi.order_id = o.order_id
    JOIN Customer c   ON c.customer_id = o.customer_id
    WHERE o.order_status <> 'Cancelled'
    GROUP BY c.customer_id, c.first_name, c.last_name
    ORDER BY value DESC, c.customer_id
    LIMIT 5
"""

SQL_STATUS_COUNTS = "SELECT order_status AS status, COUNT(*) AS count FROM Orders GROUP BY order_status"


@app.get("/api/dashboard")
def dashboard():
    kpis = db.query_one(SQL_DASHBOARD_KPIS)
    kpis["avg_order"] = (kpis["revenue"] / kpis["orders"]) if kpis["orders"] else 0
    return jsonify(
        kpis=kpis,
        by_category=db.query(SQL_SALES_BY_CATEGORY),
        top_products=db.query(SQL_TOP_PRODUCTS),
        top_customers=db.query(SQL_TOP_CUSTOMERS),
        status_counts=db.query(SQL_STATUS_COUNTS),
    )


# =========================================================================== orders

# Feature 1 (list page) and feature 2 (search / filter).
# An empty filter value turns that condition off: (%s = '' OR ...).
SQL_LIST_ORDERS = """
    SELECT o.order_id, o.order_datetime, o.order_status,
           o.customer_id, CONCAT(c.first_name, ' ', c.last_name) AS customer_name,
           o.employee_id, CONCAT(e.first_name, ' ', e.last_name) AS employee_name,
           COALESCE(SUM(oi.quantity * oi.unit_price), 0) AS order_total,
           COALESCE(SUM(oi.quantity), 0)                 AS item_count
    FROM Orders o
    JOIN Customer c        ON c.customer_id = o.customer_id
    JOIN Employee e        ON e.employee_id = o.employee_id
    LEFT JOIN OrderItem oi ON oi.order_id   = o.order_id
    WHERE (%s = '' OR o.order_status = %s)
      AND (%s = '' OR CONCAT(c.first_name, ' ', c.last_name) LIKE %s
                   OR CAST(o.order_id AS CHAR) = %s)
    GROUP BY o.order_id
    ORDER BY o.order_datetime DESC, o.order_id DESC
"""

SQL_GET_ORDER = """
    SELECT o.order_id, o.order_datetime, o.order_status,
           o.customer_id, CONCAT(c.first_name, ' ', c.last_name) AS customer_name,
           o.employee_id, CONCAT(e.first_name, ' ', e.last_name) AS employee_name,
           COALESCE(SUM(oi.quantity * oi.unit_price), 0) AS order_total,
           COALESCE(SUM(oi.quantity), 0)                 AS item_count
    FROM Orders o
    JOIN Customer c        ON c.customer_id = o.customer_id
    JOIN Employee e        ON e.employee_id = o.employee_id
    LEFT JOIN OrderItem oi ON oi.order_id   = o.order_id
    WHERE o.order_id = %s
    GROUP BY o.order_id
"""

SQL_ORDER_ITEMS = """
    SELECT oi.product_id, p.product_name, oi.quantity, oi.unit_price,
           oi.quantity * oi.unit_price AS line_total
    FROM OrderItem oi
    JOIN Product p ON p.product_id = oi.product_id
    WHERE oi.order_id = %s
    ORDER BY p.product_name
"""

SQL_INSERT_ORDER = """
    INSERT INTO Orders (customer_id, employee_id, order_datetime, order_status)
    VALUES (%s, %s, %s, 'Pending')
"""

SQL_PRODUCT_PRICE = "SELECT current_price FROM Product WHERE product_id = %s"

SQL_INSERT_ORDER_ITEM = """
    INSERT INTO OrderItem (order_id, product_id, quantity, unit_price)
    VALUES (%s, %s, %s, %s)
"""

SQL_UPDATE_ORDER = "UPDATE Orders SET order_status = %s, employee_id = %s WHERE order_id = %s"
SQL_ORDER_EXISTS = "SELECT 1 FROM Orders WHERE order_id = %s"
SQL_DELETE_ORDER = "DELETE FROM Orders WHERE order_id = %s"


@app.get("/api/orders")
def list_orders():
    status = request.args.get("status", "").strip()
    q = request.args.get("q", "").strip()
    return jsonify(db.query(SQL_LIST_ORDERS, (status, status, q, f"%{q}%", q)))


def load_order(order_id):
    order = db.query_one(SQL_GET_ORDER, (order_id,))
    if not order:
        raise ApiError("Order not found.", 404)
    order["items"] = db.query(SQL_ORDER_ITEMS, (order_id,))
    return order


@app.get("/api/orders/<int:order_id>")
def get_order(order_id):
    return jsonify(load_order(order_id))


@app.post("/api/orders")
def create_order():
    """Feature 4 (insert form). Orders has foreign keys to Customer and Employee,
    OrderItem has foreign keys to Orders and Product. The IDs are sent to MySQL
    as typed, so an unknown customer ID is rejected by the database itself and
    its error is returned to the page."""
    data = body()
    customer_id = require_int(data.get("customer_id"), "Customer ID")
    employee_id = require_int(data.get("employee_id"), "Employee ID")
    items = data.get("items") or []
    if not items:
        raise ApiError("Add at least one item to the order.")

    # OrderItem's key is (order_id, product_id), so merge repeated products.
    quantities = {}
    for item in items:
        pid = require_int(item.get("product_id"), "Product ID")
        qty = require_int(item.get("quantity"), "Quantity")
        quantities[pid] = quantities.get(pid, 0) + qty

    with db.transaction() as cur:
        cur.execute(SQL_INSERT_ORDER, (customer_id, employee_id, datetime.now().replace(microsecond=0)))
        order_id = cur.lastrowid
        for pid, qty in quantities.items():
            # The price is copied from the menu at the time of sale, so later
            # price changes do not rewrite past orders.
            cur.execute(SQL_PRODUCT_PRICE, (pid,))
            row = cur.fetchone()
            price = row["current_price"] if row else 0  # unknown product -> MySQL FK error below
            cur.execute(SQL_INSERT_ORDER_ITEM, (order_id, pid, qty, price))
    return jsonify(load_order(order_id)), 201


@app.patch("/api/orders/<int:order_id>")
def update_order(order_id):
    data = body()
    status = data.get("order_status")
    if status not in ORDER_STATUSES:
        raise ApiError("Unknown order status.")
    employee_id = require_int(data.get("employee_id"), "Employee ID")
    with db.transaction() as cur:
        cur.execute(SQL_ORDER_EXISTS, (order_id,))
        if not cur.fetchone():
            raise ApiError("Order not found.", 404)
        cur.execute(SQL_UPDATE_ORDER, (status, employee_id, order_id))
    return jsonify(load_order(order_id))


@app.delete("/api/orders/<int:order_id>")
def delete_order(order_id):
    # OrderItem rows go with it through ON DELETE CASCADE.
    count, _ = db.execute(SQL_DELETE_ORDER, (order_id,))
    if not count:
        raise ApiError("Order not found.", 404)
    return jsonify(ok=True)


# =========================================================================== customers

# Feature 1 (list page) and feature 2 (search by name or phone with LIKE).
SQL_LIST_CUSTOMERS = """
    SELECT c.customer_id, c.first_name, c.last_name,
           (SELECT GROUP_CONCAT(cp.phone_number ORDER BY cp.phone_number SEPARATOR ', ')
              FROM CustomerPhone cp WHERE cp.customer_id = c.customer_id) AS phones,
           COUNT(DISTINCT o.order_id) AS order_count,
           COALESCE(SUM(CASE WHEN o.order_status <> 'Cancelled'
                             THEN oi.quantity * oi.unit_price END), 0) AS total_spend,
           MAX(o.order_datetime) AS last_order
    FROM Customer c
    LEFT JOIN Orders o     ON o.customer_id = c.customer_id
    LEFT JOIN OrderItem oi ON oi.order_id   = o.order_id
    WHERE CONCAT(c.first_name, ' ', c.last_name) LIKE %s
       OR EXISTS (SELECT 1 FROM CustomerPhone cp
                  WHERE cp.customer_id = c.customer_id AND cp.phone_number LIKE %s)
    GROUP BY c.customer_id
    ORDER BY c.last_name, c.first_name
"""

SQL_GET_CUSTOMER = "SELECT customer_id, first_name, last_name FROM Customer WHERE customer_id = %s"
SQL_CUSTOMER_PHONES = "SELECT phone_number FROM CustomerPhone WHERE customer_id = %s ORDER BY phone_number"

SQL_CUSTOMER_ORDERS = """
    SELECT o.order_id, o.order_datetime, o.order_status,
           COALESCE(SUM(oi.quantity * oi.unit_price), 0) AS order_total,
           COALESCE(SUM(oi.quantity), 0)                 AS item_count
    FROM Orders o
    LEFT JOIN OrderItem oi ON oi.order_id = o.order_id
    WHERE o.customer_id = %s
    GROUP BY o.order_id
    ORDER BY o.order_datetime DESC
"""

SQL_INSERT_CUSTOMER = "INSERT INTO Customer (first_name, last_name) VALUES (%s, %s)"
SQL_UPDATE_CUSTOMER = "UPDATE Customer SET first_name = %s, last_name = %s WHERE customer_id = %s"
SQL_CUSTOMER_EXISTS = "SELECT 1 FROM Customer WHERE customer_id = %s"
SQL_DELETE_CUSTOMER = "DELETE FROM Customer WHERE customer_id = %s"
SQL_INSERT_PHONE = "INSERT INTO CustomerPhone (customer_id, phone_number) VALUES (%s, %s)"
SQL_DELETE_PHONES = "DELETE FROM CustomerPhone WHERE customer_id = %s"


@app.get("/api/customers")
def list_customers():
    like = "%" + request.args.get("q", "").strip() + "%"   # builds the LIKE value, not SQL
    return jsonify(db.query(SQL_LIST_CUSTOMERS, (like, like)))


@app.get("/api/customers/<int:customer_id>")
def get_customer(customer_id):
    customer = db.query_one(SQL_GET_CUSTOMER, (customer_id,))
    if not customer:
        raise ApiError("Customer not found.", 404)
    customer["phones"] = [r["phone_number"] for r in db.query(SQL_CUSTOMER_PHONES, (customer_id,))]
    customer["orders"] = db.query(SQL_CUSTOMER_ORDERS, (customer_id,))
    return jsonify(customer)


def clean_phones(raw):
    phones = []
    for p in raw or []:
        p = str(p).strip()
        if p and p not in phones:
            phones.append(p)
    return phones


@app.post("/api/customers")
def create_customer():
    data = body()
    first = require_text(data, "first_name", 20, "First name")
    last = require_text(data, "last_name", 20, "Last name")
    phones = clean_phones(data.get("phones"))
    with db.transaction() as cur:
        cur.execute(SQL_INSERT_CUSTOMER, (first, last))
        cid = cur.lastrowid
        for p in phones:
            cur.execute(SQL_INSERT_PHONE, (cid, p))
    return get_customer(cid)


@app.put("/api/customers/<int:customer_id>")
def update_customer(customer_id):
    data = body()
    first = require_text(data, "first_name", 20, "First name")
    last = require_text(data, "last_name", 20, "Last name")
    phones = clean_phones(data.get("phones"))
    with db.transaction() as cur:
        cur.execute(SQL_CUSTOMER_EXISTS, (customer_id,))
        if not cur.fetchone():
            raise ApiError("Customer not found.", 404)
        cur.execute(SQL_UPDATE_CUSTOMER, (first, last, customer_id))
        cur.execute(SQL_DELETE_PHONES, (customer_id,))
        for p in phones:
            cur.execute(SQL_INSERT_PHONE, (customer_id, p))
    return get_customer(customer_id)


@app.delete("/api/customers/<int:customer_id>")
def delete_customer(customer_id):
    # Orders use ON DELETE RESTRICT, so MySQL refuses to delete a customer
    # with past orders; the error handler returns MySQL's message.
    count, _ = db.execute(SQL_DELETE_CUSTOMER, (customer_id,))
    if not count:
        raise ApiError("Customer not found.", 404)
    return jsonify(ok=True)


# =========================================================================== products

SQL_LIST_PRODUCTS = """
    SELECT p.product_id, p.product_name, p.description, p.current_price,
           p.category_id, cat.category_name,
           COALESCE(SUM(CASE WHEN o.order_status <> 'Cancelled' THEN oi.quantity END), 0) AS units_sold
    FROM Product p
    JOIN Category cat      ON cat.category_id = p.category_id
    LEFT JOIN OrderItem oi ON oi.product_id   = p.product_id
    LEFT JOIN Orders o     ON o.order_id      = oi.order_id
    GROUP BY p.product_id
    ORDER BY cat.category_name, p.product_name
"""

SQL_INSERT_PRODUCT = """
    INSERT INTO Product (product_name, description, current_price, category_id)
    VALUES (%s, %s, %s, %s)
"""

SQL_UPDATE_PRODUCT = """
    UPDATE Product SET product_name = %s, description = %s, current_price = %s, category_id = %s
    WHERE product_id = %s
"""

SQL_DELETE_PRODUCT = "DELETE FROM Product WHERE product_id = %s"


@app.get("/api/products")
def list_products():
    return jsonify(db.query(SQL_LIST_PRODUCTS))


def product_fields(data):
    name = require_text(data, "product_name", 100, "Product name")
    desc = str(data.get("description") or "").strip() or None
    try:
        price = round(float(data.get("current_price")), 2)
    except (TypeError, ValueError):
        raise ApiError("Price must be a number.")
    category_id = require_int(data.get("category_id"), "Category")
    return name, desc, price, category_id


@app.post("/api/products")
def create_product():
    name, desc, price, cat = product_fields(body())
    _, pid = db.execute(SQL_INSERT_PRODUCT, (name, desc, price, cat))
    return jsonify(product_id=pid), 201


@app.put("/api/products/<int:product_id>")
def update_product(product_id):
    name, desc, price, cat = product_fields(body())
    db.execute(SQL_UPDATE_PRODUCT, (name, desc, price, cat, product_id))
    return jsonify(ok=True)


@app.delete("/api/products/<int:product_id>")
def delete_product(product_id):
    # OrderItem uses ON DELETE RESTRICT, so products in past sales are kept.
    count, _ = db.execute(SQL_DELETE_PRODUCT, (product_id,))
    if not count:
        raise ApiError("Product not found.", 404)
    return jsonify(ok=True)


# =========================================================================== employees

SQL_LIST_EMPLOYEES = """
    SELECT e.employee_id, e.first_name, e.last_name, e.job_position,
           COUNT(DISTINCT o.order_id) AS orders_handled,
           COUNT(DISTINCT CASE WHEN o.order_status IN ('Pending', 'Preparing')
                               THEN o.order_id END) AS open_orders,
           COALESCE(SUM(CASE WHEN o.order_status <> 'Cancelled'
                             THEN oi.quantity * oi.unit_price END), 0) AS sales
    FROM Employee e
    LEFT JOIN Orders o     ON o.employee_id = e.employee_id
    LEFT JOIN OrderItem oi ON oi.order_id   = o.order_id
    GROUP BY e.employee_id
    ORDER BY orders_handled DESC, e.employee_id
"""


@app.get("/api/employees")
def list_employees():
    return jsonify(db.query(SQL_LIST_EMPLOYEES))


# =========================================================================== reports

# Feature 3 (report). These are the report queries from db/queries.sql (D4),
# copied as written. Only Q1's hard-coded customer 26 is replaced by a %s
# parameter so the page can pick the customer.

SQL_CREATE_VIEW = """
    CREATE OR REPLACE VIEW v_order_totals AS
    SELECT o.order_id, o.customer_id, o.order_status,
           SUM(oi.quantity * oi.unit_price) AS order_total
    FROM Orders o
    JOIN OrderItem oi ON oi.order_id = o.order_id
    GROUP BY o.order_id, o.customer_id, o.order_status
"""

REPORTS = {
    "q1": ("Orders placed by one customer", "4-table join", """
        SELECT o.order_id, o.order_datetime, p.product_name, oi.quantity, oi.unit_price,
               oi.quantity * oi.unit_price AS line_total
        FROM Customer c
        JOIN Orders o     ON o.customer_id = c.customer_id
        JOIN OrderItem oi ON oi.order_id   = o.order_id
        JOIN Product p    ON p.product_id  = oi.product_id
        WHERE c.customer_id = %s
        ORDER BY o.order_datetime, p.product_name"""),
    "q2": ("Total sales for each product category", "4-table join + GROUP BY", """
        SELECT cat.category_name, SUM(oi.quantity * oi.unit_price) AS total_sales
        FROM OrderItem oi
        JOIN Orders o     ON o.order_id      = oi.order_id
        JOIN Product p    ON p.product_id    = oi.product_id
        JOIN Category cat ON cat.category_id = p.category_id
        WHERE o.order_status <> 'Cancelled'
        GROUP BY cat.category_id, cat.category_name
        ORDER BY total_sales DESC"""),
    "q3": ("Most popular products (at least 5 sold)", "GROUP BY + HAVING", """
        SELECT p.product_name, SUM(oi.quantity) AS total_qty
        FROM OrderItem oi
        JOIN Product p ON p.product_id = oi.product_id
        JOIN Orders o  ON o.order_id   = oi.order_id
        WHERE o.order_status <> 'Cancelled'
        GROUP BY p.product_id, p.product_name
        HAVING SUM(oi.quantity) >= 5
        ORDER BY total_qty DESC, p.product_name"""),
    "q4": ("Employees with at least 3 non-cancelled orders", "GROUP BY + HAVING", """
        SELECT e.employee_id, e.first_name, e.last_name, COUNT(*) AS orders_handled
        FROM Employee e
        JOIN Orders o ON o.employee_id = e.employee_id
        WHERE o.order_status <> 'Cancelled'
        GROUP BY e.employee_id, e.first_name, e.last_name
        HAVING COUNT(*) >= 3
        ORDER BY orders_handled DESC, e.employee_id"""),
    "q5": ("Orders handled by every employee", "LEFT JOIN", """
        SELECT e.employee_id, e.first_name, e.last_name, COUNT(o.order_id) AS orders_handled
        FROM Employee e
        LEFT JOIN Orders o ON o.employee_id = e.employee_id
        GROUP BY e.employee_id, e.first_name, e.last_name
        ORDER BY orders_handled DESC, e.employee_id"""),
    "q6": ("Customers who have never ordered", "LEFT JOIN, unmatched rows", """
        SELECT c.customer_id, c.first_name, c.last_name
        FROM Customer c
        LEFT JOIN Orders o ON o.customer_id = c.customer_id
        WHERE o.order_id IS NULL
        ORDER BY c.customer_id"""),
    "q7": ("Most recent order of each customer", "CTE + window function", """
        WITH ranked AS (
            SELECT customer_id, order_id, order_datetime, order_status,
                   ROW_NUMBER() OVER (PARTITION BY customer_id
                                      ORDER BY order_datetime DESC, order_id DESC) AS rn
            FROM Orders
        )
        SELECT customer_id, order_id, order_datetime, order_status
        FROM ranked
        WHERE rn = 1
        ORDER BY customer_id"""),
    "q8": ("Products ranked by revenue within category", "CTE + window function", """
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
        ORDER BY category_name, rank_in_category, product_name"""),
    "q9": ("Customers who spent more than average", "CTE + subquery", """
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
        ORDER BY cs.total_spend DESC, c.customer_id"""),
    "q10": ("First rows of the v_order_totals view", "CREATE VIEW", """
        SELECT order_id, customer_id, order_status, order_total
        FROM v_order_totals
        ORDER BY order_id
        LIMIT 5"""),
    "q11": ("Top 5 customers by total spend", "uses view", """
        SELECT c.customer_id, c.first_name, c.last_name, SUM(v.order_total) AS total_spend
        FROM v_order_totals v
        JOIN Customer c ON c.customer_id = v.customer_id
        WHERE v.order_status <> 'Cancelled'
        GROUP BY c.customer_id, c.first_name, c.last_name
        ORDER BY total_spend DESC, c.customer_id
        LIMIT 5"""),
}

VIEW_REPORTS = {"q10", "q11"}


@app.get("/api/reports")
def list_reports():
    return jsonify([{"key": k, "title": t, "technique": tech} for k, (t, tech, _) in REPORTS.items()])


@app.get("/api/reports/<key>")
def run_report(key):
    if key not in REPORTS:
        raise ApiError("Unknown report.", 404)
    title, technique, sql = REPORTS[key]
    if key in VIEW_REPORTS:
        # Q10 and Q11 read the view from D4. Create it (same definition as
        # db/queries.sql) in case queries.sql has not been run on this database.
        db.execute(SQL_CREATE_VIEW)
    if key == "q1":
        rows = db.query(sql, (require_int(request.args.get("customer_id", 26), "Customer ID"),))
    else:
        rows = db.query(sql)
    return jsonify(title=title, technique=technique, sql=sql.strip(), rows=rows)


if __name__ == "__main__":
    app.run(debug=True)
