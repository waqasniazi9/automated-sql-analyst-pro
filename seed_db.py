"""
seed_db.py
----------
Realistic mock sales database for the Automated SQL Analyst (Pro).

Adds richer, more realistic patterns than a toy dataset:
- Seasonal demand curves (Q4 spikes, summer dips)
- Growth trend over the last 12 months (~3% MoM)
- Churn: some customers stop buying after month N
- Discounts biased toward Enterprise segment
- Sales-rep table so joins can go 3+ tables deep

Schema:
    regions(id, name, country)
    products(id, name, category, unit_price)
    sales_reps(id, name, region_id)
    customers(id, name, region_id, segment, signup_date, churn_date)
    sales(id, customer_id, product_id, sales_rep_id,
          quantity, unit_price, discount_pct, total, sale_date)

Usage:
    python seed_db.py
    python seed_db.py --months 24 --customers 250
"""

from __future__ import annotations

import argparse
import math
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import List, Tuple

RNG_SEED = 42

REGIONS: List[Tuple[str, str]] = [
    ("North America", "USA"),
    ("EMEA", "Germany"),
    ("EMEA", "UK"),
    ("APAC", "Singapore"),
    ("APAC", "Pakistan"),
    ("LATAM", "Brazil"),
]

PRODUCTS: List[Tuple[str, str, float]] = [
    ("Basic Plan",         "Subscription", 29.00),
    ("Pro Plan",           "Subscription", 99.00),
    ("Enterprise Plan",    "Subscription", 499.00),
    ("Onboarding Package", "Service",      750.00),
    ("Training Workshop",  "Service",      1200.00),
    ("Consulting Hour",    "Service",      180.00),
    ("Analytics Add-on",   "Add-on",       49.00),
    ("Priority Support",   "Add-on",       79.00),
    ("API Access",         "Add-on",       149.00),
    ("Custom Integration", "Service",      2500.00),
]

CUSTOMER_SEGMENTS = ["SMB", "Mid-Market", "Enterprise"]

FIRST_NAMES = [
    "Aisha", "Ahmed", "Sara", "Bilal", "Zainab", "Omar", "Fatima", "Hassan",
    "Emma", "Liam", "Olivia", "Noah", "Sophia", "James", "Isabella",
    "Lucas", "Mia", "Ethan", "Amelia", "Mason", "Yuki", "Kenji", "Wei", "Ling",
    "Carlos", "Ana", "Pedro", "Sofia", "Anders", "Ingrid",
]
LAST_NAMES = [
    "Niazi", "Khan", "Ali", "Ahmad", "Malik", "Sheikh", "Chaudhry",
    "Smith", "Johnson", "Brown", "Garcia", "Miller", "Davis", "Rossi", "Muller",
    "Tanaka", "Yamada", "Chen", "Wang", "Silva", "Oliveira", "Andersen", "Lindqvist",
]


def build_schema(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()
    cur.executescript(
        """
        DROP TABLE IF EXISTS sales;
        DROP TABLE IF EXISTS customers;
        DROP TABLE IF EXISTS sales_reps;
        DROP TABLE IF EXISTS products;
        DROP TABLE IF EXISTS regions;

        CREATE TABLE regions (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            name    TEXT NOT NULL,
            country TEXT NOT NULL
        );

        CREATE TABLE products (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            name       TEXT NOT NULL,
            category   TEXT NOT NULL,
            unit_price REAL NOT NULL
        );

        CREATE TABLE sales_reps (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            name      TEXT NOT NULL,
            region_id INTEGER NOT NULL,
            FOREIGN KEY (region_id) REFERENCES regions(id)
        );

        CREATE TABLE customers (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT NOT NULL,
            region_id   INTEGER NOT NULL,
            segment     TEXT NOT NULL,
            signup_date TEXT NOT NULL,
            churn_date  TEXT,
            FOREIGN KEY (region_id) REFERENCES regions(id)
        );

        CREATE TABLE sales (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id   INTEGER NOT NULL,
            product_id    INTEGER NOT NULL,
            sales_rep_id  INTEGER NOT NULL,
            quantity      INTEGER NOT NULL,
            unit_price    REAL NOT NULL,
            discount_pct  REAL NOT NULL,
            total         REAL NOT NULL,
            sale_date     TEXT NOT NULL,
            FOREIGN KEY (customer_id)  REFERENCES customers(id),
            FOREIGN KEY (product_id)   REFERENCES products(id),
            FOREIGN KEY (sales_rep_id) REFERENCES sales_reps(id)
        );

        CREATE INDEX idx_sales_date        ON sales(sale_date);
        CREATE INDEX idx_sales_customer    ON sales(customer_id);
        CREATE INDEX idx_sales_product     ON sales(product_id);
        CREATE INDEX idx_sales_rep         ON sales(sales_rep_id);
        CREATE INDEX idx_customers_region  ON customers(region_id);
        CREATE INDEX idx_customers_segment ON customers(segment);
        """
    )
    conn.commit()


def seed_reference(conn: sqlite3.Connection) -> Tuple[List[int], List[int], List[int]]:
    rng = random.Random(RNG_SEED)
    cur = conn.cursor()
    cur.executemany(
        "INSERT INTO regions (name, country) VALUES (?, ?)", REGIONS)
    cur.executemany(
        "INSERT INTO products (name, category, unit_price) VALUES (?, ?, ?)",
        PRODUCTS,
    )
    conn.commit()

    region_ids = [r[0]
                  for r in cur.execute("SELECT id FROM regions").fetchall()]
    product_ids = [r[0]
                   for r in cur.execute("SELECT id FROM products").fetchall()]

    # 2 sales reps per region
    reps = []
    for rid in region_ids:
        for _ in range(2):
            reps.append(
                (f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}", rid))
    cur.executemany(
        "INSERT INTO sales_reps (name, region_id) VALUES (?, ?)", reps)
    conn.commit()
    rep_ids = [r[0]
               for r in cur.execute("SELECT id FROM sales_reps").fetchall()]

    return region_ids, product_ids, rep_ids


def seed_customers(conn, region_ids, n_customers):
    rng = random.Random(RNG_SEED)
    today = date.today()
    rows = []
    for _ in range(n_customers):
        name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
        region = rng.choice(region_ids)
        segment = rng.choices(CUSTOMER_SEGMENTS, weights=[0.6, 0.3, 0.1])[0]
        signup = today - timedelta(days=rng.randint(30, 900))
        # 15% of customers churn
        churn = None
        if rng.random() < 0.15:
            churn_days = rng.randint(60, 400)
            churn_date = signup + timedelta(days=churn_days)
            if churn_date < today:
                churn = churn_date.isoformat()
        rows.append((name, region, segment, signup.isoformat(), churn))
    conn.executemany(
        "INSERT INTO customers (name, region_id, segment, signup_date, churn_date) "
        "VALUES (?, ?, ?, ?, ?)",
        rows,
    )
    conn.commit()
    return [r[0] for r in conn.execute("SELECT id FROM customers").fetchall()]


def _seasonality(month_index: int) -> float:
    """Q4 spike, summer dip. month_index=0 for latest month."""
    # Sinusoidal + Q4 boost
    base = 1.0 + 0.15 * math.sin((month_index / 12.0) * 2 * math.pi)
    if month_index in (2, 3):  # ~Q4 boost when offset from 'today'
        base += 0.35
    return base


def seed_sales(conn, customer_ids, product_ids, rep_ids, months, sales_per_month):
    rng = random.Random(RNG_SEED + 1)
    prod_prices = dict(conn.execute(
        "SELECT id, unit_price FROM products").fetchall())
    cust_meta = {
        cid: (region, segment, signup_date, churn_date)
        for cid, region, segment, signup_date, churn_date
        in conn.execute(
            "SELECT id, region_id, segment, signup_date, churn_date FROM customers"
        ).fetchall()
    }
    rep_by_region: dict[int, list[int]] = {}
    for rid, region in conn.execute("SELECT id, region_id FROM sales_reps").fetchall():
        rep_by_region.setdefault(region, []).append(rid)

    today = date.today()
    rows = []
    for m in range(months):
        month_start = today.replace(day=1) - timedelta(days=m * 30)
        # Growth trend: 3% MoM growth going forward in time
        growth = 1.0 + (months - m) * 0.03
        # Seasonal factor
        season = _seasonality(m)
        target = int(sales_per_month * growth * season)

        for _ in range(target):
            cid = rng.choice(customer_ids)
            region, segment, signup, churn = cust_meta[cid]
            # Skip if customer isn't active yet or has churned
            signup_d = date.fromisoformat(signup)
            if month_start < signup_d:
                continue
            if churn and month_start > date.fromisoformat(churn):
                continue

            pid = rng.choice(product_ids)
            unit_price = prod_prices[pid]
            qty = rng.choices([1, 2, 3, 5, 10], weights=[
                              0.6, 0.2, 0.1, 0.06, 0.04])[0]

            # Enterprise gets bigger discounts more often
            if segment == "Enterprise":
                discount = rng.choices([0, 10, 15, 20, 25], weights=[
                                       0.3, 0.25, 0.25, 0.15, 0.05])[0]
            elif segment == "Mid-Market":
                discount = rng.choices([0, 5, 10, 15], weights=[
                                       0.5, 0.3, 0.15, 0.05])[0]
            else:
                discount = rng.choices([0, 5, 10], weights=[0.7, 0.2, 0.1])[0]

            total = round(qty * unit_price * (1 - discount / 100.0), 2)
            rep = rng.choice(rep_by_region.get(region, [1]))
            sale_date = month_start + timedelta(days=rng.randint(0, 27))

            rows.append(
                (cid, pid, rep, qty, unit_price, float(
                    discount), total, sale_date.isoformat())
            )

    conn.executemany(
        """
        INSERT INTO sales (customer_id, product_id, sales_rep_id, quantity,
                           unit_price, discount_pct, total, sale_date)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )
    conn.commit()
    return len(rows)


def summary(conn):
    print("\n--- Database summary ---")
    for tbl in ["regions", "products", "sales_reps", "customers", "sales"]:
        n = conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
        print(f"  {tbl:12}: {n:,} rows")
    total = conn.execute(
        "SELECT ROUND(SUM(total), 2) FROM sales").fetchone()[0]
    first = conn.execute("SELECT MIN(sale_date) FROM sales").fetchone()[0]
    last = conn.execute("SELECT MAX(sale_date) FROM sales").fetchone()[0]
    churned = conn.execute(
        "SELECT COUNT(*) FROM customers WHERE churn_date IS NOT NULL"
    ).fetchone()[0]
    print(f"  total revenue: ${total:,.2f}")
    print(f"  date range   : {first} → {last}")
    print(f"  churned cust : {churned}")


def seed(db_path: str = "sales.db", customers: int = 200,
         months: int = 12, sales_per_month: int = 350,
         verbose: bool = False) -> int:
    """Programmatic entry point — called by dashboard.py on cloud cold-start."""
    path = Path(db_path)
    if path.exists():
        path.unlink()
    conn = sqlite3.connect(path)
    try:
        build_schema(conn)
        region_ids, product_ids, rep_ids = seed_reference(conn)
        customer_ids = seed_customers(conn, region_ids, customers)
        n = seed_sales(conn, customer_ids, product_ids, rep_ids,
                       months, sales_per_month)
        if verbose:
            summary(conn)
            print(f"\nSeeded {n:,} sales into {path.resolve()}")
        return n
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="sales.db")
    parser.add_argument("--customers", type=int, default=200)
    parser.add_argument("--months", type=int, default=12)
    parser.add_argument("--sales-per-month", type=int, default=350)
    args = parser.parse_args()
    seed(args.db, args.customers, args.months, args.sales_per_month,
         verbose=True)


if __name__ == "__main__":
    main()
