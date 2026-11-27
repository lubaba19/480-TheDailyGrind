# 480-TheDailyGrind

A MySQL database project for a coffee shop. It defines the shop's customers, employees, product catalog, orders, and order items, includes sample data, and demonstrates SQL queries for reporting and transactions.

## Requirements

- MySQL 8.0 or later
- A MySQL account with permission to create and use the `coffee_shop` database

## Project files

- `db/schema.sql` — creates the database and its tables, primary keys, foreign keys, and checks.
- `db/sample_data.sql` — inserts sample rows for the tables.
- `db/queries.sql` — runs example reports and demonstrates a view and transactions.
- `app/` — web front end: `app.py` (Flask server and all SQL), `db.py` (connection helper), `static/` (HTML, CSS, JavaScript), `requirements.txt`, and `.env.example`. See [Run the web app](#run-the-web-app).
- `diagrams/` — database design diagrams.
- `schema.pdf` — database schema reference.

## Set up and run

Run these scripts in order from the repository root.

1. Start the MySQL server. On a default Windows installation, its service is often named `MySQL80`; check that it is running in **Services**.
2. Open a terminal at the repository root and connect to MySQL:

   ```sh
   mysql -u root -p
   ```

   Enter your MySQL password when prompted. If `mysql` is not on your `PATH` on Windows, run the client using its full path, for example:

   ```powershell
   & "C:\Program Files\MySQL\MySQL Server 8.0\bin\mysql.exe" -u root -p
   ```

3. At the `mysql>` prompt, execute the schema and sample data scripts:

   ```sql
   SOURCE db/schema.sql;
   SOURCE db/sample_data.sql;
   ```

4. To run the example reports and transaction demonstrations:

   ```sql
   SOURCE db/queries.sql;
   ```

5. When finished, leave the MySQL client with:

   ```sql
   exit;
   ```

If you opened the MySQL client from a different directory, use the full path to each `.sql` file in the `SOURCE` commands.

## Run the web app

The `app/` folder is a web front end for the database, built with Flask and mysql-connector-python. It needs:

- Python 3.10 or later (`python --version`)
- MySQL 8.0 running, with the `mysql` client on your `PATH`
- Git

Every command below is run from the repository root, in PowerShell on Windows or a terminal on macOS/Linux. Where the two differ, both are shown.

### 1. Get the code

```sh
git clone https://github.com/lubaba19/480-TheDailyGrind.git
cd 480-TheDailyGrind
```

### 2. Load the database

This creates `coffee_shop` and fills it with the sample data. It deletes any existing `coffee_shop` database. Enter your MySQL password when prompted.

```sh
mysql -u root -p -e "SOURCE db/schema.sql; SOURCE db/sample_data.sql;"
```

### 3. Install the dependencies

Windows (PowerShell):

```powershell
python -m venv app\venv
app\venv\Scripts\python -m pip install -r app\requirements.txt
```

macOS / Linux:

```sh
python3 -m venv app/venv
app/venv/bin/python -m pip install -r app/requirements.txt
```

These commands call the virtual environment's Python directly, so you do not need to activate it.

### 4. Configure the database connection

Copy the example settings file:

Windows (PowerShell):

```powershell
Copy-Item app\.env.example app\.env
```

macOS / Linux:

```sh
cp app/.env.example app/.env
```

Open `app/.env` in an editor and put your MySQL password after `DB_PASSWORD=`. Change `DB_USER`, `DB_HOST`, or `DB_PORT` too if yours differ from the defaults (`root`, `127.0.0.1`, `3306`). `app/.env` is git-ignored, so your password is never committed. Do not put it in `app/.env.example`, which is committed.

### 5. Run the app

Windows (PowerShell):

```powershell
app\venv\Scripts\python app\app.py
```

macOS / Linux:

```sh
app/venv/bin/python app/app.py
```

Open <http://127.0.0.1:5000> in a browser. Stop the server with **Ctrl+C** in the terminal.

If a page shows "MySQL refused the login", the password in `app/.env` is wrong. If it shows "Cannot reach MySQL", start the MySQL80 service.

### Where the D5 features are

| Feature | Where to find it | What it does |
|---|---|---|
| 1. List page | **Customers** page (also **Orders**, **Menu**, **Employees**) | Reads the rows of `Customer` live from MySQL with their phone numbers and order totals. |
| 2. Search / filter | Search box on **Customers** (name or phone) and **Orders** (customer name or order #, plus status buttons) | Runs a parameterized query: `WHERE CONCAT(first_name, ' ', last_name) LIKE %s`. |
| 3. Report | **Reports** page, for example **Q2** (join + GROUP BY) or **Q8** (window function) | Runs the D4 queries from `db/queries.sql` and shows the result as a table. **Show SQL** displays the query that ran. |
| 4. Insert form | **New order** page | Inserts into `Orders` (foreign keys to `Customer` and `Employee`) and `OrderItem` (foreign keys to `Orders` and `Product`) in one transaction. Type a customer ID that does not exist, such as `999`, add an item, and click **Place order**: MySQL's foreign key error (`1452 ... a foreign key constraint fails`) is shown on the page and nothing is saved. |

All SQL is in `app/app.py`. Each statement is a fixed string, and user input is always passed separately as `%s` parameters. No ORM is used; `app/db.py` is a small helper that opens connections and runs those statements.

The app writes to the real database: placing, editing, or deleting orders, customers, and products changes `coffee_shop`. To start over, repeat step 2.

## Important notes

- **The schema script is destructive:** `db/schema.sql` runs `DROP DATABASE IF EXISTS coffee_shop` before recreating the database. Running it again deletes the existing `coffee_shop` database and its data.
- The sample data inserts 20 categories, 30 customers, 45 customer phone numbers, 20 employees, 40 products, 45 orders, and 115 order items.
- `db/queries.sql` runs its report queries, creates or replaces the `v_order_totals` view, changes order 3's employee and status, and creates then deletes a temporary order and its item. The order 3 change persists until the sample data is reloaded.
- The query examples use common MySQL 8 features, including common table expressions and window functions.

## Verify the sample data

After loading the schema and sample data, run these commands at the `mysql>` prompt:

```sql
USE coffee_shop;
SHOW TABLES;
SELECT COUNT(*) FROM Customer;
SELECT COUNT(*) FROM Orders;
```

The customer and order counts should be 30 and 45, respectively.
