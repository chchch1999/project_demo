-- =====================================================================
-- 趨勢表和族群比較表（BigQuery）
-- 輸入：card.raw_age、card.raw_income
-- 產出：
--   card.dash_trend    每月趨勢（年齡層 × 消費類別，2014/01 起）
--   card.dash_segment  最近 12 個月的比較（規模、成長、平均每筆、偏好指數）
-- =====================================================================

-- 每月趨勢 ----------------------------------------------------------
CREATE OR REPLACE TABLE card.dash_trend AS
SELECT
  PARSE_DATE('%Y%m%d', CONCAT(ym, '01'))              AS month_start,
  CASE category
    WHEN '食' THEN '餐飲食品'
    WHEN '衣' THEN '服飾'
    WHEN '住' THEN '住宿居家'
    WHEN '行' THEN '交通'
    ELSE category
  END                                                 AS category,
  REPLACE(segment, '(含)', '')                        AS age_group,
  -- 排序用：未滿20歲排 0，其他取第一個數字
  IF(STARTS_WITH(segment, '未'), 0,
     CAST(REGEXP_EXTRACT(segment, r'[0-9]+') AS INT64)) AS age_order,
  CAST(txn_count AS INT64)                            AS txn_count,
  CAST(amount AS INT64)                               AS amount,
  CAST(amount AS INT64) / 100000000                   AS amount_100m,   -- 單位：億元
  -- 2021/02 起，餐飲和百貨的分類疑似改過，這兩類不能跨這個時間點比
  IF(ym >= '202102', '2021/02 以後', '2021/02 以前')  AS period
FROM card.raw_age
WHERE category != '其他';                              -- 每年 5–6 月暴增，不放進分析


-- 最近 12 個月 vs. 前 12 個月 --------------------------------------
CREATE OR REPLACE TABLE card.dash_segment AS
WITH spend AS (
  SELECT '年齡' AS segment_type, * FROM card.raw_age
  UNION ALL
  SELECT '年收入' AS segment_type, * FROM card.raw_income
),
typed AS (
  SELECT
    segment_type,
    PARSE_DATE('%Y%m%d', CONCAT(ym, '01'))            AS month_start,
    CASE category
      WHEN '食' THEN '餐飲食品'
      WHEN '衣' THEN '服飾'
      WHEN '住' THEN '住宿居家'
      WHEN '行' THEN '交通'
      ELSE category
    END                                               AS category,
    REPLACE(segment, '(含)', '')                      AS segment,
    IF(STARTS_WITH(segment, '未'), 0,
       CAST(REGEXP_EXTRACT(segment, r'[0-9]+') AS INT64)) AS segment_order,
    CAST(txn_count AS INT64)                          AS txn_count,
    CAST(amount AS INT64)                             AS amount
  FROM spend
  WHERE category != '其他'
),
latest AS (
  SELECT MAX(month_start) AS last_month FROM typed
),
yearly AS (
  SELECT
    segment_type, category, segment, segment_order,
    SUM(IF(month_start >  DATE_SUB(last_month, INTERVAL 12 MONTH), amount, 0))    AS amount_now,
    SUM(IF(month_start <= DATE_SUB(last_month, INTERVAL 12 MONTH), amount, 0))    AS amount_prev,
    SUM(IF(month_start >  DATE_SUB(last_month, INTERVAL 12 MONTH), txn_count, 0)) AS txn_now
  FROM typed
  CROSS JOIN latest
  WHERE month_start > DATE_SUB(last_month, INTERVAL 24 MONTH)
  GROUP BY segment_type, category, segment, segment_order
)
SELECT
  segment_type,
  category,
  segment,
  segment_order,
  amount_now / 100000000                              AS amount_100m,   -- 單位：億元
  amount_now / amount_prev - 1                        AS yoy_growth,    -- 0.1 = 成長 10%
  amount_now / txn_now                                AS avg_ticket,    -- 平均每筆，元
  -- 偏好指數：這個族群花在這一類的比例 ÷ 所有人花在這一類的比例 × 100
  -- 超過 100 = 比一般人更愛花在這裡
  100
    * (amount_now / SUM(amount_now) OVER (PARTITION BY segment_type, segment))
    / (SUM(amount_now) OVER (PARTITION BY segment_type, category)
       / SUM(amount_now) OVER (PARTITION BY segment_type)) AS preference_index
FROM yearly;


-- 餐飲食品：各年齡層比較 --------------------------------------------------------------
SELECT segment, ROUND(amount_100m) AS amount_100m, ROUND(yoy_growth * 100, 1) AS yoy_pct,
       ROUND(avg_ticket) AS avg_ticket, ROUND(preference_index) AS preference_index
FROM card.dash_segment
WHERE segment_type = '年齡' AND category = '餐飲食品'
ORDER BY segment_order;
