# 用 card_age.csv 畫 README 裡的三張圖，存進 charts 資料夾。
# 套件：pandas、matplotlib
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib import font_manager

HERE = Path(__file__).resolve().parent
OUT = HERE / "charts"
OUT.mkdir(exist_ok=True)

# ---- 中文字型：依序找電腦裡有的 ----
FONTS = ["PingFang TC", "Heiti TC", "PingFang HK", "Arial Unicode MS",
         "Microsoft JhengHei", "Noto Sans CJK TC", "Noto Sans CJK HK", "Noto Sans CJK JP"]
installed = {f.name for f in font_manager.fontManager.ttflist}
found = [f for f in FONTS if f in installed]
if not found:
    raise SystemExit("找不到中文字型，請在 FONTS 加上已安裝的字型名稱。")
plt.rcParams["font.family"] = found[:1]
plt.rcParams["axes.unicode_minus"] = False

BLUE, ORANGE, GRAY = "#2a78d6", "#eb6834", "#c9c8c2"
INK, MUTED, BG = "#0b0b0b", "#52514e", "#fcfcfb"
SOURCE = "資料：聯合信用卡處理中心，不含「其他」類。"

# ---- 讀資料 ----
df = pd.read_csv(HERE / "card_age.csv")
df = df[df["category"] != "其他"].copy()          # 每年 5–6 月暴增，不放進分析
df["segment"] = df["segment"].str.replace("(含)", "", regex=False)
df["month"] = pd.to_datetime(df["ym"].astype(str) + "01")

# 分析期間（和 02_dashboard_tables_bigquery.sql、README 一致）
START, END = 202510, 202609
PERIOD = "2025/10–2026/09"
now = df[df["ym"].between(START, END)]

# 列：年齡層，欄：消費類別，單位：億元
table = now.groupby(["segment", "category"], sort=False)["amount"].sum().unstack() / 1e8
total = table.sum(axis=1)

# 偏好指數 = 該族群花在餐飲的占比 ÷ 全體花在餐飲的占比 × 100
dining = (table["食"] / total) / (table["食"].sum() / total.sum()) * 100


def new_figure(title, subtitle, note, height):
    fig, ax = plt.subplots(figsize=(9, height), facecolor=BG)
    fig.subplots_adjust(left=0.12, right=0.94, top=1 - 1.05 / height, bottom=0.75 / height)
    ax.set_facecolor(BG)
    fig.text(0.03, 1 - 0.42 / height, title, fontsize=17, fontweight="bold", color=INK)
    fig.text(0.03, 1 - 0.75 / height, subtitle, fontsize=11, color=MUTED)
    fig.text(0.03, 0.2 / height, note, fontsize=9.5, color=MUTED)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRAY)
    ax.tick_params(length=0, colors=MUTED, labelsize=11, pad=6)
    return fig, ax


def bar_chart(values, highlight, fmt, title, subtitle, note, filename, baseline=None):
    fig, ax = new_figure(title, subtitle, note, 6.4)
    colors = [BLUE if s in highlight else GRAY for s in values.index]
    ax.barh(values.index, values.values, height=0.7, color=colors)
    ax.invert_yaxis()
    ax.set_xlim(0, values.max() * 1.12)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    for i, (seg, v) in enumerate(values.items()):
        ax.text(v + values.max() * 0.012, i, fmt(v), va="center", fontsize=11, color=INK,
                fontweight="bold" if seg in highlight else "normal", zorder=3,
                bbox=dict(facecolor=BG, edgecolor="none", pad=1.5))
    if baseline is not None:
        ax.plot([baseline] * 2, [-0.6, len(values) - 0.4], color=MUTED, lw=1, ls="--")
        ax.text(baseline, -0.7, f"平均 {baseline}", ha="center", va="bottom",
                fontsize=10, color=MUTED)
    fig.savefig(OUT / filename, dpi=150, facecolor=BG)
    plt.close(fig)


# ---- 圖 1：餐飲偏好指數 ----
target = ["25-30歲", "30-35歲"]
target_index = (table.loc[target, "食"].sum() / total[target].sum()) / (table["食"].sum() / total.sum())
bar_chart(dining, target, lambda v: f"{v:.0f}",
          f"25–35 歲偏向餐飲，占比是平均的 {target_index:.2f} 倍",
          f"餐飲偏好指數，{PERIOD}（100＝全體平均）",
          SOURCE + f"未滿 20 歲和 20–25 歲的指數更高，但餐飲金額只有 {table['食'].iloc[0]:.0f} 億和 {table['食'].iloc[1]:.0f} 億。",
          "01_dining_preference.png", baseline=100)

# ---- 圖 2：刷卡金額 ----
core = ["35-40歲", "40-45歲", "45-50歲"]
share = total[core].sum() / total.sum()
bar_chart(total, core, lambda v: f"{v:,.0f}",
          f"刷卡金額集中在 35–50 歲，占六類合計的 {share:.0%}",
          f"六類合計刷卡金額，{PERIOD}（億元）",
          SOURCE + "沒有持卡人數，金額高不等於每個人花得多。",
          "02_spending_by_age.png")

# ---- 圖 3：2021 年分類疑似改變 ----
monthly = (df[df["category"].isin(["食", "百貨"]) & df["ym"].between(201901, 202212)]
           .groupby(["month", "category"])["amount"].sum().unstack() / 1e8)
fig, ax = new_figure("2021 年 2 月起，餐飲和百貨的分類很可能改過",
                     "每月刷卡金額，2019/01–2022/12（億元）",
                     SOURCE + "我沒有找到公告，「超市改列百貨」是推測。", 5.2)
for col, color, label in (("食", ORANGE, "餐飲食品"), ("百貨", BLUE, "百貨")):
    ax.plot(monthly.index, monthly[col], color=color, lw=2, label=label)
    ax.text(monthly.index[-1] + pd.Timedelta(days=15), monthly[col].iloc[-1], label,
            va="center", fontsize=11, color=INK)
top = monthly.max().max() * 1.18
ax.set_ylim(0, top)
ax.set_xlim(monthly.index[0], pd.Timestamp("2023-04-01"))
ax.set_xticks(pd.to_datetime([f"{y}-01-01" for y in range(2019, 2023)]), range(2019, 2023))
ax.grid(axis="y", color="#e8e7e2", lw=0.8)
ax.set_axisbelow(True)
ax.axvline(pd.Timestamp("2021-02-01"), color=MUTED, lw=1, ls="--")
ax.text(pd.Timestamp("2021-01-15"), top * 0.95, "2021/02", ha="right", fontsize=11, color=INK)
ax.legend(loc="upper left", frameon=False, ncol=2, fontsize=10.5, labelcolor=MUTED)
fig.savefig(OUT / "03_category_change.png", dpi=150, facecolor=BG)
plt.close(fig)

print("完成，三張圖在", OUT)
