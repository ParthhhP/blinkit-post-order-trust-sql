USE blinkit_ops;

-- ============================================================================
-- INVESTIGATION 1: Dark-Store Defect Rate, Root-Cause Split & Refund Pareto
-- SQL Flex: LEFT JOIN denominator integrity, conditional aggregation,
--           DENSE_RANK(), and cumulative Pareto window SUM() OVER()
-- ============================================================================
WITH store_metrics AS (
    SELECT
        ds.store_id,
        ds.store_name,
        ds.city_zone,
        COUNT(DISTINCT o.order_id) AS delivered_orders,
        ROUND(SUM(o.order_value), 2) AS store_gmv,
        COUNT(c.ticket_id) AS total_complaints,
        SUM(CASE
            WHEN c.issue_type IN ('Missing / Wrong Item', 'Damaged / Tampered', 'Stale / Expired Quality')
            THEN 1 ELSE 0
        END) AS instore_ops_defects,
        SUM(CASE
            WHEN c.issue_type IN ('Late / Rider Delay', 'Fee / Billing Dispute')
            THEN 1 ELSE 0
        END) AS delivery_fee_issues,
        ROUND(SUM(COALESCE(c.refund_amount, 0)), 2) AS total_refund_burn
    FROM orders o
    INNER JOIN dark_stores ds
        ON o.store_id = ds.store_id
    LEFT JOIN vw_clean_complaints c
        ON o.order_id = c.order_id
    WHERE o.order_status = 'Delivered'
    GROUP BY ds.store_id, ds.store_name, ds.city_zone
)
SELECT
    DENSE_RANK() OVER (ORDER BY (total_complaints * 1000.0 / delivered_orders) DESC) AS defect_rank,
    store_id,
    store_name,
    city_zone,
    delivered_orders,
    total_complaints,
    ROUND(total_complaints * 1000.0 / delivered_orders, 1) AS complaints_per_1k,
    ROUND(instore_ops_defects * 100.0 / NULLIF(total_complaints, 0), 1) AS instore_defect_pct,
    total_refund_burn,
    ROUND(total_refund_burn * 100.0 / NULLIF(store_gmv, 0), 2) AS refund_pct_of_gmv,
    ROUND(
        SUM(total_refund_burn) OVER (ORDER BY total_refund_burn DESC) * 100.0
        / SUM(total_refund_burn) OVER (),
        1
    ) AS cumulative_refund_share_pct
FROM store_metrics
ORDER BY total_refund_burn DESC;


-- ============================================================================
-- INVESTIGATION 2: Post-Complaint 30-Day Retention Impact (Clean vs. Friction)
-- SQL Flex: LEAD() across user timelines + Right-Censoring Cutoff!
-- (We compute LEAD() across ALL delivered orders first, then filter to orders
--  before Oct 1 so every order has a full 30-day repeat window before Oct 31.)
-- ============================================================================
WITH user_order_sequence AS (
    SELECT
        o.order_id,
        o.user_id,
        o.order_ts,
        o.order_value,
        LEAD(o.order_ts) OVER (
            PARTITION BY o.user_id
            ORDER BY o.order_ts, o.order_id
        ) AS next_order_ts
    FROM orders o
    WHERE o.order_status = 'Delivered'
),
order_retention_flags AS (
    SELECT
        u.order_id,
        COALESCE(c.issue_type, 'No Complaint (Clean Order)') AS experience_bucket,
        CASE
            WHEN c.ticket_id IS NULL THEN 'Clean Baseline'
            WHEN c.hit_support_friction = 1 THEN 'Support Friction (Rejected/Abandoned/Slow)'
            ELSE 'Smooth Resolution (Instant/Coupon)'
        END AS resolution_experience,
        CASE
            WHEN u.next_order_ts IS NOT NULL
             AND TIMESTAMPDIFF(DAY, u.order_ts, u.next_order_ts) <= 30
            THEN 1 ELSE 0
        END AS retained_30d
    FROM user_order_sequence u
    LEFT JOIN vw_clean_complaints c
        ON u.order_id = c.order_id
    WHERE u.order_ts < '2026-10-01'   -- Prevents right-censoring bias
)
SELECT
    experience_bucket,
    resolution_experience,
    COUNT(*) AS orders_evaluated,
    SUM(retained_30d) AS retained_orders,
    ROUND(AVG(retained_30d) * 100.0, 1) AS retention_30d_pct
FROM order_retention_flags
GROUP BY experience_bucket, resolution_experience
ORDER BY
    CASE WHEN experience_bucket = 'No Complaint (Clean Order)' THEN 0 ELSE 1 END,
    experience_bucket,
    resolution_experience;


-- ============================================================================
-- INVESTIGATION 3: Resolution Speed (P50 vs. P90 in MySQL) & Channel Breakdown
-- SQL Flex: Computing true P50 & P90 percentiles in MySQL 8 without
--           PERCENTILE_CONT() using ROW_NUMBER() + COUNT() OVER()
-- ============================================================================
WITH ranked_latency AS (
    SELECT
        channel,
        resolution_type,
        resolution_mins,
        refund_amount,
        ROW_NUMBER() OVER (
            PARTITION BY channel, resolution_type
            ORDER BY resolution_mins
        ) AS rn,
        COUNT(*) OVER (
            PARTITION BY channel, resolution_type
        ) AS grp_cnt
    FROM vw_clean_complaints
    WHERE resolution_mins IS NOT NULL
)
SELECT
    channel,
    resolution_type,
    COUNT(*) AS resolved_tickets,
    ROUND(AVG(resolution_mins), 2) AS avg_mins,
    MAX(CASE WHEN rn = CEIL(0.50 * grp_cnt) THEN resolution_mins END) AS p50_median_mins,
    MAX(CASE WHEN rn = CEIL(0.90 * grp_cnt) THEN resolution_mins END) AS p90_tail_mins,
    ROUND(AVG(refund_amount), 2) AS avg_refund_rs
FROM ranked_latency
GROUP BY channel, resolution_type
ORDER BY channel, resolved_tickets DESC;


-- ============================================================================
-- INVESTIGATION 4: Serial Refund Abuse & Margin Leakage Audit
-- SQL Flex: User-level cohort rollups + behavioral risk flagging
-- ============================================================================
WITH user_audit AS (
    SELECT
        u.user_id,
        u.user_tier,
        u.city_zone,
        COUNT(DISTINCT o.order_id) AS delivered_orders,
        ROUND(SUM(o.order_value), 2) AS total_gmv,
        COUNT(c.ticket_id) AS total_tickets,
        SUM(CASE WHEN c.refund_amount > 0 THEN 1 ELSE 0 END) AS refunded_tickets,
        ROUND(SUM(COALESCE(c.refund_amount, 0)), 2) AS total_refund_rs,
        SUM(CASE
            WHEN c.issue_type IN ('Missing / Wrong Item', 'Damaged / Tampered', 'Stale / Expired Quality')
             AND c.photo_uploaded = 0
            THEN 1 ELSE 0
        END) AS no_photo_item_claims
    FROM users u
    INNER JOIN orders o
        ON u.user_id = o.user_id
    LEFT JOIN vw_clean_complaints c
        ON o.order_id = c.order_id
    WHERE o.order_status = 'Delivered'
    GROUP BY u.user_id, u.user_tier, u.city_zone
),
classified_users AS (
    SELECT
        *,
        ROUND(refunded_tickets * 100.0 / NULLIF(delivered_orders, 0), 1) AS refund_claim_rate_pct,
        ROUND(total_refund_rs * 100.0 / NULLIF(total_gmv, 0), 2) AS refund_pct_of_gmv,
        CASE
            WHEN delivered_orders >= 5
             AND (
                 (refunded_tickets * 1.0 / delivered_orders) >= 0.30
                 OR (total_refund_rs / NULLIF(total_gmv, 0)) >= 0.12
             )
            THEN 'High-Risk Serial Claimant'
            ELSE 'Normal Customer'
        END AS risk_segment
    FROM user_audit
)
SELECT
    risk_segment,
    COUNT(*) AS user_count,
    ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER (), 2) AS pct_of_users,
    SUM(delivered_orders) AS total_orders,
    SUM(refunded_tickets) AS total_refunded_tickets,
    ROUND(SUM(total_refund_rs), 2) AS segment_refund_burn_rs,
    ROUND(SUM(total_refund_rs) * 100.0 / SUM(SUM(total_refund_rs)) OVER (), 1) AS pct_of_total_refund_burn,
    ROUND(AVG(refund_claim_rate_pct), 1) AS avg_claim_rate_pct,
    SUM(no_photo_item_claims) AS total_no_photo_item_claims
FROM classified_users
GROUP BY risk_segment;


-- ============================================================================
-- INVESTIGATION 5A: Peak-Hour Operational Breakdown (When Defects Spike)
-- SQL Flex: Hour bucketing + SLA breach calculation
-- ============================================================================
SELECT
    CASE
        WHEN HOUR(o.order_ts) BETWEEN 6 AND 11  THEN '1. Morning (6AM-11AM)'
        WHEN HOUR(o.order_ts) BETWEEN 12 AND 16 THEN '2. Midday (12PM-4PM)'
        WHEN HOUR(o.order_ts) BETWEEN 17 AND 18 THEN '3. Pre-Peak (5PM-6PM)'
        WHEN HOUR(o.order_ts) BETWEEN 19 AND 22 THEN '4. Evening Rush (7PM-10PM)'
        ELSE '5. Late Night (11PM-5AM)'
    END AS time_window,
    COUNT(DISTINCT o.order_id) AS delivered_orders,
    ROUND(AVG(o.actual_delivery_mins - o.promised_mins), 2) AS avg_delay_mins,
    ROUND(AVG(CASE WHEN o.actual_delivery_mins > o.promised_mins THEN 1 ELSE 0 END) * 100.0, 1) AS sla_breach_pct,
    COUNT(c.ticket_id) AS total_complaints,
    ROUND(COUNT(c.ticket_id) * 1000.0 / COUNT(DISTINCT o.order_id), 1) AS complaints_per_1k
FROM orders o
LEFT JOIN vw_clean_complaints c
    ON o.order_id = c.order_id
WHERE o.order_status = 'Delivered'
GROUP BY time_window
ORDER BY time_window;


-- ============================================================================
-- INVESTIGATION 5B: Top 10 Defect-Prone SKUs (Separate Aggregations = Zero Fan-Out!)
-- SQL Flex: Pre-aggregating two child tables before joining to avoid double-counting
-- ============================================================================
WITH sku_sales AS (
    SELECT
        oi.product_id,
        COUNT(DISTINCT oi.order_id) AS orders_with_sku,
        SUM(oi.qty) AS total_units_sold
    FROM order_items oi
    INNER JOIN orders o ON oi.order_id = o.order_id
    WHERE o.order_status = 'Delivered'
    GROUP BY oi.product_id
),
sku_complaints AS (
    SELECT
        product_id,
        COUNT(*) AS sku_tickets,
        SUM(CASE WHEN issue_type = 'Stale / Expired Quality' THEN 1 ELSE 0 END) AS stale_tickets,
        SUM(CASE WHEN issue_type = 'Damaged / Tampered' THEN 1 ELSE 0 END) AS damaged_tickets,
        SUM(CASE WHEN issue_type = 'Missing / Wrong Item' THEN 1 ELSE 0 END) AS missing_tickets,
        ROUND(SUM(refund_amount), 2) AS sku_refund_burn
    FROM vw_clean_complaints
    WHERE product_id IS NOT NULL
    GROUP BY product_id
)
SELECT
    p.product_id,
    p.sku_name,
    p.category,
    p.is_perishable,
    p.is_fragile,
    s.orders_with_sku,
    COALESCE(c.sku_tickets, 0) AS sku_tickets,
    ROUND(COALESCE(c.sku_tickets, 0) * 1000.0 / NULLIF(s.orders_with_sku, 0), 1) AS defects_per_1k_orders,
    COALESCE(c.stale_tickets, 0) AS stale_cnt,
    COALESCE(c.damaged_tickets, 0) AS damaged_cnt,
    COALESCE(c.missing_tickets, 0) AS missing_cnt,
    COALESCE(c.sku_refund_burn, 0) AS sku_refund_burn
FROM products p
INNER JOIN sku_sales s ON p.product_id = s.product_id
LEFT JOIN sku_complaints c ON p.product_id = c.product_id
ORDER BY defects_per_1k_orders DESC
LIMIT 10;