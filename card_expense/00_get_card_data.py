# 下載聯合信用卡處理中心的公開資料，合成兩個 CSV。
# 產出：card_age.csv（年齡層）、card_income.csv（年收入）
# 每次執行都會重新下載；任何一個檔案有問題，就保留原本的資料，不覆蓋。
import csv
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = "https://www.nccc.com.tw/dataDownload"
CATEGORIES = ["FD", "CT", "LG", "TR", "EE", "DP", "OT"]   # 食 衣 住 行 文教康樂 百貨 其他
TABLES = {
    "card_age.csv": ("Age%20Group", "AG"),
    "card_income.csv": ("Annual%20Income", "AI"),
}
HEADER = ["ym", "region", "category", "segment", "txn_count", "amount"]


def read_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = [[c.strip() for c in r] for r in csv.reader(f) if any(c.strip() for c in r)]
    if len(rows) < 2 or rows[0][0] != "年月" or any(len(r) != 6 for r in rows):
        raise ValueError("欄位和預期不同")
    return rows[1:]


def main():
    raw = HERE / "raw"
    raw.mkdir(exist_ok=True)
    downloads, merged, last_months, failed = {}, {}, {}, []

    with tempfile.TemporaryDirectory() as tmp:
        for out, (folder, suffix) in TABLES.items():
            merged[out] = []
            for cat in CATEGORIES:
                name = f"BANK_TWN_{cat}_{suffix}.CSV"
                url, path = f"{BASE}/{folder}/{name}", Path(tmp) / name
                try:
                    subprocess.run(["curl", "-fsSL", "--retry", "2", "-o", str(path), url], check=True)
                    rows = read_rows(path)
                except (OSError, ValueError, subprocess.CalledProcessError) as e:
                    failed.append(f"{name}（{e}）\n    {url}")
                    continue
                last_months[name] = max(r[0] for r in rows)
                print(f"{name}：{len(rows)} 列，到 {last_months[name]}")
                downloads[name] = path.read_bytes()
                merged[out] += rows

        if failed:
            sys.exit("下載或格式有問題，沒有更動任何檔案：\n" + "\n".join("  " + x for x in failed))
        if len(set(last_months.values())) > 1:
            sys.exit(f"各檔案的最後月份不同，沒有更動任何檔案：{last_months}")

    for name, content in downloads.items():
        (raw / name).write_bytes(content)
    for out, rows in merged.items():
        with open(HERE / out, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(HEADER)
            w.writerows(rows)
        print(f"→ {out}：共 {len(rows)} 列")


if __name__ == "__main__":
    main()
