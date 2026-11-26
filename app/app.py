"""The Daily Grind - Flask backend that serves the front end and a JSON API over MySQL.

Run from the repository root:
    python app/app.py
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

# Line total and "money that counts" follow the same rule as db/queries.sql:
# cancelled orders are excluded from sales figures.
LINE_TOTAL = "oi.quantity * oi.unit_price"


class ApiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


@app.errorhandler(ApiError)
def handle_api_error(err):
    return jsonify(error=err.message), err.status


@app.errorhandler(mysql.connector.Error)
def handle_db_error(err):
    if err.errno == errorcode.ER_ACCESS_DENIED_ERROR:
        msg = "MySQL refused the login. Check DB_USER and DB_PASSWORD in app/.env."
        return jsonify(error=msg), 500
    if err.errno == errorcode.ER_BAD_DB_ERROR:
        msg = "The coffee_shop database does not exist. Run db/schema.sql and db/sample_data.sql."
        return jsonify(error=msg), 500
    if err.errno == errorcode.ER_ROW_IS_REFERENCED_2:
        return jsonify(error="This record is used by existing orders, so it cannot be deleted."), 409
    if err.errno == errorcode.ER_NO_REFERENCED_ROW_2:
        return jsonify(error="That customer, employee, product, or category does not exist."), 400
    if err.errno == errorcode.ER_DUP_ENTRY:
        return jsonify(error="That record already exists."), 409
    if err.errno == 3819:  # ER_CHECK_CONSTRAINT_VIOLATED
        return jsonify(error="A value broke a database rule (prices must be >= 0, quantities > 0)."), 400
    if isinstance(err, mysql.connector.errors.InterfaceError):
        return jsonify(error="Cannot reach MySQL. Is the MySQL80 service running?"), 500
    return jsonify(error=f"Database error: {err.msg}"), 500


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


# --------------------------------------------------------------------------- pages

@app.get("/")
def index():
    return send_from_directory(STATIC_DIR, "index.html")


# --------------------------------------------------------------------------- lookups

@app.get("/api/meta")
def meta():
    return jsonify(
        statuses=ORDER_STATUSES,
        categories=db.query("SELECT category_id, category_name FROM Category ORDER BY category_name"),
        employees=db.query(
            "SELECT employee_id, first_name, last_name, job_position FROM Employee ORDER BY first_name, last_name"
        ),
    )


# --------------------------------------------------------------------------- dashboard

@app.get("/api/dashboard")
def dashboard():
    kpis = db.query_one(f"""
        SELECT
          (SELECT COALESCE(SUM({LINE_TOTAL}), 0)
             FROM OrderItem oi JOIN Orders o ON o.order_id = oi.order_id
            WHERE o.order_status <> 'Cancelled')                         AS revenue,
          (SELECT COUNT(*) FROM Orders WHERE order_status <> 'Cancelled') AS orders,
          (SELECT COUNT(*) FROM Orders
            WHERE order_status IN ('Pending', 'Preparing'))               AS open_orders,
          (SELECT COUNT(*) FROM Customer)                                 AS customers
    """)
    kpis["avg_order"] = (kpis["revenue"] / kpis["orders"]) if kpis["orders"] else 0

    by_category = db.query(f"""
        SELECT cat.category_name AS label, SUM({LINE_TOTAL}) AS value
        FROM OrderItem oi
        JOIN Orders o     ON o.order_id      = oi.order_id
        JOIN Product p    ON p.product_id    = oi.product_id
        JOIN Category cat ON cat.category_id = p.category_id
        WHERE o.order_status <> 'Cancelled'
        GROUP BY cat.category_id, cat.category_name
        ORDER BY value DESC
    """)
    top_products = db.query("""
        SELECT p.product_name AS label, SUM(oi.quantity) AS value
        FROM OrderItem oi
        JOIN Product p ON p.product_id = oi.product_id
        JOIN Orders o  ON o.order_id   = oi.order_id
        WHERE o.order_status <> 'Cancelled'
        GROUP BY p.product_id, p.product_name
        ORDER BY value DESC, p.product_name
        LIMIT 8
    """)
    top_customers = db.query(f"""
        SELECT c.customer_id, CONCAT(c.first_name, ' ', c.last_name) AS label,
               SUM({LINE_TOTAL}) AS value
        FROM Orders o
        JOIN OrderItem oi ON oi.order_id = o.order_id
        JOIN Customer c   ON c.customer_id = o.customer_id
        WHERE o.order_status <> 'Cancelled'
        GROUP BY c.customer_id, c.first_name, c.last_name
        ORDER BY value DESC, c.customer_id
        LIMIT 5
    """)
    status_counts = db.query("""
        SELECT order_status AS status, COUNT(*) AS count FROM Orders GROUP BY order_status
    """)
    return jsonify(kpis=kpis, by_category=by_category, top_products=top_products,
                   top_customers=top_customers, status_counts=status_counts)


# --------------------------------------------------------------------------- orders

ORDER_LIST_SQL = f"""
    SELECT o.order_id, o.order_datetime, o.order_status,
           o.customer_id, CONCAT(c.first_name, ' ', c.last_name) AS customer_name,
           o.employee_id, CONCAT(e.first_name, ' ', e.last_name) AS employee_name,
           COALESCE(SUM({LINE_TOTAL}), 0) AS order_total,
           COALESCE(SUM(oi.quantity), 0)  AS item_count
    FROM Orders o
    JOIN Customer c       ON c.customer_id = o.customer_id
    JOIN Employee e       ON e.employee_id = o.employee_id
    LEFT JOIN OrderItem oi ON oi.order_id  = o.order_id
"""


@app.get("/api/orders")
def list_orders():
    where, params = [], []
    status = request.args.get("status")
    if status:
        where.append("o.order_status = %s")
        params.append(status)
    q = request.args.get("q", "").strip()
    if q:
        where.append("(CONCAT(c.first_name, ' ', c.last_name) LIKE %s OR o.order_id = %s)")
        params += [f"%{q}%", q if q.isdigit() else -1]
    sql = ORDER_LIST_SQL
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " GROUP BY o.order_id ORDER BY o.order_datetime DESC, o.order_id DESC"
    return jsonify(db.query(sql, params))


def load_order(order_id):
    order = db.query_one(ORDER_LIST_SQL + " WHERE o.order_id = %s GROUP BY o.order_id", (order_id,))
    if not order:
        raise ApiError("Order not found.", 404)
    order["items"] = db.query(f"""
        SELECT oi.product_id, p.product_name, oi.quantity, oi.unit_price,
               {LINE_TOTAL} AS line_total
        FROM OrderItem oi JOIN Product p ON p.product_id = oi.product_id
        WHERE oi.order_id = %s
        ORDER BY p.product_name
    """, (order_id,))
    return order


@app.get("/api/orders/<int:order_id>")
def get_order(order_id):
    return jsonify(load_order(order_id))


@app.post("/api/orders")
def create_order():
    data = body()
    customer_id = require_int(data.get("customer_id"), "Customer")
    employee_id = require_int(data.get("employee_id"), "Employee")
    items = data.get("items") or []
    if not items:
        raise ApiError("Add at least one item to the order.")

    # OrderItem's key is (order_id, product_id), so merge repeated products.
    quantities = {}
    for item in items:
        pid = require_int(item.get("product_id"), "Product")
        qty = require_int(item.get("quantity"), "Quantity")
        if qty <= 0:
            raise ApiError("Quantities must be at least 1.")
        quantities[pid] = quantities.get(pid, 0) + qty

    with db.transaction() as cur:
        cur.execute(
            "INSERT INTO Orders (customer_id, employee_id, order_datetime, order_status) "
            "VALUES (%s, %s, %s, 'Pending')",
            (customer_id, employee_id, datetime.now().replace(microsecond=0)),
        )
        order_id = cur.lastrowid
        for pid, qty in quantities.items():
            # The price is copied from the menu at the time of sale, so later
            # price changes do not rewrite past orders.
            cur.execute("SELECT current_price FROM Product WHERE product_id = %s", (pid,))
            row = cur.fetchone()
            if not row:
                raise ApiError(f"Product {pid} does not exist.")
            cur.execute(
                "INSERT INTO OrderItem (order_id, product_id, quantity, unit_price) VALUES (%s, %s, %s, %s)",
                (order_id, pid, qty, row["current_price"]),
            )
    return jsonify(load_order(order_id)), 201


@app.patch("/api/orders/<int:order_id>")
def update_order(order_id):
    data = body()
    sets, params = [], []
    if "order_status" in data:
        if data["order_status"] not in ORDER_STATUSES:
            raise ApiError("Unknown order status.")
        sets.append("order_status = %s")
        params.append(data["order_status"])
    if "employee_id" in data:
        sets.append("employee_id = %s")
        params.append(require_int(data["employee_id"], "Employee"))
    if not sets:
        raise ApiError("Nothing to update.")
    with db.transaction() as cur:
        cur.execute(f"UPDATE Orders SET {', '.join(sets)} WHERE order_id = %s", params + [order_id])
        cur.execute("SELECT 1 FROM Orders WHERE order_id = %s", (order_id,))
        if not cur.fetchone():
            raise ApiError("Order not found.", 404)
    return jsonify(load_order(order_id))


@app.delete("/api/orders/<int:order_id>")
def delete_order(order_id):
    # OrderItem rows go with it through ON DELETE CASCADE.
    count, _ = db.execute("DELETE FROM Orders WHERE order_id = %s", (order_id,))
    if not count:
        raise ApiError("Order not found.", 404)
    return jsonify(ok=True)


# --------------------------------------------------------------------------- customers

@app.get("/api/customers")
def list_customers():
    q = request.args.get("q", "").strip()
    sql = f"""
        SELECT c.customer_id, c.first_name, c.last_name,
               (SELECT GROUP_CONCAT(phone_number ORDER BY phone_number SEPARATOR ', ')
                  FROM CustomerPhone cp WHERE cp.customer_id = c.customer_id) AS phones,
               COUNT(DISTINCT o.order_id) AS order_count,
               COALESCE(SUM(CASE WHEN o.order_status <> 'Cancelled' THEN {LINE_TOTAL} END), 0) AS total_spend,
               MAX(o.order_datetime) AS last_order
        FROM Customer c
        LEFT JOIN Orders o     ON o.customer_id = c.customer_id
        LEFT JOIN OrderItem oi ON oi.order_id   = o.order_id
    """
    params = []
    if q:
        sql += """ WHERE CONCAT(c.first_name, ' ', c.last_name) LIKE %s
                   OR EXISTS (SELECT 1 FROM CustomerPhone cp
                              WHERE cp.customer_id = c.customer_id AND cp.phone_number LIKE %s)"""
        params = [f"%{q}%", f"%{q}%"]
    sql += " GROUP BY c.customer_id ORDER BY c.last_name, c.first_name"
    return jsonify(db.query(sql, params))


@app.get("/api/customers/<int:customer_id>")
def get_customer(customer_id):
    customer = db.query_one(
        "SELECT customer_id, first_name, last_name FROM Customer WHERE customer_id = %s", (customer_id,)
    )
    if not customer:
        raise ApiError("Customer not found.", 404)
    customer["phones"] = [r["phone_number"] for r in db.query(
        "SELECT phone_number FROM CustomerPhone WHERE customer_id = %s ORDER BY phone_number", (customer_id,)
    )]
    customer["orders"] = db.query(
        ORDER_LIST_SQL + " WHERE o.customer_id = %s GROUP BY o.order_id ORDER BY o.order_datetime DESC",
        (customer_id,),
    )
    return jsonify(customer)


def clean_phones(raw):
    phones = []
    for p in raw or []:
        p = str(p).strip()
        if not p:
            continue
        if len(p) > 20:
            raise ApiError("Phone numbers must be at most 20 characters.")
        if p not in phones:
            phones.append(p)
    return phones


@app.post("/api/customers")
def create_customer():
    data = body()
    first = require_text(data, "first_name", 20, "First name")
    last = require_text(data, "last_name", 20, "Last name")
    phones = clean_phones(data.get("phones"))
    with db.transaction() as cur:
        cur.execute("INSERT INTO Customer (first_name, last_name) VALUES (%s, %s)", (first, last))
        cid = cur.lastrowid
        for p in phones:
            cur.execute("INSERT INTO CustomerPhone (customer_id, phone_number) VALUES (%s, %s)", (cid, p))
    return get_customer(cid)


@app.put("/api/customers/<int:customer_id>")
def update_customer(customer_id):
    data = body()
    first = require_text(data, "first_name", 20, "First name")
    last = require_text(data, "last_name", 20, "Last name")
    phones = clean_phones(data.get("phones"))
    with db.transaction() as cur:
        cur.execute("SELECT 1 FROM Customer WHERE customer_id = %s", (customer_id,))
        if not cur.fetchone():
            raise ApiError("Customer not found.", 404)
        cur.execute("UPDATE Customer SET first_name = %s, last_name = %s WHERE customer_id = %s",
                    (first, last, customer_id))
        cur.execute("DELETE FROM CustomerPhone WHERE customer_id = %s", (customer_id,))
        for p in phones:
            cur.execute("INSERT INTO CustomerPhone (customer_id, phone_number) VALUES (%s, %s)",
                        (customer_id, p))
    return get_customer(customer_id)


@app.delete("/api/customers/<int:customer_id>")
def delete_customer(customer_id):
    # Orders use ON DELETE RESTRICT, so customers with past orders are kept.
    try:
        count, _ = db.execute("DELETE FROM Customer WHERE customer_id = %s", (customer_id,))
    except mysql.connector.Error as err:
        if err.errno == errorcode.ER_ROW_IS_REFERENCED_2:
            raise ApiError("This customer has past orders, which must be kept, so they cannot be deleted.", 409)
        raise
    if not count:
        raise ApiError("Customer not found.", 404)
    return jsonify(ok=True)


# --------------------------------------------------------------------------- products

@app.get("/api/products")
def list_products():
    return jsonify(db.query("""
        SELECT p.product_id, p.product_name, p.description, p.current_price,
               p.category_id, cat.category_name,
               COALESCE(SUM(CASE WHEN o.order_status <> 'Cancelled' THEN oi.quantity END), 0) AS units_sold
        FROM Product p
        JOIN Category cat      ON cat.category_id = p.category_id
        LEFT JOIN OrderItem oi ON oi.product_id   = p.product_id
        LEFT JOIN Orders o     ON o.order_id      = oi.order_id
        GROUP BY p.product_id
        ORDER BY cat.category_name, p.product_name
    """))


def product_fields(data):
    name = require_text(data, "product_name", 100, "Product name")
    desc = str(data.get("description") or "").strip() or None
    if desc and len(desc) > 250:
        raise ApiError("Description must be at most 250 characters.")
    try:
        price = round(float(data.get("current_price")), 2)
    except (TypeError, ValueError):
        raise ApiError("Price must be a number.")
    if price < 0 or price > 9999.99:
        raise ApiError("Price must be between 0 and 9999.99.")
    category_id = require_int(data.get("category_id"), "Category")
    return name, desc, price, category_id


@app.post("/api/products")
def create_product():
    name, desc, price, cat = product_fields(body())
    _, pid = db.execute(
        "INSERT INTO Product (product_name, description, current_price, category_id) VALUES (%s, %s, %s, %s)",
        (name, desc, price, cat),
    )
    return jsonify(product_id=pid), 201


@app.put("/api/products/<int:product_id>")
def update_product(product_id):
    name, desc, price, cat = product_fields(body())
    db.execute(
        "UPDATE Product SET product_name = %s, description = %s, current_price = %s, category_id = %s "
        "WHERE product_id = %s",
        (name, desc, price, cat, product_id),
    )
    return jsonify(ok=True)


@app.delete("/api/products/<int:product_id>")
def delete_product(product_id):
    try:
        count, _ = db.execute("DELETE FROM Product WHERE product_id = %s", (product_id,))
    except mysql.connector.Error as err:
        if err.errno == errorcode.ER_ROW_IS_REFERENCED_2:
            raise ApiError("This product appears in past sales, so it cannot be deleted. Change it instead.", 409)
        raise
    if not count:
        raise ApiError("Product not found.", 404)
    return jsonify(ok=True)


# --------------------------------------------------------------------------- employees

@app.get("/api/employees")
def list_employees():
    return jsonify(db.query(f"""
        SELECT e.employee_id, e.first_name, e.last_name, e.job_position,
               COUNT(DISTINCT o.order_id) AS orders_handled,
               COUNT(DISTINCT CASE WHEN o.order_status IN ('Pending', 'Preparing') THEN o.order_id END) AS open_orders,
               COALESCE(SUM(CASE WHEN o.order_status <> 'Cancelled' THEN {LINE_TOTAL} END), 0) AS sales
        FROM Employee e
        LEFT JOIN Orders o     ON o.employee_id = e.employee_id
        LEFT JOIN OrderItem oi ON oi.order_id   = o.order_id
        GROUP BY e.employee_id
        ORDER BY orders_handled DESC, e.employee_id
    """))


# --------------------------------------------------------------------------- reports (db/queries.sql)

# The read-only report queries from db/queries.sql. Q10 and Q11 read the
# v_order_totals view; here its definition is inlined so the reports work even
# if queries.sql has never been run.
V_ORDER_TOTALS = """(
    SELECT o.order_id, o.customer_id, o.order_status,
           SUM(oi.quantity * oi.unit_price) AS order_total
    FROM Orders o JOIN OrderItem oi ON oi.order_id = o.order_id
    GROUP BY o.order_id, o.customer_id, o.order_status
)"""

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
        FROM ranked WHERE rn = 1 ORDER BY customer_id"""),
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
    "q10": ("Order totals (v_order_totals view)", "view", f"""
        SELECT order_id, customer_id, order_status, order_total
        FROM {V_ORDER_TOTALS} v
        ORDER BY order_id"""),
    "q11": ("Top 5 customers by total spend", "uses view", f"""
        SELECT c.customer_id, c.first_name, c.last_name, SUM(v.order_total) AS total_spend
        FROM {V_ORDER_TOTALS} v
        JOIN Customer c ON c.customer_id = v.customer_id
        WHERE v.order_status <> 'Cancelled'
        GROUP BY c.customer_id, c.first_name, c.last_name
        ORDER BY total_spend DESC, c.customer_id
        LIMIT 5"""),
}


@app.get("/api/reports")
def list_reports():
    return jsonify([{"key": k, "title": t, "technique": tech} for k, (t, tech, _) in REPORTS.items()])


@app.get("/api/reports/<key>")
def run_report(key):
    if key not in REPORTS:
        raise ApiError("Unknown report.", 404)
    title, technique, sql = REPORTS[key]
    params = ()
    if "%s" in sql:
        params = (require_int(request.args.get("customer_id", 26), "Customer ID"),)
    rows = db.query(sql, params)
    return jsonify(title=title, technique=technique, sql=sql.strip(), rows=rows)


if __name__ == "__main__":
    app.run(debug=True)
