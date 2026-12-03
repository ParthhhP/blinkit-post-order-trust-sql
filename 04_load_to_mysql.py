import os
from urllib.parse import quote_plus
import pandas as pd
from sqlalchemy import create_engine, text

MYSQL_USER = "root"
MYSQL_PASS = "Chikkinonu1"   # <-- Put your MySQL password here
MYSQL_HOST = "localhost"
MYSQL_PORT = 3306
MYSQL_DB   = "blinkit_ops"
DATA_DIR   = "blinkit_data"

# 1. Create database if it doesn't exist
base_engine = create_engine(
    f"mysql+pymysql://{MYSQL_USER}:{quote_plus(MYSQL_PASS)}@{MYSQL_HOST}:{MYSQL_PORT}"
)
with base_engine.begin() as conn:
    conn.execute(text(f"CREATE DATABASE IF NOT EXISTS {MYSQL_DB};"))

# 2. Connect to blinkit_ops and create the 6 tables
engine = create_engine(
    f"mysql+pymysql://{MYSQL_USER}:{quote_plus(MYSQL_PASS)}@{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DB}"
)

ddl_statements = [
    "SET FOREIGN_KEY_CHECKS = 0;",
    "DROP TABLE IF EXISTS complaints;",
    "DROP TABLE IF EXISTS order_items;",
    "DROP TABLE IF EXISTS orders;",
    "DROP TABLE IF EXISTS users;",
    "DROP TABLE IF EXISTS products;",
    "DROP TABLE IF EXISTS dark_stores;",
    "SET FOREIGN_KEY_CHECKS = 1;",

    """CREATE TABLE dark_stores (
        store_id VARCHAR(15) PRIMARY KEY,
        store_name VARCHAR(60),
        city_zone VARCHAR(30),
        store_size_sqft INT,
        avg_daily_orders INT
    );""",

    """CREATE TABLE products (
        product_id VARCHAR(10) PRIMARY KEY,
        sku_name VARCHAR(80),
        category VARCHAR(30),
        mrp DECIMAL(10,2),
        is_perishable TINYINT,
        is_fragile TINYINT
    );""",

    """CREATE TABLE users (
        user_id VARCHAR(15) PRIMARY KEY,
        signup_date DATE,
        city_zone VARCHAR(30),
        user_tier VARCHAR(20)
    );""",

    """CREATE TABLE orders (
        order_id VARCHAR(15) PRIMARY KEY,
        user_id VARCHAR(15),
        store_id VARCHAR(15),
        order_ts DATETIME,
        promised_mins INT,
        actual_delivery_mins INT,
        order_value DECIMAL(10,2),
        fee_charged DECIMAL(10,2),
        order_status VARCHAR(20),
        INDEX idx_orders_user (user_id, order_ts),
        INDEX idx_orders_store (store_id),
        FOREIGN KEY (user_id) REFERENCES users(user_id),
        FOREIGN KEY (store_id) REFERENCES dark_stores(store_id)
    );""",

    """CREATE TABLE order_items (
        order_item_id VARCHAR(15) PRIMARY KEY,
        order_id VARCHAR(15),
        product_id VARCHAR(10),
        qty INT,
        item_price DECIMAL(10,2),
        INDEX idx_items_order (order_id),
        FOREIGN KEY (order_id) REFERENCES orders(order_id),
        FOREIGN KEY (product_id) REFERENCES products(product_id)
    );""",

    """CREATE TABLE complaints (
        ticket_id VARCHAR(15) PRIMARY KEY,
        order_id VARCHAR(15),
        product_id VARCHAR(10),
        issue_type VARCHAR(40),
        channel VARCHAR(30),
        created_ts DATETIME,
        resolved_ts DATETIME,
        resolution_type VARCHAR(25),
        refund_amount DECIMAL(10,2),
        photo_uploaded TINYINT,
        INDEX idx_comp_order (order_id),
        INDEX idx_comp_issue (issue_type),
        FOREIGN KEY (order_id) REFERENCES orders(order_id),
        FOREIGN KEY (product_id) REFERENCES products(product_id)
    );"""
]

with engine.begin() as conn:
    for stmt in ddl_statements:
        conn.execute(text(stmt))

# 3. Load all 6 CSVs in parent-to-child order
for name in ["dark_stores", "products", "users", "orders", "order_items", "complaints"]:
    df = pd.read_csv(os.path.join(DATA_DIR, f"{name}.csv"))
    if name == "orders":
        df["actual_delivery_mins"] = df["actual_delivery_mins"].astype("Int64")
    df.to_sql(name, con=engine, if_exists="append", index=False, chunksize=5000, method="multi")
    print(f"Loaded {name:12s}: {len(df):,} rows")

print("\nAll 6 tables are now live in MySQL (blinkit_ops)!")