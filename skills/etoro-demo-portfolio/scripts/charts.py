"""回測的四張圖：equity、dashboard、monthly、holdings。

數字來自 portfolio.py 算好的 res 和月報酬，這裡只負責畫。
只有 Beta 是這裡算的（stats 沒有）：組合日報酬和基準日報酬的共變異數 ÷ 基準日報酬的變異數。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

import chart_style as cs
from chart_style import plt
from matplotlib import dates as mdates
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm
from matplotlib.patches import Patch, Rectangle

ZERO = "#eeeeee"  # 格子圖的 0
CMAP = LinearSegmentedColormap.from_list("loss_gain", [cs.LOSS, ZERO, cs.GAIN])
WIDTH = 10.0  # 吋


# ---------- 整理資料 ----------
def grid(m: pd.Series) -> pd.DataFrame:
    """月報酬 → 列是年、欄是 1..12 月，沒有資料的月份是空值。"""
    t = pd.DataFrame({"year": m.index.year, "month": m.index.month, "r": m.to_numpy()})
    return t.pivot(index="year", columns="month", values="r").reindex(columns=range(1, 13))


def yearly(m: pd.Series) -> pd.Series:
    """每年把有資料的月份連乘。不含第一天的買進成本。"""
    return (1 + m).groupby(m.index.year).prod() - 1


def partial_months(nav: pd.Series, m: pd.Series) -> set[tuple[int, int]]:
    """頭尾不滿一個月的 (年, 月)。"""
    first, last, out = nav.index[0], nav.index[-1], set()
    if (m.index[0].year, m.index[0].month) == (first.year, first.month):
        out.add((first.year, first.month))  # 月中買進（月底那天才買，month_returns 不會有那個月）
    if last < last + pd.offsets.BMonthEnd(0):
        out.add((last.year, last.month))
    return out


def beta(nav: pd.Series, bench: pd.Series) -> float:
    r, b = nav.pct_change().dropna(), bench.pct_change().dropna()
    return float(r.cov(b) / b.var())


# ---------- 小工具 ----------
def _num(v: float, digits=1) -> str:
    s = f"{v:+.{digits}f}"
    return s[1:] if float(s) == 0 else s


def _footer(spec: dict) -> str:
    return (f"資料來源：{spec['readable']['資料']}\n"
            f"期間：{spec['data_start']} 到 {spec['data_end']}｜金額是虛擬的｜歷史回測，不是投資建議")


def _figure(height: float, title: str, spec: dict, subtitle: str = ""):
    fig = plt.figure(figsize=(WIDTH, height))
    fig.text(0.04, 1 - 0.3 / height, title, fontsize=15, color=cs.INK, va="center")
    if subtitle:
        fig.text(0.04, 1 - 0.62 / height, subtitle, fontsize=9, color=cs.MUTED, va="center")
    fig.text(0.04, 0.12 / height, _footer(spec), fontsize=8, color=cs.MUTED, va="bottom", linespacing=1.6)
    return fig


def _axes(fig, top: float, h: float, left=0.1, width=0.86):
    """top、h 用吋算（top 從圖的上緣往下量），圖多高都不會跑版。"""
    height = fig.get_figheight()
    return fig.add_axes([left, 1 - (top + h) / height, width, h / height])


def _dates(ax, index: pd.DatetimeIndex, ticks=8):
    months = (index[-1].year - index[0].year) * 12 + index[-1].month - index[0].month
    if months > 36:
        ax.xaxis.set_major_locator(mdates.YearLocator(max(1, round(months / 12 / ticks))))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    else:
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=max(1, -(-months // ticks))))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y/%m"))
    ax.set_xlim(index[0], index[-1])


def _growth_scale(ax, lines: list[pd.Series]):
    """lines 是「1 元變多少」。差太多倍就用對數刻度，刻度一律寫成累積報酬 %。"""
    lo, hi = min(s.min() for s in lines), max(s.max() for s in lines)
    if hi / lo > 5:
        ax.set_yscale("log")
        steps = [v for k in range(-3, 6) for v in (10 ** k, 2 * 10 ** k, 5 * 10 ** k)]
        ticks = [v for v in steps if lo <= v <= hi]
        ax.set_yticks(ticks[::max(1, len(ticks) // 6)])
        ax.yaxis.set_minor_formatter(lambda v, _: "")
    ax.yaxis.set_major_formatter(lambda v, _: f"{(v - 1) * 100:+,.0f}%" if abs(v - 1) > 1e-9 else "0%")
    ax.grid(axis="y", alpha=0.25)


def _heat(ax, cells: pd.DataFrame, total: pd.Series, marks: set, scale: float = 100):
    """畫格子：cells 是年 × 月，total 是全年欄。格子上的字＝值 × scale。"""
    def vmax(v):
        v = np.abs(v[np.isfinite(v)]) * scale
        return max(float(np.quantile(v, 0.95)), 1.0) if len(v) else 1.0

    norms = [TwoSlopeNorm(0, -x, x) for x in (vmax(cells.to_numpy()), vmax(total.to_numpy()))]
    partial_years = {y for y, _ in marks}
    for row, year in enumerate(cells.index):
        for col, value in enumerate([*cells.loc[year], total[year]]):
            if not np.isfinite(value):
                continue
            x = col if col < 12 else 12.2  # 全年欄隔開一點
            norm = norms[col == 12]
            level = float(np.clip(norm(value * scale), 0, 1))
            ax.add_patch(Rectangle((x + 0.02, row + 0.04), 0.96, 0.92, color=CMAP(level), lw=0))
            star = "*" if (col < 12 and (year, col + 1) in marks) or (col == 12 and year in partial_years) else ""
            ax.text(x + 0.5, row + 0.5, _num(value * scale) + star, ha="center", va="center", fontsize=8.5,
                    color="white" if abs(level - 0.5) > 0.36 else cs.INK)
    ax.set_xlim(0, 13.2)
    ax.set_ylim(len(cells), 0)
    ax.set_xticks([*(np.arange(12) + 0.5), 12.7], [*(f"{i}月" for i in range(1, 13)), "全年"])
    ax.set_yticks(np.arange(len(cells)) + 0.5, [str(y) for y in cells.index])
    ax.xaxis.tick_top()
    ax.tick_params(length=0, labelsize=9)
    ax.spines[:].set_visible(False)


def _color_legend(fig, y_inch: float, gain: str, loss: str):
    handles = [Patch(color=cs.GAIN, label=gain), Patch(color=ZERO, label="淺灰＝接近 0"), Patch(color=cs.LOSS, label=loss)]
    fig.legend(handles=handles, loc="center left", bbox_to_anchor=(0.03, 1 - y_inch / fig.get_figheight()),
               ncols=3, frameon=False, fontsize=9)


# ---------- 四張圖 ----------
def equity(res: dict, spec: dict, path: Path):
    n, b, cap, p = res["nav"], res["bench_nav"], spec["capital"], res["portfolio"]
    fig = _figure(7.0, "累積淨值與回撤", spec)
    ax, ax2 = _axes(fig, 0.7, 3.6, left=0.11, width=0.85), _axes(fig, 4.5, 1.6, left=0.11, width=0.85)
    for s, color, lw, label in ((n, cs.MINE, 2, "我的組合"), (b, cs.BENCH, 1.5, f"基準 {spec['benchmark']}")):
        ax.plot(s * cap, color=color, lw=lw, label=label)
        ax2.plot(cs.drawdown(s) * 100, color=color, lw=1.2)
    ax.set_ylabel("淨值（虛擬美元）")
    ax.yaxis.set_major_formatter(lambda v, _: f"{v:,.0f}")
    low, high = min(n.min(), b.min()) * cap, max(n.max(), b.max()) * cap
    ax.set_ylim(max(0, low - 0.32 * (high - low)), high + 0.2 * (high - low))  # 上下留位置給回撤的標籤
    ax2.set_ylabel("回撤（%）")
    for x in (ax, ax2):
        x.grid(axis="y", alpha=0.25)
        _dates(x, n.index)
    ax.tick_params(labelbottom=False)
    if p["max_drawdown"] < 0:
        peak, trough = pd.Timestamp(p["drawdown_peak"]), pd.Timestamp(p["drawdown_trough"])
        for day, text, dy in ((peak, f"最大回撤的高點\n{p['drawdown_peak']}", 30),
                              (trough, f"低點 {p['drawdown_trough']}\n{p['max_drawdown']:.1%}", -36)):
            where = (day - n.index[0]) / (n.index[-1] - n.index[0])
            ax.plot(day, n[day] * cap, "o", color=cs.INK, ms=5, zorder=5)
            ax.annotate(text, (day, n[day] * cap), xytext=(0, dy), textcoords="offset points", fontsize=8.5,
                        color=cs.INK, va="center", ha="left" if where < 0.12 else "right" if where > 0.88 else "center",
                        arrowprops={"arrowstyle": "-", "color": cs.MUTED, "lw": 0.7},
                        bbox={"fc": "white", "ec": "none", "alpha": 0.85, "pad": 1.5})
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncols=2, frameon=False, fontsize=9, borderaxespad=0.2)
    cs.save(fig, path)


def dashboard(res: dict, spec: dict, m: pd.Series, bm: pd.Series, path: Path):
    n, b, p, q = res["nav"], res["bench_nav"], res["portfolio"], res["benchmark"]
    name = f"基準 {spec['benchmark']}"
    diff, total = grid(m) - grid(bm), yearly(m) - yearly(bm)
    heat_h = 0.36 * len(diff)
    top_heat = 7.55
    fig = _figure(top_heat + heat_h + 1.1, "投資組合回測總覽", spec, f"組合：{spec['portfolio']}" if len(spec["portfolio"]) <= 90
                  else f"組合：{spec['portfolio'][:87]}...")

    ax = _axes(fig, 1.35, 3.3)
    fig.text(0.04, 1 - 0.98 / fig.get_figheight(), "累積報酬", fontsize=12, color=cs.INK)
    ax.plot(n, color=cs.MINE, lw=1.8, label=f"我的組合 {p['total_return']:+.1%}")
    ax.plot(b, color=cs.BENCH, lw=1.4, label=f"{name} {q['total_return']:+.1%}")
    _growth_scale(ax, [n, b])
    _dates(ax, n.index)
    ax.tick_params(axis="y", which="minor", left=False)
    ax.legend(frameon=False, loc="upper left", fontsize=9)

    fig.text(0.04, 1 - 5.2 / fig.get_figheight(), "風險與報酬指標", fontsize=12, color=cs.INK)
    t = _axes(fig, 5.32, 1.25, left=0.04, width=0.92)
    t.set_axis_off()
    t.set_xlim(0, 1)
    t.set_ylim(0, 1)
    xs = [0.265, 0.365, 0.52, 0.62, 0.72, 0.80, 0.87, 0.99]  # 每欄的右緣
    heads = ["累積報酬", "年化報酬", "與基準年化差異\n（百分點）", "年化波動", "最大回撤", "Sharpe\n（rf=0）", "Beta", "每月贏\n基準比例"]
    mine = [f"{p['total_return']:+.1%}", f"{p['cagr']:+.1%}", _num((p["cagr"] - q["cagr"]) * 100),
            f"{p['volatility']:.1%}", f"{p['max_drawdown']:.1%}", f"{p['sharpe_rf0']:.2f}", f"{beta(n, b):.2f}",
            f"{res['months_beating_benchmark']:.0%}"]
    base = [f"{q['total_return']:+.1%}", f"{q['cagr']:+.1%}", "—", f"{q['volatility']:.1%}",
            f"{q['max_drawdown']:.1%}", f"{q['sharpe_rf0']:.2f}", f"{beta(b, b):.2f}", "—"]
    for x, head in zip(xs, heads):
        t.text(x, 0.82, head, ha="right", va="center", fontsize=8.5, color=cs.MUTED, linespacing=1.3)
    t.add_patch(Rectangle((0, 0.34), 1, 0.28, color="#f4f4f2", lw=0))
    for y, label, color, values in ((0.48, "我的組合", cs.MINE, mine), (0.18, name, cs.BENCH, base)):
        t.add_patch(Rectangle((0.005, y - 0.055), 0.012, 0.11, color=color, lw=0))
        t.text(0.025, y, label, va="center", fontsize=10, color=cs.INK)
        for x, value in zip(xs, values):
            t.text(x, y, value, ha="right", va="center", fontsize=10, color=cs.INK)
    note = "Beta＝組合日報酬對基準日報酬的斜率。"
    if (n.index[-1] - n.index[0]).days < 365:
        note += "期間不到一年，年化是推算的，很不準。"
    fig.text(0.04, 1 - 6.68 / fig.get_figheight(), note, fontsize=8, color=cs.MUTED)

    fig.text(0.04, 1 - 7.0 / fig.get_figheight(), f"逐月差異：組合月報酬 − {name} 月報酬（百分點）",
             fontsize=12, color=cs.INK)
    _color_legend(fig, 7.22, "藍＝組合贏", "橘＝組合輸")
    _heat(_axes(fig, top_heat + 0.2, heat_h, left=0.08, width=0.89), diff, total, partial_months(n, m))
    fig.text(0.04, 0.62 / fig.get_figheight(), "*＝不滿一個月（或那一年不滿一年）。全年＝兩邊各自把月報酬連乘後相減。",
             fontsize=8, color=cs.MUTED)
    cs.save(fig, path)


def monthly(res: dict, spec: dict, m: pd.Series, path: Path):
    cells = grid(m)
    heat_h = 0.38 * len(cells)
    fig = _figure(heat_h + 2.1, "我的組合：每月報酬（%）", spec)
    _color_legend(fig, 0.68, "藍＝賺", "橘＝賠")
    _heat(_axes(fig, 1.15, heat_h, left=0.08, width=0.89), cells, yearly(m), partial_months(res["nav"], m))
    fig.text(0.04, 0.62 / fig.get_figheight(), "*＝不滿一個月（或那一年不滿一年）。月報酬不含第一天的買進成本。",
             fontsize=8, color=cs.MUTED)
    cs.save(fig, path)


def holdings(res: dict, spec: dict, px: pd.DataFrame, path: Path):
    """px 是回測期間各檔的收盤價。每檔一小格（藍），灰線是基準；下面是期間報酬長條。"""
    growth, bench = px / px.iloc[0], res["bench_nav"]  # 基準跟總覽圖同一條，不另外算
    name = f"基準 {spec['benchmark']}"
    cols = min(3, px.shape[1])
    rows = -(-px.shape[1] // cols)
    final = pd.Series({**(growth.iloc[-1] - 1).to_dict(), name: res["benchmark"]["total_return"]}).sort_values(ascending=False)
    line_h, bar_h = 2.2 * rows, 0.3 * len(final)
    fig = _figure(1.45 + line_h + 0.75 + bar_h + 0.9, "各檔表現", spec,
                  f"藍線＝該檔，只看股價（不含交易成本和股利）。灰線＝{name}，跟總覽圖一樣，已扣買進成本。")
    gap, width = 0.05, (0.88 - 0.05 * (cols - 1)) / cols
    lines = [*(growth[t] for t in px.columns), bench]
    first_ax = None
    for i, t in enumerate(px.columns):
        row, col = divmod(i, cols)
        height = fig.get_figheight()
        ax = fig.add_axes([0.09 + col * (width + gap), 1 - (1.2 + 2.2 * row + 1.55) / height, width, 1.55 / height],
                          sharey=first_ax)
        ax.plot(bench, color=cs.BENCH, lw=1)
        ax.plot(growth[t], color=cs.MINE, lw=1.6)
        ax.set_title(f"{t}  {growth[t].iloc[-1] - 1:+.1%}", fontsize=10, color=cs.INK)
        if first_ax is None:
            first_ax = ax
            _growth_scale(ax, lines)
        ax.grid(axis="y", alpha=0.25)
        _dates(ax, px.index, ticks=max(3, 9 // cols))
        ax.tick_params(labelsize=8, labelleft=col == 0)
        ax.tick_params(axis="y", which="minor", left=False)

    top = 1.2 + line_h + 0.35
    fig.text(0.04, 1 - top / fig.get_figheight(), "期間累積報酬", fontsize=12, color=cs.INK)
    ax = _axes(fig, top + 0.2, bar_h, left=0.16, width=0.76)
    y = np.arange(len(final))
    ax.barh(y, final * 100, color=[cs.BENCH if k == name else cs.GAIN if v >= 0 else cs.LOSS for k, v in final.items()])
    for i, v in enumerate(final):
        ax.annotate(f"{v:+.1%}", (v * 100, i), xytext=(4 if v >= 0 else -4, 0), textcoords="offset points",
                    ha="left" if v >= 0 else "right", va="center", fontsize=9, color=cs.INK)
    ax.set_yticks(y, final.index)
    ax.invert_yaxis()
    low, high = min(final.min() * 100, 0), max(final.max() * 100, 0)
    pad = (high - low) * 0.14 or 1
    ax.set_xlim(low - (pad if low < 0 else 0), high + pad)
    ax.axvline(0, color=cs.MUTED, lw=0.8)
    ax.set_xticks([])
    ax.spines[["bottom", "left"]].set_visible(False)
    ax.tick_params(length=0, labelsize=9)
    fig.text(0.04, 0.62 / fig.get_figheight(), "藍＝漲，橘＝跌，灰＝基準。", fontsize=8, color=cs.MUTED)
    cs.save(fig, path)


def draw_all(res: dict, spec: dict, px: pd.DataFrame, m: pd.Series, bm: pd.Series, out: Path):
    if not cs.setup():
        print("提醒：這台電腦找不到中文字型，圖上的中文會變方框。請裝 Noto Sans CJK TC 再重跑。")
    equity(res, spec, out / "equity.png")
    dashboard(res, spec, m, bm, out / "dashboard.png")
    monthly(res, spec, m, out / "monthly.png")
    holdings(res, spec, px, out / "holdings.png")
