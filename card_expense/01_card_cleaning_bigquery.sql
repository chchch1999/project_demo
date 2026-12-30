-- =====================================================================
-- 信用卡消費資料清理（BigQuery）
-- 資料：聯合信用卡處理中心公開資料（政府資料開放授權條款第 1 版），2014/01 起
-- 輸入：card.raw_age、card.raw_income（欄位皆為 STRING）
-- 產出：
--   card.card_spend      清理後的長表：月份 × 族群 × 消費類別
--   card.card_anomalies  和前後 3 個月差異很大的數字
-- =====================================================================


-- ---------------------------------------------------------------------
-- 合併年齡和年收入資料，標記來源
-- ---------------------------------------------------------------------
CREATE OR REPLACE TABLE card.raw_all AS
SELECT 'age' AS segment_type, * FROM card.raw_age
UNION ALL
SELECT 'income' AS segment_type, * FROM card.raw_income;

-- 完整性：列數應等於 月數 × 族群數 × 類別數（row_gap = 0）
SELECT
  segment_type,
  COUNT(*)                   AS row_count,
  MIN(ym)                    AS first_month,
  MAX(ym)                    AS last_month,
  COUNT(DISTINCT ym)         AS months,
  COUNT(DISTINCT segment)    AS segments,
  COUNT(DISTINCT category)   AS categories,
  COUNT(DISTINCT ym) * COUNT(DISTINCT segment) * COUNT(DISTINCT category) - COUNT(*) AS row_gap
FROM card.raw_all
GROUP BY segment_type
ORDER BY segment_type;


-- ---------------------------------------------------------------------
-- 原始資料檢查
-- ---------------------------------------------------------------------
-- 類別和地區的值
SELECT segment_type, region, category, COUNT(*) AS row_count
FROM card.raw_all
GROUP BY segment_type, region, category
ORDER BY segment_type, category;

-- 空白、無法轉成數字、0 或負數的列數（預期皆為 0）
SELECT
  COUNTIF(SAFE_CAST(txn_count AS INT64) IS NULL)  AS bad_txn_count,
  COUNTIF(SAFE_CAST(amount AS INT64) IS NULL)     AS bad_amount,
  COUNTIF(SAFE_CAST(txn_count AS INT64) <= 0)     AS txn_le_0,
  COUNTIF(SAFE_CAST(amount AS INT64) <= 0)        AS amount_le_0
FROM card.raw_all;


-- ---------------------------------------------------------------------
-- 清理後的長表：轉型、統一名稱、族群排序、算平均每筆金額
-- ---------------------------------------------------------------------
CREATE OR REPLACE TABLE card.card_spend AS
WITH typed AS (
  SELECT DISTINCT
    segment_type,
    SAFE.PARSE_DATE('%Y%m%d', CONCAT(TRIM(ym), '01'))  AS month_start,
    TRIM(category)                                     AS category_raw,
    TRIM(segment)                                      AS segment_raw,
    SAFE_CAST(txn_count AS INT64)                      AS txn_count,
    SAFE_CAST(amount AS INT64)                         AS amount
  FROM card.raw_all
)
SELECT
  segment_type,
  month_start,
  CASE category_raw
    WHEN '食' THEN '餐飲食品'
    WHEN '衣' THEN '服飾'
    WHEN '住' THEN '住宿居家'
    WHEN '行' THEN '交通'
    WHEN '文教康樂' THEN '文教康樂'
    WHEN '百貨' THEN '百貨'
    WHEN '其他' THEN '其他'
  END                                                  AS category,
  -- 20(含)-25歲 → 20-25歲、200(含)萬以上 → 200萬以上
  REPLACE(segment_raw, '(含)', '')                     AS segment,
  -- 排序用：取第一個數字；「未滿」「未達」排最前面
  CASE
    WHEN STARTS_WITH(segment_raw, '未') THEN 0
    ELSE SAFE_CAST(REGEXP_EXTRACT(segment_raw, r'[0-9]+') AS INT64)
  END                                                  AS segment_order,
  txn_count,
  amount,
  ROUND(SAFE_DIVIDE(amount, txn_count), 0)             AS avg_ticket,
  -- 「其他」混了很多不相干的消費，而且每年 5–6 月金額暴增，不納入主要分析
  category_raw != '其他'                               AS is_main_category
FROM typed;


-- ---------------------------------------------------------------------
-- 異常值：和前後 3 個月的中位數比，不到一半或超過兩倍
-- 只標記、不刪除
-- ---------------------------------------------------------------------
CREATE OR REPLACE TABLE card.card_anomalies AS
WITH nearby AS (
  SELECT
    a.segment_type, a.month_start, a.category, a.segment, a.txn_count, a.amount,
    ARRAY_AGG(b.amount ORDER BY b.amount)       AS amounts,
    ARRAY_AGG(b.txn_count ORDER BY b.txn_count) AS txns,
    COUNT(*)                                    AS n
  FROM card.card_spend AS a
  JOIN card.card_spend AS b
    ON  a.segment_type = b.segment_type
    AND a.category = b.category
    AND a.segment = b.segment
  WHERE ABS(DATE_DIFF(a.month_start, b.month_start, MONTH)) BETWEEN 1 AND 3
  GROUP BY a.segment_type, a.month_start, a.category, a.segment, a.txn_count, a.amount
),
ratios AS (
  SELECT
    segment_type, month_start, category, segment, txn_count, amount,
    ROUND(SAFE_DIVIDE(amount, amounts[OFFSET(DIV(n, 2))]), 2)  AS amount_vs_nearby,
    ROUND(SAFE_DIVIDE(txn_count, txns[OFFSET(DIV(n, 2))]), 2)  AS txn_vs_nearby
  FROM nearby
)
SELECT *
FROM ratios
WHERE amount_vs_nearby < 0.5 OR amount_vs_nearby > 2
   OR txn_vs_nearby < 0.5 OR txn_vs_nearby > 2;

-- 各類別、各月份的異常數
SELECT category, month_start, segment_type, COUNT(*) AS anomalies
FROM card.card_anomalies
GROUP BY category, month_start, segment_type
ORDER BY anomalies DESC, month_start
LIMIT 30;

-- 主要類別的異常明細（不含「其他」）
SELECT *
FROM card.card_anomalies
WHERE category != '其他'
ORDER BY month_start, segment_type, segment, category;


-- ---------------------------------------------------------------------
-- 資料品質檢查
-- ---------------------------------------------------------------------
-- 無法辨識的值和遺失的列數（預期皆為 0）
SELECT
  COUNTIF(month_start IS NULL)    AS bad_month,
  COUNTIF(category IS NULL)       AS unknown_category,
  COUNTIF(segment_order IS NULL)  AS unknown_segment,
  COUNTIF(txn_count IS NULL OR amount IS NULL) AS bad_number,
  (SELECT COUNT(*) FROM card.raw_all) - COUNT(*) AS rows_lost
FROM card.card_spend;

-- 重複列：同一月份、族群、類別應只有一列（預期無結果）
SELECT segment_type, month_start, category, segment, COUNT(*) AS n
FROM card.card_spend
GROUP BY segment_type, month_start, category, segment
HAVING COUNT(*) > 1;

-- 對帳：同一月份、同一類別，年齡加總和年收入加總的差異
SELECT
  category,
  month_start,
  SUM(IF(segment_type = 'age', amount, 0))     AS age_total,
  SUM(IF(segment_type = 'income', amount, 0))  AS income_total,
  ROUND(100 * SAFE_DIVIDE(SUM(IF(segment_type = 'income', amount, 0)),
                          SUM(IF(segment_type = 'age', amount, 0))) - 100, 2) AS diff_pct
FROM card.card_spend
GROUP BY category, month_start
ORDER BY ABS(diff_pct) DESC
LIMIT 20;

-- 2021 年初各年收入族群的金額和占比（檢查 2021/02 前後的變化）
SELECT
  month_start,
  segment,
  ROUND(SUM(amount) / 1e8, 1) AS amount_100m,
  ROUND(100 * SUM(amount) / SUM(SUM(amount)) OVER (PARTITION BY month_start), 1) AS share_pct
FROM card.card_spend
WHERE segment_type = 'income'
  AND is_main_category
  AND month_start BETWEEN DATE '2020-09-01' AND DATE '2021-08-01'
GROUP BY month_start, segment, segment_order
ORDER BY segment_order, month_start;

-- 最近 12 個月各類別的規模
SELECT
  category,
  ROUND(SUM(amount) / 1e8, 0)        AS amount_100m,
  ROUND(SUM(txn_count) / 1e4, 0)     AS txn_10k,
  ROUND(SUM(amount) / SUM(txn_count), 0) AS avg_ticket
FROM card.card_spend
WHERE segment_type = 'age'
  AND month_start > DATE_SUB((SELECT MAX(month_start) FROM card.card_spend), INTERVAL 12 MONTH)
GROUP BY category
ORDER BY amount_100m DESC;
