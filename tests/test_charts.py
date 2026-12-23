"""圖的離線測試，用假價格，不連網。用法：~/.etoro-demo/venv/bin/python tests/test_charts.py"""
import contextlib
import io
import sys
import tempfile
from argparse import Namespace
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "etoro-demo-portfolio" / "scripts"))
import chart_style  # noqa: E402
import charts  # noqa: E402
import portfolio as pf  # noqa: E402

FILES = ["equity.png", "dashboard.png", "monthly.png", "holdings.png"]


def fake(n, k, fixed=None):
    idx = pd.bdate_range("2012-01-16", periods=n)
    r = np.random.default_rng(2).normal(0.0006, 0.015, (n, k))
    px = pd.DataFrame(100 * np.exp(r.cumsum(0)), index=idx, columns=[f"T{i}" for i in range(k)])
    a = Namespace(start=None, method="equal", fixed=fixed, cost_bps=15, rebalance="monthly", capital=100000)
    res = pf.run(px, px["T0"].rename("__bench__"), a)
    spec = {"portfolio": ",".join(px.columns), "benchmark": "SPY", "capital": 100000,
            "data_start": str(idx[0].date()), "data_end": str(idx[-1].date()), "readable": {"資料": "假價格"}}
    return res, spec, px.loc[res["nav"].index]


def test_每張圖都有產生():
    cases = {"單檔": (300, 1), "含現金": (300, 1, {"T0": 0.8}), "不到一年": (70, 3),
             "很多年": (3800, 4), "很多檔": (300, 14)}
    for name, case in cases.items():
        res, spec, px = fake(*case)
        with tempfile.TemporaryDirectory() as d:
            pf.draw(res, spec, px, Path(d))
            for f in FILES:
                assert (Path(d) / f).stat().st_size > 10000, (name, f)


def test_格子圖和月報酬一致():
    res, _, _ = fake(900, 3)
    m, bm = pf.month_returns(res["nav"]), pf.month_returns(res["bench_nav"])
    cells = charts.grid(m)
    assert cells.count().sum() == len(m)
    for day, value in m.items():
        assert cells.loc[day.year, day.month] == value
    diff = (cells - charts.grid(bm)).stack().dropna()
    assert abs((diff > 0).mean() - res["months_beating_benchmark"]) < 1e-12
    for year, value in charts.yearly(m).items():
        assert abs(np.prod(1 + m[m.index.year == year]) - 1 - value) < 1e-12


def test_不滿一個月要標():
    def marks(start, end):
        nav = pd.Series(1.0, index=pd.bdate_range(start, end))
        return charts.partial_months(nav, pf.month_returns(nav))

    assert marks("2024-01-15", "2024-03-15") == {(2024, 1), (2024, 3)}
    assert marks("2024-01-31", "2024-03-29") == set()  # 1 月最後一天才買，一月沒有格子


def test_沒有中文字型要提醒():
    res, spec, px = fake(100, 2)
    real = chart_style.FONTS
    chart_style.FONTS = ["沒有這個字型"]
    try:
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            pf.draw(res, spec, px, Path(d))
        assert "中文字型" in out.getvalue()
    finally:
        chart_style.FONTS = real
        chart_style.setup()


if __name__ == "__main__":
    tests = [(k, v) for k, v in list(globals().items()) if k.startswith("test_")]
    for name, f in tests:
        f()
        print("通過", name)
    print(f"{len(tests)} 項全部通過")
