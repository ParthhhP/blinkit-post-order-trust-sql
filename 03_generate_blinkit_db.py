import os
from urllib.parse import quote_plus
import numpy as np
import pandas as pd
from sqlalchemy import create_engine, text

# ==================================================================
# CONFIG — PUT YOUR MYSQL PASSWORD HERE
# ==================================================================
MYSQL_USER = "root"
MYSQL_PASS = "Chikkinonu1"
MYSQL_HOST = "localhost"
MYSQL_PORT = 3306
MYSQL_DB   = "blinkit_ops"

rng = np.random.default_rng(42)
OUT_DIR = "blinkit_data"
os.makedirs(OUT_DIR, exist_ok=True)

# ------------------------------------------------------------------
# 1. DARK STORES (8 Delhi-NCR Dark Stores; 2 have severe ops strain)
# ------------------------------------------------------------------
dark_stores = pd.DataFrame([
    ("DS_DEL_01", "Hauz Khas Hub",       "South Delhi", 3800, 1450, False),
    ("DS_DEL_04", "Saket Express Hub",   "South Delhi", 2900, 1950, True),
    ("DS_GGN_01", "Cyber City Hub",      "Gurgaon",     4200, 1600, False),
    ("DS_GGN_02", "DLF Phase 3 Hub",     "Gurgaon",     3000, 2100, True),
    ("DS_NOI_01", "Sector 62 Hub",       "Noida",       3600, 1300, False),
    ("DS_NOI_02", "Sector 18 Hub",       "Noida",       3400, 1250, False),
    ("DS_WDE_01", "Rajouri Garden Hub",  "West Delhi",  3500, 1400, False),
    ("DS_EDE_01", "Indirapuram Hub",     "East NCR",    3300, 1350, False),
], columns=["store_id", "store_name", "city_zone", "store_size_sqft", "avg_daily_orders", "_is_strained"])

zone_to_stores = dark_stores.groupby("city_zone")["store_id"].apply(list).to_dict()
strained_stores = set(dark_stores.loc[dark_stores["_is_strained"], "store_id"])

# ------------------------------------------------------------------
# 2. PRODUCTS (30 Realistic Blinkit SKUs)
# ------------------------------------------------------------------
product_rows = [
    ("P001", "Amul Taaza Toned Milk 1L",        "Dairy & Eggs",      56,  1, 0),
    ("P002", "Farm Fresh White Eggs (12 pcs)",  "Dairy & Eggs",      105, 1, 1),
    ("P003", "Mother Dairy Classic Curd 400g",  "Dairy & Eggs",      40,  1, 1),
    ("P004", "Amul Salted Butter 500g",         "Dairy & Eggs",      285, 1, 0),
    ("P005", "Harvest Gold Brown Bread",        "Dairy & Eggs",      55,  1, 0),
    ("P006", "Fresh Coriander Bunch 100g",      "Fresh Produce",     25,  1, 0),
    ("P007", "Hybrid Tomatoes 1kg",             "Fresh Produce",     68,  1, 1),
    ("P008", "Onion Red 1kg",                   "Fresh Produce",     52,  1, 0),
    ("P009", "Robusta Bananas (6 pcs)",         "Fresh Produce",     48,  1, 1),
    ("P010", "Baby Spinach Pack 200g",          "Fresh Produce",     45,  1, 0),
    ("P011", "Imported Hass Avocado (1 pc)",    "Fresh Produce",     149, 1, 1),
    ("P012", "Aashirvaad Shudh Atta 5kg",       "Staples & Snacks",  245, 0, 0),
    ("P013", "Fortune Sunlite Oil 1L",          "Staples & Snacks",  142, 0, 1),
    ("P014", "Tata Sampann Toor Dal 1kg",       "Staples & Snacks",  195, 0, 0),
    ("P015", "Lay's India's Magic Masala 90g",  "Staples & Snacks",  40,  0, 0),
    ("P016", "Maggi 2-Minute Noodles (8 Pack)", "Staples & Snacks",  112, 0, 0),
    ("P017", "Britannia Good Day Cashew 200g",  "Staples & Snacks",  45,  0, 0),
    ("P018", "Epigamia Greek Yogurt",           "Dairy & Eggs",      65,  1, 1),
    ("P019", "Coca-Cola Zero Sugar 750ml",      "Beverages",         45,  0, 0),
    ("P020", "Red Bull Energy Drink (4 Pack)",  "Beverages",         480, 0, 0),
    ("P021", "Sleepy Owl Cold Brew Pack",       "Beverages",         299, 0, 0),
    ("P022", "Nescafe Classic Jar 100g",        "Beverages",         385, 0, 1),
    ("P023", "Dettol Handwash Refill 750ml",    "Household & Care",  119, 0, 1),
    ("P024", "Surf Excel Matic Liquid 1L",      "Household & Care",  235, 0, 1),
    ("P025", "Nivea Soft Light Moisturizer",    "Household & Care",  260, 0, 0),
    ("P026", "Colgate MaxFresh Toothpaste",     "Household & Care",  125, 0, 0),
    ("P027", "boAt USB-C Fast Charging Cable",  "Electronics",       299, 0, 0),
    ("P028", "Portronics 20W Fast Adapter",     "Electronics",       599, 0, 1),
    ("P029", "Duracell AA Batteries (10 Pack)", "Electronics",       210, 0, 0),
    ("P030", "Mi 10000mAh Power Bank",          "Electronics",       1299,0, 1),
]
products = pd.DataFrame(
    product_rows,
    columns=["product_id", "sku_name", "category", "mrp", "is_perishable", "is_fragile"]
)
prod_ids = products["product_id"].values
prod_mrp = dict(zip(products["product_id"], products["mrp"]))
prod_perish = dict(zip(products["product_id"], products["is_perishable"]))
prod_fragile = dict(zip(products["product_id"], products["is_fragile"]))

# ------------------------------------------------------------------
# 3. USERS (5,000 Users; ~1.8% Serial Refund Abusers)
# ------------------------------------------------------------------
N_USERS = 5000
zones = ["South Delhi", "Gurgaon", "Noida", "West Delhi", "East NCR"]
zone_probs = [0.28, 0.28, 0.20, 0.12, 0.12]
tiers = ["New", "Regular", "High-LTV"]
tier_probs = [0.35, 0.45, 0.20]

signup_offsets = rng.integers(0, 320, size=N_USERS)
signup_dates = pd.Timestamp("2025-11-15") + pd.to_timedelta(signup_offsets, unit="D")
user_zones = rng.choice(zones, size=N_USERS, p=zone_probs)
user_tiers = rng.choice(tiers, size=N_USERS, p=tier_probs)
is_abuser = (rng.random(N_USERS) < 0.018) & (user_tiers != "New")

users = pd.DataFrame({
    "user_id": [f"U{i:05d}" for i in range(1, N_USERS + 1)],
    "signup_date": signup_dates.strftime("%Y-%m-%d"),
    "city_zone": user_zones,
    "user_tier": user_tiers,
    "_is_abuser": is_abuser,
})

# ------------------------------------------------------------------
# 4. ORDERS, ORDER_ITEMS & COMPLAINTS (Calibrated to Your Scraped CSV)
# ------------------------------------------------------------------
hour_weights = np.array([
    0.5, 0.3, 0.2, 0.2, 0.2, 0.4,
    1.5, 3.5, 6.0, 7.0, 6.0, 4.5,
    4.0, 4.0, 3.5, 3.5, 4.5, 6.0,
    8.0, 11.0, 11.5, 9.0, 3.5, 1.2
])
hour_weights = hour_weights / hour_weights.sum()

START_DATE = pd.Timestamp("2026-05-01")
END_DATE = pd.Timestamp("2026-10-31")

orders_list, items_list, complaints_list = [], [], []
order_seq = item_seq = ticket_seq = 1

print("Generating simulated Blinkit data...")

for row in users.itertuples(index=False):
    uid, sdate, uzone, utier, abuser = row
    store_choices = zone_to_stores[uzone]

    min_start = max(START_DATE, pd.Timestamp(sdate))
    max_first = pd.Timestamp("2026-09-20")
    if min_start > max_first:
        min_start = START_DATE
    days_span = max(1, (max_first - min_start).days)
    curr_dt = min_start + pd.Timedelta(days=int(rng.integers(0, days_span)))

    max_orders = {"New": 5, "Regular": 11, "High-LTV": 18}[utier]
    if abuser:
        max_orders = max(max_orders, 12)

    for ord_num in range(1, max_orders + 1):
        if curr_dt > END_DATE:
            break

        hour = int(rng.choice(np.arange(24), p=hour_weights))
        minute = int(rng.integers(0, 60))
        order_ts = curr_dt.normalize() + pd.Timedelta(hours=hour, minutes=minute)
        is_peak = 19 <= hour <= 22

        store_id = (store_choices[1] if rng.random() < 0.56 else store_choices[0]) if len(store_choices) == 2 else store_choices[0]
        strained = store_id in strained_stores

        promised_mins = int(rng.choice([10, 11, 12, 14, 15], p=[0.20, 0.25, 0.25, 0.15, 0.15]))
        cancelled = rng.random() < (0.065 if (strained and is_peak) else 0.042)
        order_status = "Cancelled" if cancelled else "Delivered"

        if cancelled:
            actual_mins = None
        else:
            delay_add = 0
            if is_peak:
                delay_add += int(rng.integers(2, 9))
            if strained:
                delay_add += int(rng.integers(1, 7))
            if rng.random() < 0.09:
                delay_add += int(rng.integers(8, 22))
            actual_mins = max(7, promised_mins - int(rng.integers(0, 4)) + delay_add)

        n_skus = int(rng.choice([2, 3, 4, 5], p=[0.25, 0.38, 0.25, 0.12]))
        chosen_skus = rng.choice(prod_ids, size=n_skus, replace=False)
        order_value = 0.0
        basket_items = []
        for pid in chosen_skus:
            qty = int(rng.choice([1, 2, 3], p=[0.74, 0.20, 0.06]))
            price = float(prod_mrp[pid])
            order_value += price * qty
            basket_items.append((pid, qty, price))

        fee_charged = 29.0 if order_value < 199 else 7.0
        order_value = round(order_value + fee_charged, 2)

        oid = f"ORD{order_seq:06d}"
        order_seq += 1

        orders_list.append((
            oid, uid, store_id, order_ts.strftime("%Y-%m-%d %H:%M:%S"),
            promised_mins, actual_mins, order_value, fee_charged, order_status
        ))
        for pid, qty, price in basket_items:
            items_list.append((f"OI{item_seq:07d}", oid, pid, qty, price))
            item_seq += 1

        churn_prob = 0.06

        if not cancelled:
            late_by = actual_mins - promised_mins
            base_p = 0.065 + (0.075 if strained else 0) + (0.035 if is_peak else 0) + (0.18 if late_by >= 8 else 0)
            if abuser:
                base_p = 0.44

            if rng.random() < min(base_p, 0.65):
                if abuser:
                    issue = rng.choice(
                        ["Missing / Wrong Item", "Damaged / Tampered", "Stale / Expired Quality", "Fee / Billing Dispute"],
                        p=[0.58, 0.22, 0.12, 0.08]
                    )
                elif late_by >= 8 and rng.random() < 0.72:
                    issue = "Late / Rider Delay"
                elif strained and is_peak and rng.random() < 0.55:
                    issue = rng.choice(
                        ["Missing / Wrong Item", "Damaged / Tampered", "Stale / Expired Quality"],
                        p=[0.42, 0.34, 0.24]
                    )
                else:
                    issue = rng.choice(
                        ["Late / Rider Delay", "Fee / Billing Dispute", "Damaged / Tampered", "Missing / Wrong Item", "Stale / Expired Quality"],
                        p=[0.45, 0.25, 0.12, 0.095, 0.085]
                    )

                if issue in ("Late / Rider Delay", "Fee / Billing Dispute"):
                    comp_pid = None
                    base_refund_target = fee_charged if issue == "Fee / Billing Dispute" else 50.0
                else:
                    if issue == "Stale / Expired Quality":
                        perish_in_cart = [b[0] for b in basket_items if prod_perish[b[0]] == 1]
                        comp_pid = perish_in_cart[0] if perish_in_cart else basket_items[0][0]
                    elif issue == "Damaged / Tampered":
                        frag_in_cart = [b[0] for b in basket_items if prod_fragile[b[0]] == 1]
                        comp_pid = frag_in_cart[0] if frag_in_cart else basket_items[0][0]
                    else:
                        comp_pid = basket_items[int(rng.integers(0, len(basket_items)))][0]
                    base_refund_target = float(prod_mrp[comp_pid])

                photo_uploaded = 0 if (abuser and rng.random() < 0.78) else (
                    0 if issue in ("Late / Rider Delay", "Fee / Billing Dispute") else int(rng.random() < 0.68)
                )

                hit_friction = rng.random() < (0.38 if (issue in ("Missing / Wrong Item", "Stale / Expired Quality")) else 0.28)
                if abuser and rng.random() < 0.72:
                    hit_friction = False

                created_ts = order_ts + pd.Timedelta(minutes=int(actual_mins + rng.integers(5, 180)))

                if hit_friction:
                    channel = rng.choice(["Nugget AI Bot", "Live Chat Escalation"], p=[0.62, 0.38])
                    res_type = rng.choice(["Rejected", "Abandoned", "Manual Refund"], p=[0.42, 0.28, 0.30])
                    if res_type == "Abandoned":
                        resolved_ts, refund_amt = None, 0.0
                    elif res_type == "Rejected":
                        resolved_ts = created_ts + pd.Timedelta(minutes=int(rng.integers(8, 35)))
                        refund_amt = 0.0
                    else:
                        resolved_ts = created_ts + pd.Timedelta(minutes=int(rng.integers(14, 48)))
                        refund_amt = round(base_refund_target, 2)
                else:
                    channel = rng.choice(["Nugget AI Bot", "Live Chat Escalation"], p=[0.85, 0.15])
                    if issue == "Late / Rider Delay":
                        res_type = rng.choice(["Coupon", "Instant Refund"], p=[0.75, 0.25])
                        refund_amt = 50.0 if res_type == "Coupon" else 30.0
                    else:
                        res_type = rng.choice(["Instant Refund", "Coupon"], p=[0.82, 0.18])
                        refund_amt = round(base_refund_target, 2)
                    resolved_ts = created_ts + pd.Timedelta(seconds=int(rng.integers(35, 140)))

                complaints_list.append((
                    f"TKT{ticket_seq:06d}", oid, comp_pid, issue, channel,
                    created_ts.strftime("%Y-%m-%d %H:%M:%S"),
                    resolved_ts.strftime("%Y-%m-%d %H:%M:%S") if resolved_ts is not None else None,
                    res_type, refund_amt, photo_uploaded
                ))
                ticket_seq += 1

                if abuser:
                    churn_prob = 0.02
                elif issue == "Stale / Expired Quality":
                    churn_prob = 0.68 if hit_friction else 0.48
                elif issue in ("Missing / Wrong Item", "Damaged / Tampered"):
                    churn_prob = 0.56 if hit_friction else 0.14
                    if ord_num <= 2:
                        churn_prob += 0.15
                elif issue == "Fee / Billing Dispute":
                    churn_prob = 0.28 if hit_friction else 0.11
                elif issue == "Late / Rider Delay":
                    churn_prob = 0.26 if late_by >= 15 else 0.10

        if rng.random() < min(churn_prob, 0.90):
            break

        gap_days = int(rng.integers(4, 15)) if utier == "High-LTV" else int(rng.integers(7, 22))
        curr_dt = curr_dt + pd.Timedelta(days=gap_days)

orders = pd.DataFrame(orders_list, columns=[
    "order_id", "user_id", "store_id", "order_ts",
    "promised_mins", "actual_delivery_mins", "order_value", "fee_charged", "order_status"
])
orders["actual_delivery_mins"] = orders["actual_delivery_mins"].astype("Int64")

order_items = pd.DataFrame(items_list, columns=[
    "order_item_id", "order_id", "product_id", "qty", "item_price"
])
complaints = pd.DataFrame(complaints_list, columns=[
    "ticket_id", "order_id", "product_id", "issue_type", "channel",
    "created_ts", "resolved_ts", "resolution_type", "refund_amount", "photo_uploaded"
])

# ------------------------------------------------------------------
# 5. INJECT 2 DIRTY-DATA TRAPS (For Your SQL Cleaning Script)
# ------------------------------------------------------------------
n_dupes = int(len(complaints) * 0.02)
dupes = complaints.sample(n=n_dupes, random_state=42).copy()
dupes["ticket_id"] = [f"TKT{ticket_seq + i:06d}" for i in range(n_dupes)]
ticket_seq += n_dupes
dupes["created_ts"] = (
    pd.to_datetime(dupes["created_ts"]) + pd.to_timedelta(rng.integers(25, 90, size=n_dupes), unit="s")
).dt.strftime("%Y-%m-%d %H:%M:%S")
complaints = pd.concat([complaints, dupes], ignore_index=True)

cancelled_sample = orders[orders["order_status"] == "Cancelled"].sample(n=45, random_state=42)
bogus_rows = []
for row in cancelled_sample.itertuples(index=False):
    c_ts = pd.Timestamp(row.order_ts) + pd.Timedelta(minutes=20)
    bogus_rows.append((
        f"TKT{ticket_seq:06d}", row.order_id, None, "Late / Rider Delay", "Nugget AI Bot",
        c_ts.strftime("%Y-%m-%d %H:%M:%S"), None, "Abandoned", 0.0, 0
    ))
    ticket_seq += 1
complaints = pd.concat([complaints, pd.DataFrame(bogus_rows, columns=complaints.columns)], ignore_index=True)

dark_stores_clean = dark_stores.drop(columns=["_is_strained"])
users_clean = users.drop(columns=["_is_abuser"])

# ------------------------------------------------------------------
# 6. SAVE CSV BACKUPS & LOAD DIRECTLY INTO MYSQL
# ------------------------------------------------------------------
tables = {
    "dark_stores": dark_stores_clean,
    "products": products,
    "users": users_clean,
    "orders": orders,
    "order_items": order_items,
    "complaints": complaints,
}
for name, df in tables.items():
    df.to_csv(os.path.join(OUT_DIR, f"{name}.csv"), index=False)

# Step A: Create database automatically if it doesn't exist
base_engine = create_engine(
    f"mysql+pymysql://{MYSQL_USER}:{quote_plus(MYSQL_PASS)}@{MYSQL_HOST}:{MYSQL_PORT}"
)
with base_engine.begin() as conn:
    conn.execute(text(f"CREATE DATABASE IF NOT EXISTS {MYSQL_DB};"))

# Step B: Connect to blinkit_ops and build schema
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
]