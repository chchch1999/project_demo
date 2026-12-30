-- =====================================================================
-- 趨勢表和族群比較表（BigQuery）
-- 輸入：card.card_spend、card.card_anomalies（由 01 產生）
-- 產出：
--   card.dash_trend    每月趨勢（年齡層 × 消費類別，2014/01 起）
--   card.dash_segment  2025/10–2026/09 和前 12 個月的比較（規模、成長、平均每筆、偏好指數）
-- =====================================================================

-- 每月趨勢 ----------------------------------------------------------
CREATE OR REPLACE TABLE card.dash_trend AS
SELECT
  month_start,
  category,
  segment                                             AS age_group,
  segment_order                                       AS age_order,
  txn_count,
  amount,
  amount / 100000000                                  AS amount_100m,   -- 單位：億元
  -- 2021/02 起，餐飲和百貨的分類疑似改過，這兩類不能跨這個時間點比
  IF(month_start >= DATE '2021-02-01', '2021/02 以後', '2021/02 以前')  AS period
FROM card.card_spend
WHERE segment_type = 'age'
  AND is_main_category;                               -- 不含「其他」


-- 最近 12 個月 vs. 前 12 個月 --------------------------------------
CREATE OR REPLACE TABLE card.dash_segment AS
WITH params AS (
  SELECT DATE '2026-09-01' AS last_month              -- 分析期間的最後一個月，和 03_plot_charts.py 一致
),
yearly AS (
  SELECT
    segment_type, category, segment, segment_order,
    SUM(IF(month_start >  DATE_SUB(last_month, INTERVAL 12 MONTH), amount, 0))    AS amount_now,
    SUM(IF(month_start <= DATE_SUB(last_month, INTERVAL 12 MONTH), amount, 0))    AS amount_prev,
    SUM(IF(month_start >  DATE_SUB(last_month, INTERVAL 12 MONTH), txn_count, 0)) AS txn_now
  FROM card.card_spend
  CROSS JOIN params
  WHERE is_main_category
    AND month_start > DATE_SUB(last_month, INTERVAL 24 MONTH)
    AND month_start <= last_month
  GROUP BY segment_type, category, segment, segment_order
),
flagged AS (
  SELECT segment_type, category, segment, COUNT(*) AS anomaly_months
  FROM card.card_anomalies
  CROSS JOIN params
  WHERE month_start > DATE_SUB(last_month, INTERVAL 24 MONTH)
    AND month_start <= last_month
  GROUP BY segment_type, category, segment
)
SELECT
  IF(y.segment_type = 'age', '年齡', '年收入')          AS segment_type,
  y.category,
  y.segment,
  y.segment_order,
  y.amount_now / 100000000                            AS amount_100m,   -- 單位：億元
  y.amount_now / y.amount_prev - 1                    AS yoy_growth,    -- 0.1 = 成長 10%
  y.amount_now / y.txn_now                            AS avg_ticket,    -- 平均每筆，元
  -- 偏好指數：這個族群花在這一類的比例 ÷ 所有人花在這一類的比例 × 100
  -- 超過 100 = 比平均更偏向這一類
  100
    * (y.amount_now / SUM(y.amount_now) OVER (PARTITION BY y.segment_type, y.segment))
    / (SUM(y.amount_now) OVER (PARTITION BY y.segment_type, y.category)
       / SUM(y.amount_now) OVER (PARTITION BY y.segment_type)) AS preference_index,
  COALESCE(f.anomaly_months, 0)                       AS anomaly_months -- 24 個月內被標記異常的月數
FROM yearly AS y
LEFT JOIN flagged AS f
  ON  y.segment_type = f.segment_type
  AND y.category = f.category
  AND y.segment = f.segment;


-- 餐飲食品：各年齡層比較 --------------------------------------------
SELECT segment, ROUND(amount_100m) AS amount_100m, ROUND(yoy_growth * 100, 1) AS yoy_pct,
       ROUND(avg_ticket) AS avg_ticket, ROUND(preference_index) AS preference_index, anomaly_months
FROM card.dash_segment
WHERE segment_type = '年齡' AND category = '餐飲食品'
ORDER BY segment_order;
