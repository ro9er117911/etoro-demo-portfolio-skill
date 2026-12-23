"""所有圖共用的字型、顏色和小工具。

顏色固定：我的組合藍、基準灰。賺賠用藍（賺）、橘（賠），不用紅綠，因為台灣和美國的紅綠意思相反。
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402

MINE, BENCH, GAIN, LOSS, INK, MUTED = "#1f6fb4", "#7f7f7f", "#1f6fb4", "#d9730d", "#222222", "#666666"
FONTS = ["PingFang TC", "Heiti TC", "Microsoft JhengHei", "Noto Sans CJK TC", "Noto Sans TC", "Source Han Sans TC",
         "Arial Unicode MS", "WenQuanYi Zen Hei"]


def setup() -> bool:
    """設定中文字型。回傳有沒有找到；沒有的話圖上的中文會變方框，呼叫端要提醒使用者。"""
    have = {f.name for f in font_manager.fontManager.ttflist}
    found = [f for f in FONTS if f in have]
    plt.rcParams["font.family"] = [*found, "sans-serif"]
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["axes.spines.top"] = plt.rcParams["axes.spines.right"] = False
    return bool(found)


def drawdown(nav):
    """從到目前為止的最高點往下跌多少（0 或負數）。"""
    return nav / nav.cummax() - 1


def save(fig, path):
    fig.savefig(path, dpi=160, facecolor="white")
    plt.close(fig)
