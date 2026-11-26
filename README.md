# 480-TheDailyGrind

A MySQL database project for a coffee shop. It defines the shop's customers, employees, product catalog, orders, and order items, includes sample data, and demonstrates SQL queries for reporting and transactions.

## Requirements

- MySQL 8.0 or later
- A MySQL account with permission to create and use the `coffee_shop` database

## Project files

- `db/schema.sql` — creates the database and its tables, primary keys, foreign keys, and checks.
- `db/sample_data.sql` — inserts sample rows for the tables.
- `db/queries.sql` — runs example reports and demonstrates a view and transactions.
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
