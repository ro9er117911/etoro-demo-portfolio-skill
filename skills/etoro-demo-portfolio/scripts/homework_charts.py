"""期末報告的圖。字型和顏色在 chart_style.py。缺的日子畫灰底、用虛線接，不補值。"""
from __future__ import annotations

import textwrap
from pathlib import Path

import matplotlib.dates as mdates
import pandas as pd

import chart_style as st

NAMES = {"流程": "流程.png", "淨值": "淨值.png", "回撤": "回撤.png", "對基準": "對基準.png", "各商品": "各商品損益.png",
         "瀑布": "損益瀑布.png", "股價": "所選交易股價.png", "現金": "現金與投入.png"}
HALF = pd.Timedelta(hours=12)


def figure(title: str, height: float = 3.8):
    fig, ax = st.plt.subplots(figsize=(9, height), layout="constrained")
    ax.set_title(title, loc="left", color=st.INK)
    return fig, ax


def date_axis(ax, start: pd.Timestamp, end: pd.Timestamp):
    """日期標在每一天的中間，晚上記的點才不會看起來像隔天。"""
    days = pd.date_range(start, end)
    ax.set_xlim(start, end + pd.Timedelta(hours=32))
    ax.set_xticks(days + HALF, [f"{d:%m/%d}" for d in days])


def gaps(ax, missing: list):
    for i, d in enumerate(missing):
        x = pd.Timestamp(d)
        ax.axvspan(x, x + pd.Timedelta(days=1), color="#eeeeee", zorder=0)
        ax.annotate("缺", (mdates.date2num(x + HALF), 0.02), xycoords=("data", "axes fraction"),
                    ha="center", color=st.MUTED, fontsize=9)


def line(ax, times: list, values: list, color: str, label: str):
    """相鄰兩天用實線；中間缺日子用虛線，看得出是跳過去的。"""
    ax.plot(times, values, "o", color=color, ms=6, label=label, zorder=3)
    for i in range(1, len(times)):
        jump = (times[i].normalize() - times[i - 1].normalize()).days > 1
        ax.plot(times[i - 1:i + 1], values[i - 1:i + 1], color=color, lw=1.4 if jump else 2,
                ls=":" if jump else "-")


def y_room(ax, values: list, floor: float):
    lo, hi = min(values), max(values)
    pad = max((hi - lo) * 0.25, floor)
    ax.set_ylim(lo - pad, hi + pad)


def flow(d):
    fig, ax = st.plt.subplots(figsize=(9, 2.6), layout="constrained")
    ax.axis("off")
    ax.set(xlim=(0, 4), ylim=(0, 2))
    source = " ".join(d["source"].split()) or "行情與帳戶資料"
    source = source if len(source) <= 40 else source[:39] + "…"
    steps = [("1 取數\n" + textwrap.fill(source, 14 if source[0] > "\u2e80" else 22), 0, 1), ("2 產生訊號\nAgent 算指標、給建議", 1, 1), ("3 風控檢查\n比例、上限、停損", 2, 1),
             ("4 人工確認\n本人決定做不做", 3, 1), ("5 下單\n本人在虛擬介面操作", 3, 0), ("6 成交核對\n對成交紀錄與淨值", 2, 0),
             ("7 記錄\n決策日誌、每日淨值", 1, 0)]
    for text, x, y in steps:
        ax.text(x + 0.5, y + 0.5, text, ha="center", va="center", fontsize=10,
                bbox={"boxstyle": "round,pad=0.6", "fc": "#eef3f8", "ec": st.MINE})
    for (_, x0, y0), (_, x1, y1) in zip(steps, steps[1:]):
        a, b = (x0 + 0.5, y0 + 0.5), (x1 + 0.5, y1 + 0.5)
        d = (b[0] - a[0], b[1] - a[1])
        cut = 0.4 if d[0] else 0.27
        ax.annotate("", (b[0] - d[0] * cut, b[1] - d[1] * cut), (a[0] + d[0] * cut, a[1] + d[1] * cut),
                    arrowprops={"arrowstyle": "->", "color": st.MUTED})
    return fig


def nav_chart(d):
    nav, res = d["nav"], d["res"]
    times, values = [r["時間"] for r in nav], [r["淨值"] for r in nav]
    fig, ax = figure("每日帳戶總淨值（美元）")
    gaps(ax, res["缺日"])
    line(ax, times, values, st.MINE, "淨值")
    y_room(ax, values, values[0] * 0.003)
    marks = {res["高點"]: ("回撤高點", 12), res["低點"]: ("回撤低點", -26)} if res["最大回撤"] > 0 else {}
    for i, (t, v) in enumerate(zip(times, values)):
        name, dy = marks.get(i, ("", 9))
        ax.annotate(f"{name} {v:,.0f}".strip(), (t, v), (0, dy), textcoords="offset points", ha="center",
                    fontsize=10, color=st.LOSS if name else st.INK)
        if name:
            ax.plot(t, v, "o", ms=11, mfc="none", color=st.LOSS, mew=2, zorder=4)
    date_axis(ax, d["start"], d["end"])
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:,.0f}")
    return fig


def drawdown_chart(d):
    nav = d["nav"]
    times = [r["時間"] for r in nav]
    dd = list(st.drawdown(pd.Series([r["淨值"] for r in nav])) * 100)
    fig, ax = figure("從最高點往下跌了多少（%）", 2.8)
    gaps(ax, d["res"]["缺日"])
    ax.fill_between(times, dd, 0, color=st.LOSS, alpha=0.15)
    line(ax, times, dd, st.LOSS, "回撤")
    ax.set_ylim(min(min(dd) * 1.3, -0.5), 0.3)
    for t, v in zip(times, dd):
        if v < 0:
            ax.annotate(f"{v:.2f}%", (t, v), (0, -15), textcoords="offset points", ha="center", fontsize=9)
    date_axis(ax, d["start"], d["end"])
    return fig


def versus(d):
    if not d["bench_path"]:
        return None
    nav = d["nav"]
    times = [r["時間"] for r in nav]
    mine = [(r["淨值"] / nav[0]["淨值"] - 1) * 100 for r in nav]
    other = d["bench_path"]
    fig, ax = figure("累積報酬：我的策略與基準（%）")
    gaps(ax, d["res"]["缺日"])
    ax.axhline(0, color="#bbbbbb", lw=0.8)
    line(ax, times, mine, st.MINE, "我的策略")
    line(ax, times, other, st.BENCH, f"基準 {d['bench']['代號']}")
    y_room(ax, mine + other, 0.3)
    for v, c, dy in ((mine[-1], st.MINE, 9), (other[-1], st.BENCH, -16)):
        ax.annotate(f"{v:+.2f}%", (times[-1], v), (0, dy), textcoords="offset points", ha="center", color=c)
    ax.legend(frameon=False, loc="upper left")
    date_axis(ax, d["start"], d["end"])
    ax.set_xlabel("基準用的是記錄當下、紐約最近一次收盤的價格", color=st.MUTED, fontsize=9)
    return fig


def by_symbol(d):
    items = sorted(((k, g["損益"]) for k, g in d["res"]["各商品"].items()), key=lambda x: x[1])
    if not items:
        return None
    fig, ax = figure("各商品平倉損益（美元）", 1.4 + 0.45 * len(items))
    values = [v for _, v in items]
    bars = ax.barh([k for k, _ in items], values, color=[st.GAIN if v >= 0 else st.LOSS for v in values], height=0.6)
    ax.bar_label(bars, labels=[f"{v:+,.0f}" for v in values], padding=4)
    ax.axvline(0, color=st.MUTED, lw=0.8)
    span = max(map(abs, values)) or 1
    ax.set_xlim(min(0, min(values)) - span * 0.2, max(0, max(values)) + span * 0.2)
    ax.xaxis.set_major_formatter(lambda v, _: f"{v:,.0f}")
    return fig


def waterfall(d):
    res = d["res"]
    items = sorted(((k, g["損益"]) for k, g in res["各商品"].items()), key=lambda x: -x[1])
    if abs(res["差額"]) >= 0.005:
        items.append(("其他差額\n（待說明）", res["差額"]))
    fig, ax = figure("從期初到期末：相對期初的損益（美元）")
    level, levels = 0.0, [0.0]
    for i, (name, v) in enumerate(items, start=1):
        color = st.BENCH if name.startswith("其他") else st.GAIN if v >= 0 else st.LOSS
        ax.bar(i, v, bottom=level, color=color, width=0.6)
        ax.annotate(f"{v:+,.0f}", (i, max(level, level + v)), (0, 3), textcoords="offset points", ha="center")
        level += v
        levels.append(level)
    n = len(items) + 1
    ax.bar(n, res["淨損益"], color=st.INK, width=0.6)
    ax.annotate(f"{res['淨損益']:+,.0f}", (n, max(0, res["淨損益"])), (0, 3), textcoords="offset points", ha="center")
    ax.set_xticks(range(n + 1), [f"期初\n{res['期初淨值']:,.0f}", *(k for k, _ in items), f"期末\n{res['期末淨值']:,.0f}"],
                  fontsize=9)
    ax.axhline(0, color=st.MUTED, lw=0.8)
    lo, hi = min(levels + [res["淨損益"]]), max(levels + [res["淨損益"]])
    pad = (hi - lo) * 0.15 or 1
    ax.set_xlim(-0.5, n + 0.5)
    ax.set_ylim(lo - pad, hi + pad)
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:,.0f}")
    return fig


def price_chart(d):
    p = d["price"]
    if not p:
        return None
    fig, ax = figure(f"{p['代號']} 每日收盤價（Yahoo Finance）與本次成交價")
    ax.plot(p["close"].index, p["close"].values, color=st.BENCH, lw=1.6, marker=".", label="收盤價")
    buy = p["方向"] == "買入"
    points = [("開倉", p["開倉"], "^" if buy else "v", st.MINE), ("平倉", p["平倉"], "v" if buy else "^", st.LOSS)]
    for name, point, mark, color in points:
        if point:
            ax.plot(*point, mark, ms=11, color=color, ls="", label=f"{name} {point[1]:,.2f}", zorder=4)
    ax.legend(frameon=False, loc="best")
    ax.margins(y=0.15)
    ax.xaxis.set_major_locator(mdates.AutoDateLocator(maxticks=9))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m/%d"))
    ax.set_xlabel("紐約日期")
    return fig


def cash(d):
    rows = [r for r in d["nav"] if r["可用現金"] is not None and r["已投資金額"] is not None]
    if not rows:
        return None
    fig, ax = figure("可用現金與已投資金額的比例（不含未實現損益）", 3.2)
    gaps(ax, d["res"]["缺日"])
    for r in rows:
        total = r["可用現金"] + r["已投資金額"]
        if total <= 0:
            continue
        share = r["已投資金額"] / total * 100
        x = r["時間"].normalize() + HALF
        ax.bar(x, share, width=0.6, color=st.MINE, label="已投資")
        ax.bar(x, 100 - share, width=0.6, bottom=share, color="#cfd8e3", label="現金")
        ax.annotate(f"{share:.0f}%", (x, share), (0, 3), textcoords="offset points", ha="center", fontsize=9)
    handles = dict(zip(*reversed(ax.get_legend_handles_labels())))
    fig.legend(handles.values(), handles.keys(), frameon=False, loc="outside upper right", ncols=2)
    ax.set_ylim(0, 108)
    ax.set_ylabel("%")
    date_axis(ax, d["start"], d["end"])
    return fig


def draw_all(out: Path, s: dict, nav: list, res: dict, bench: dict, bench_path: list, trade, price):
    """回傳 ({圖的代號: 檔名}, 有沒有中文字型, 沒畫的說明)。舊圖先刪，避免報告接到上次的圖。"""
    font_ok = st.setup()
    out.mkdir(exist_ok=True)
    for name in NAMES.values():
        (out / name).unlink(missing_ok=True)
    data = {"nav": nav, "res": res, "bench": bench, "bench_path": bench_path, "price": price, "source": s.get("資料來源", ""),
            "start": s["_start"], "end": s["_end"]}
    made, skipped = {}, []
    for key, draw in (("流程", flow), ("淨值", nav_chart), ("回撤", drawdown_chart), ("對基準", versus),
                      ("各商品", by_symbol), ("瀑布", waterfall), ("股價", price_chart), ("現金", cash)):
        fig = draw(data)
        if fig is None:
            if key != "股價":  # 股價圖略過的原因呼叫端已經寫了
                skipped.append(f"圖「{NAMES[key]}」資料不足，沒有畫")
            continue
        if "假資料" in s.get("備註", ""):
            fig.text(0.66, 0.995, "假資料", ha="center", va="top", color=st.LOSS, fontsize=11)
        st.save(fig, out / NAMES[key])
        made[key] = NAMES[key]
    return made, font_ok, skipped
