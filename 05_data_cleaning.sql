USE blinkit_ops;

-- ==========================================================
-- 1. BASELINE SANITY CHECK (Volume & AOV)
-- ==========================================================
SELECT
    order_status,
    COUNT(*) AS total_orders,
    ROUND(AVG(order_value), 2) AS avg_order_value,
    ROUND(AVG(actual_delivery_mins), 2) AS avg_delivery_mins
FROM orders
GROUP BY order_status;


-- ==========================================================
-- 2. AUDIT TRAP A: Ghost Tickets Attached to Cancelled Orders
-- ==========================================================
SELECT
    o.order_status,
    c.issue_type,
    COUNT(*) AS bogus_ticket_count
FROM complaints c
JOIN orders o ON c.order_id = o.order_id
WHERE o.order_status = 'Cancelled'
GROUP BY o.order_status, c.issue_type;


-- ==========================================================
-- 3. AUDIT TRAP B: Double-Tap Duplicate Tickets (Within 2 Mins)
-- Interview Flex: Using LAG() + TIMESTAMPDIFF() to prove it's an app bug
-- ==========================================================
WITH ordered_tickets AS (
    SELECT
        ticket_id,
        order_id,
        issue_type,
        created_ts,
        LAG(created_ts) OVER (
            PARTITION BY order_id, issue_type
            ORDER BY created_ts, ticket_id
        ) AS prev_ticket_ts
    FROM complaints
)
SELECT
    COUNT(*) AS duplicate_ticket_count,
    MIN(TIMESTAMPDIFF(SECOND, prev_ticket_ts, created_ts)) AS min_gap_secs,
    MAX(TIMESTAMPDIFF(SECOND, prev_ticket_ts, created_ts)) AS max_gap_secs
FROM ordered_tickets
WHERE prev_ticket_ts IS NOT NULL
  AND TIMESTAMPDIFF(SECOND, prev_ticket_ts, created_ts) <= 120;


-- ==========================================================
-- 4. AUDIT TRAP C: Meaningful NULLs (Do NOT Blindly Drop!)
-- Proves NULL product_id = order-level issue; NULL resolved_ts = abandoned chat
-- ==========================================================
SELECT
    issue_type,
    COUNT(*) AS total_tickets,
    SUM(CASE WHEN product_id IS NULL THEN 1 ELSE 0 END) AS null_product_cnt,
    SUM(CASE WHEN resolved_ts IS NULL THEN 1 ELSE 0 END) AS unresolved_abandoned_cnt
FROM complaints
GROUP BY issue_type;


-- ==========================================================
-- 5. CREATE CLEAN VIEW FOR ALL DOWNSTREAM ANALYSIS
-- Removes Cancelled-order ghosts + deduplicates double-taps
-- ==========================================================
CREATE OR REPLACE VIEW vw_clean_complaints AS
WITH ranked_tickets AS (
    SELECT
        c.ticket_id,
        c.order_id,
        o.user_id,
        o.store_id,
        o.order_ts,
        o.order_value,
        o.promised_mins,
        o.actual_delivery_mins,
        c.product_id,
        c.issue_type,
        c.channel,
        c.created_ts,
        c.resolved_ts,
        c.resolution_type,
        c.refund_amount,
        c.photo_uploaded,
        ROUND(TIMESTAMPDIFF(SECOND, c.created_ts, c.resolved_ts) / 60.0, 2) AS resolution_mins,
        CASE
            WHEN c.resolution_type IN ('Rejected', 'Abandoned', 'Manual Refund') THEN 1
            ELSE 0
        END AS hit_support_friction,
        ROW_NUMBER() OVER (
            PARTITION BY c.order_id, c.issue_type
            ORDER BY c.created_ts, c.ticket_id
        ) AS rn
    FROM complaints c
    INNER JOIN orders o
        ON c.order_id = o.order_id
    WHERE o.order_status = 'Delivered'
)
SELECT
    ticket_id,
    order_id,
    user_id,
    store_id,
    order_ts,
    order_value,
    promised_mins,
    actual_delivery_mins,
    product_id,
    issue_type,
    channel,
    created_ts,
    resolved_ts,
    resolution_type,
    refund_amount,
    photo_uploaded,
    resolution_mins,
    hit_support_friction
FROM ranked_tickets
WHERE rn = 1;


-- ==========================================================
-- 6. VERIFY BEFORE vs. AFTER CLEANING
-- ==========================================================
SELECT
    (SELECT COUNT(*) FROM complaints) AS raw_tickets,
    (SELECT COUNT(*) FROM vw_clean_complaints) AS clean_tickets,
    (SELECT COUNT(*) FROM complaints) - (SELECT COUNT(*) FROM vw_clean_complaints) AS removed_dirty_rows;