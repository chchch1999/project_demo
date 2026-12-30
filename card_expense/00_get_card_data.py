# 下載聯合信用卡處理中心的公開資料，合成兩個 CSV。
# 產出：card_age.csv（年齡層）、card_income.csv（年收入）
import csv
import subprocess
from pathlib import Path

BASE = "https://www.nccc.com.tw/dataDownload"
CATEGORIES = ["FD", "CT", "LG", "TR", "EE", "DP", "OT"]   # 食 衣 住 行 文教康樂 百貨 其他
TABLES = {
    "card_age.csv": ("Age%20Group", "AG"),
    "card_income.csv": ("Annual%20Income", "AI"),
}
HEADER = ["ym", "region", "category", "segment", "txn_count", "amount"]

raw = Path("raw")
raw.mkdir(exist_ok=True)
failed = []


def read_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = [[c.strip() for c in r] for r in csv.reader(f) if any(c.strip() for c in r)]
    if not rows or rows[0][0] != "年月" or len(rows[0]) != 6:
        raise ValueError("欄位和預期不同")
    return rows[1:]


for out, (folder, suffix) in TABLES.items():
    merged = []
    for cat in CATEGORIES:
        name = f"BANK_TWN_{cat}_{suffix}.CSV"
        path, url = raw / name, f"{BASE}/{folder}/{name}"
        if not path.exists():
            subprocess.run(["curl", "-fsSL", "--retry", "2", "-o", str(path), url])
        try:
            rows = read_rows(path)
        except (OSError, ValueError) as e:
            failed.append(f"{name}（{e}）\n    {url}")
            continue
        print(f"{name}：{len(rows)} 列，{rows[0][0]}–{rows[-1][0]}")
        merged += rows
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        w.writerows(merged)
    print(f"→ {out}：共 {len(merged)} 列\n")

if failed:
    print("下載或格式有問題的檔案：")
    print("\n".join("  " + x for x in failed))
else:
    print("完成。")
