# Blinkit Post-Order Trust, Defect & Refund Leakage Analysis

> **Core Question:** Which post-delivery defects actually destroy 30-day customer retention, where is Blinkit bleeding margin to avoidable dark-store failures vs. serial refund abuse, and what concrete product and Nugget AI policy changes fix both?

---

## 1. Executive Summary & Methodology

Quick-commerce operates on razor-thin per-order unit economics (~₹500+ AOV with single-digit rupee operating profit per order), meaning avoidable refunds and post-complaint customer churn directly erode store-level profitability.

Because internal quick-commerce refund logs are proprietary, this project uses a **two-layer hybrid methodology**:
1. **Voice of the Customer (Real Data):** Scraped **2,000 recent 1-star and 2-star Blinkit reviews** from the Google Play Store using `google-play-scraper` and applied multi-label regex classification (including Hinglish and quick-commerce terms like *MDND* and *handling charge*) to map real customer pain points.
2. **Operational SQL Diagnostic Engine (MySQL 8):** Built a **6-table relational database** (`users`, `dark_stores`, `products`, `orders`, `order_items`, `complaints`) covering **26,032 delivered orders** (avg. delivery time **14.71 mins**, AOV **₹877.52**) across **8 Delhi-NCR dark stores** calibrated to the real Play Store complaint distribution, intentionally injecting realistic dirty-data edge cases to test SQL hygiene.

---

## 2. Layer 1: Voice of the Customer (2,000 Real Play Store Reviews)

| Complaint Theme | Tagged Reviews | % of Tagged Reviews | Avg. Thumbs Up | Weighted Impact |
| :--- | :---: | :---: | :---: | :---: |
| Late / Cancel / Rider Issues | 417 | 39.8% | 0.64 | 682 |
| Refund & Support Friction | 324 | 30.9% | 0.83 | 594 |
| App UX & Checkout Bugs | 303 | 28.9% | 0.98 | 601 |
| Payment, Fees & Pricing | 237 | 22.6% | 0.73 | 409 |
| Damaged / Tampered Items | 103 | 9.8% | 0.53 | 158 |
| Missing / Wrong Item (MDND) | 76 | 7.3% | 0.53 | 116 |
| Stale / Expired Quality | 73 | 7.0% | **1.04** | 149 |

* **Volume vs. Outrage Divergence:** While delivery delays lead raw review count (`39.8%`), **Stale / Expired Quality**—the smallest bucket at `7.0%`—carries the **highest upvote severity (`1.04` avg. thumbs up)**, over 60% higher than late delivery reviews.
* **Keyword Audit Rigour:** Generic keywords (`app`, `time`) slightly inflate broad buckets like UX bugs and late delivery; weighting by community upvotes surfaces high-trust-impact failures that raw frequency hides.

---

## 3. Layer 2: Database Design & Data Hygiene (`05_data_cleaning.sql`)

All 6 tables were loaded into **MySQL 8** with enforced Primary Keys, Foreign Keys, and composite indexes (`(user_id, order_ts)`, `store_id`, `order_id`). Rather than destructively deleting raw logs, a clean analytical view (`vw_clean_complaints`) was built on top of `complaints`:

* **Removed 114 dirty rows (`3.2%` of 3,568 raw tickets → 3,454 clean tickets):**
  * **Ghost tickets on cancelled orders:** Filtered out auto-generated late-delivery tickets tied to `order_status = 'Cancelled'`.
  * **Double-tap duplicate tickets:** Verified submission gaps of `25–90 seconds` using `LAG()` + `TIMESTAMPDIFF()` before deduplicating via `ROW_NUMBER() OVER (PARTITION BY order_id, issue_type ORDER BY created_ts)`.
* **Preserved meaningful `NULL`s:** Kept `product_id IS NULL` (valid order-level complaints like delays/fees) and `resolved_ts IS NULL` (abandoned support chats) to avoid understating customer drop-offs.

---

## 4. Key SQL Findings (`06_deep_dive_analysis.sql`)

### Finding 1: Two Dark Stores Drive 46.4% of Total Refund Burn
Using `LEFT JOIN` denominator protection, `DENSE_RANK()`, and cumulative Pareto window functions (`SUM() OVER()`):

| Dark Store | Zone | Delivered Orders | Complaints / 1k | In-Store Ops Share | Refund Burn (₹) | Refund % of GMV |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **DLF Phase 3 Hub** | Gurgaon | 4,030 | **196.3** | 32.7% | ₹55,363 | **1.56%** |
| **Saket Express Hub** | South Delhi | 4,127 | **199.2** | 31.5% | ₹54,113 | **1.50%** |
| *Other 6 Hubs (Range)* | *Delhi-NCR* | *2,455 – 3,183* | *89.0 – 114.6* | *25.2% – 32.4%* | *₹17,347 – ₹23,620* | *0.70% – 0.86%* |

* **Takeaway:** Just **2 of 8 dark stores** (`Saket Express Hub` & `DLF Phase 3 Hub`) generate **₹1,09,476** out of **₹2,36,043** in total refund burn (**46.4%**) and experience nearly **2x** the defect rate per 1,000 orders of healthy hubs.

### Finding 2: Support Friction—Not Packing Errors—Kills 30-Day Retention
Computed using `LEAD(order_ts)` across full user timelines before applying a right-censoring cutoff (`order_ts < '2026-10-01'`) so late-October orders are never falsely flagged as churned:

| Customer Experience | Smooth Resolution (30d Retention) | Support Friction (30d Retention) | Retention Drop |
| :--- | :---: | :---: | :---: |
| **Clean Order (Baseline)** | **90.1%** | — | — |
| **Missing / Wrong Item** | 82.5% | **46.5%** | **-36.0 pp** |
| **Damaged / Tampered** | 74.8% | **37.1%** | **-37.7 pp** |
| **Fee / Billing Dispute** | 86.3% | 69.1% | -17.2 pp |
| **Late / Rider Delay** | **80.1%** | **79.7%** | **-0.4 pp** |
| **Stale / Expired Quality** | **52.0%** | **29.9%** | **-22.1 pp** |

* **Three Sharp Product Insights:**
  1. **Fix resolution friction on Missing/Damaged items first:** Smooth resolution keeps retention close to baseline (`74.8%–82.5%`), whereas bot loops/rejections collapse retention by **36–38 percentage points**.
  2. **Stop burning apology coupons on minor delays:** Late-delivery retention is virtually identical whether compensated smoothly (`80.1%`) or not (`79.7%`).
  3. **You cannot refund your way out of stale food:** Even with an instant refund, `Stale / Expired Quality` crashes 30-day retention to **52.0%** (matching its `#1` Play Store upvote severity).

### Finding 3: 4.29% of Users Drive 28.5% of Total Refund Leakage
Flagged accounts with `>= 5` delivered orders and either a `>= 30%` refund claim rate or `>= 12%` refund-to-GMV ratio:

| Risk Segment | Users | % of Users | Total Refund Burn (₹) | % of Total Burn | Avg. Claim Rate | No-Photo Item Claims |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Normal Customer | 4,772 | 95.71% | ₹1,68,671 | 71.5% | 10.9% | 272 |
| **High-Risk Serial Claimant** | **214** | **4.29%** | **₹67,372** | **28.5%** | **40.6%** | **182** |

* **Takeaway:** **214 serial claimants** (`4.29%` of users) drive **28.5%** of all refund burn (`₹67,372`) and **40.1%** (`182 / 454`) of all no-photo item claims. Blanket tightening of refund rules punishes the honest `95.7%`; trust-tiered routing solves both churn and abuse.

### Additional SQL Techniques Demonstrated
* **Exact P50 & P90 Resolution Latency in MySQL 8** without `PERCENTILE_CONT()` using `ROW_NUMBER()` + `CEIL(0.90 * COUNT(*) OVER())`.
* **Zero Fan-Out SKU Defect Analysis** pre-aggregating `order_items` and `vw_clean_complaints` in separate CTEs before joining on `product_id`.

---

## 5. Product & Ops Revisions Recommended for Blinkit

| # | Proposed Revision | Problem Solved (SQL Evidence) | Guardrail Metric |
| :--- | :--- | :--- | :--- |
| **1** | **Trust-Tiered Auto-Resolution in Nugget AI + Unit-Level Partial Refunds** | Auto-approve instant refunds (`<60s`, zero photo friction) for low-risk users (`95.7%`) on missing/damaged items to protect the **36–38 pp retention gap**, while routing the **4.29% serial claimants** to mandatory photo verification + manual review. Add a unit slider (*"1 of 4 damaged"*) to stop full-pack margin bleed. | Refund burn as `% of GMV` & CSAT on flagged tickets |
| **2** | **Hard Dark-Store Expiry Scanner Block + "Freshness Badge"** | Because instant refunds still leave stale-item retention at **52.0%**, block picker handhelds from scanning perishable/dairy batches within 24 hours of expiry—specifically targeting high-strain hubs (`Saket Express` & `DLF Phase 3`). | Dark-store inventory wastage / write-off `%` (offset via short-expiry clearance shelf) |
| **3** | **Reallocate Minor-Delay Coupons → Missing/Damaged Instant Recovery** | Delay compensation shows a **0.4 pp** retention lift (`80.1% vs. 79.7%`). Replace automatic small-delay coupons with honest live ETA updates and shift that budget into instant recovery for missing/damaged items. | In-transit order cancellation rate after ETA updates |
| **4** | **Tamper-Evident Bag Seal ID + Live Refund UTR Tracker** | Display a bag seal code on the tracking screen to separate in-store picker misses from transit tampering, and add a live bank UTR progress bar (`Initiated → Bank Ref → Credited`) to cut repeat support tickets. | P90 Order-to-Pack time (`<45s` added) & 7-day Repeat Ticket Rate |

---

## 6. Repository Structure

```text
├── 01_scrape_reviews.py          # Google Play Store scraper (2,000 1★ & 2★ Blinkit reviews)
├── 01_tag_reviews.py             # Multi-label complaint taxonomy & upvote severity scoring
├── 02_generate_blinkit_db.py     # Calibrated 6-table quick-commerce dataset generator
├── 02b_load_to_mysql.py          # Automated DDL + Foreign Key + Index loader for MySQL 8
├── 03_data_cleaning.sql          # Dirty-data audits (LAG/TIMESTAMPDIFF) + vw_clean_complaints
├── 04_deep_dive_analysis.sql     # 5 MySQL investigations (Pareto, Retention, P90, Fraud, SKUs)
├── blinkit_complaint_summary.csv # Anonymized Play Store complaint breakdown
└── dashboard_data/               # SQL-exported summary tables ready for BI visualization
