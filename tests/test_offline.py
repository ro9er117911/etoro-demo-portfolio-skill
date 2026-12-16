"""離線測試，不用金鑰、不連網。用法：~/.etoro-demo/venv/bin/python tests/test_offline.py"""
import os
import sys
import tempfile
from argparse import Namespace
from pathlib import Path

import numpy as np
import pandas as pd

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "etoro-demo-portfolio" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import etoro_client as etoro  # noqa: E402
import portfolio as pf  # noqa: E402


def stops(f, *a):
    try:
        f(*a)
    except SystemExit as e:
        return str(e)
    raise AssertionError("應該要停止，但沒有停")


def fake_prices(n=400, k=3, seed=1):
    idx = pd.bdate_range("2023-01-02", periods=n)
    r = np.random.default_rng(seed).normal(0.0005, [0.01, 0.02, 0.03][:k], (n, k))
    return pd.DataFrame(100 * np.exp(r.cumsum(0)), index=idx, columns=list("ABC")[:k])


def test_只准三個網址():
    assert etoro.is_allowed(etoro.SEARCH_PATH) and etoro.is_allowed(etoro.DEMO_PNL_PATH)
    assert etoro.is_allowed(etoro.CANDLES_PATH.format(3000))
    for bad in ("/api/v1/trading/info/real/pnl", "/api/v2/trading/execution/demo/orders", "/api/v2/trading/execution/orders",
                "/api/v1/trading/info/demo/pnl/../../real/pnl", "/api/v1/market-data/search/x", "/api/v1/me"):
        assert not etoro.is_allowed(bad), bad
        assert "拒絕" in stops(etoro.get, {}, bad)


def test_程式碼沒有送單():
    for f in SCRIPTS.glob("*.py"):
        text = f.read_text(encoding="utf-8").lower()
        for word in ("requests.post", "requests.request", "requests.put", "requests.delete", "/execution/", '"post"'):
            assert word not in text, (f.name, word)


def test_不是demo就停():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / ".env"
        os.environ["ETORO_ENV_FILE"] = str(p)
        p.write_text("ETORO_API_KEY=a\nETORO_USER_KEY=b\nETORO_ENV=real\n")
        assert "demo" in stops(etoro.load_env)
        p.write_text("ETORO_API_KEY=a\nETORO_USER_KEY=\nETORO_ENV=demo\n")
        assert "ETORO_USER_KEY" in stops(etoro.load_env)
        p.write_text("ETORO_API_KEY=你的金鑰\nETORO_USER_KEY=b\nETORO_ENV=demo\n", encoding="utf-8")
        assert "ETORO_API_KEY" in stops(etoro.load_env)
        p.write_text("ETORO_API_KEY=a\nETORO_USER_KEY=b\nETORO_ENV=demo\n", encoding="utf-8-sig")  # 記事本的 BOM
        assert etoro.load_env()["ETORO_API_KEY"] == "a"


def test_錯誤訊息不會印出金鑰():
    class Reply:
        headers = {}

        def __init__(self, code):
            self.status_code, self.text = code, "x-api-key: SECRET"

        def json(self):
            raise ValueError("SECRET")

    env, real = {"ETORO_API_KEY": "SECRET", "ETORO_USER_KEY": "SECRET"}, etoro.requests.get
    try:
        for code in (200, 302, 401, 403, 404, 500):  # 200 但不是 JSON＝維護頁
            etoro.requests.get = lambda *a, **k: Reply(code)
            assert "SECRET" not in stops(etoro.get, env, etoro.SEARCH_PATH), code
    finally:
        etoro.requests.get = real


def test_格式不對要停():
    real = etoro.get
    try:
        for reply in ([], {}, {"items": None}, {"items": [{}]}, {"candles": [{}]}, {"candles": [{"candles": [{"close": 1}]}]}):
            etoro.get = lambda *a, **k: reply
            assert "格式" in stops(etoro.find_instrument, {}, "SPY"), reply
            assert "格式" in stops(etoro._candles, {}, 1), reply
        etoro.get = lambda *a, **k: {"items": []}
        assert "查不到" in stops(etoro.find_instrument, {}, "SPY")
    finally:
        etoro.get = real


def test_讀懂比例():
    assert pf.parse_portfolio("gen:25, ftnt:75", "equal") == (["GEN", "FTNT"], {"GEN": 0.25, "FTNT": 0.75})
    assert pf.parse_portfolio("SPY:80,CASH:20", "equal") == (["SPY"], {"SPY": 0.8})
    assert pf.parse_portfolio("A,B", "invvol") == (["A", "B"], None)
    for bad in ("A:50,B:40", "A:50,B", "A,A", "A:x,B:50", "CASH:100", "A:150,B:-50", "A,CASH", "A:nan,B:50", "A:50:50", "A:,B:100", ":50,B:50"):
        stops(pf.parse_portfolio, bad, "equal")
    stops(pf.parse_portfolio, "A:50,B:50", "invvol")
    assert pf.parse_portfolio("gen : 25， ftnt：75", "equal") == (["GEN", "FTNT"], {"GEN": 0.25, "FTNT": 0.75})
    assert pf.parse_portfolio("A、B", "equal") == (["A", "B"], None)


def test_手算對得上():
    idx = pd.to_datetime(["2024-01-30", "2024-01-31", "2024-02-01", "2024-02-02"])
    px = pd.DataFrame({"A": [100, 110, 110, 121.0], "B": [100, 100, 100, 100.0]}, index=idx)
    # 不調整、不算成本：0.5×1.21 + 0.5
    assert abs(pf.simulate(px, 0, "none", 0).iloc[-1] - 1.105) < 1e-12
    # 2/1 調回一半一半：1.05 × (0.5×1.1 + 0.5)
    assert abs(pf.simulate(px, 0, "monthly", 0).iloc[-1] - 1.1025) < 1e-12
    # 成本 1%：買進扣 1%；2/1 調整時買賣金額是 2×|0.5×T − 0.55×0.99| = 0.0495，其中 T = 1.05×0.99
    t = 1.05 * 0.99
    t2 = t - 0.01 * (abs(0.5 * t - 0.55 * 0.99) + abs(0.5 * t - 0.5 * 0.99))
    assert abs(pf.simulate(px, 0, "monthly", 0.01).iloc[-1] - t2 * 1.05) < 1e-12
    # 八成 A、兩成現金
    assert abs(pf.simulate(px[["A"]], 0, "none", 0, fixed={"A": 0.8}).iloc[-1] - (0.8 * 1.21 + 0.2)) < 1e-12


def test_不偷看未來():
    px = fake_prices()
    full = pf.simulate(px, 61, "monthly", 0.0015, "invvol")
    changed = px.copy()
    changed.iloc[300:] *= np.linspace(1, 5, 100)[:, None] * [1, 0.2, 3]
    again = pf.simulate(changed, 61, "monthly", 0.0015, "invvol")
    assert np.allclose(full.iloc[:300 - 61], again.iloc[:300 - 61], atol=1e-14)
    w = pf.target_weights(px, 200, "invvol", None)
    assert abs(w.sum() - 1) < 1e-12 and w[0] > w[1] > w[2]  # 晃得越小，分越多


def test_配置加起來等於本金():
    px = fake_prices()
    for method, fixed, cash in (("equal", None, 0), ("invvol", None, 0), ("equal", {"A": 0.5, "B": 0.2, "C": 0.1}, 20000)):
        a = Namespace(start=None, method=method, fixed=fixed, cost_bps=15, rebalance="monthly", capital=100000)
        res = pf.run(px, px["A"].rename("__bench__"), a)
        assert abs(res["alloc"]["usd"].sum() + res["cash_usd"] - 100000) < 1e-6
        assert abs(res["cash_usd"] - cash) < 1e-6


def test_價格接法():
    d = pd.to_datetime
    main = pd.Series([1, 2, 3, 4.0], index=d(["2025-09-30", "2025-10-01", "2025-10-02", "2025-10-03"]))
    rth = pd.Series([9, 20, 30.0], index=d(["2025-09-30", "2025-10-01", "2025-10-03"]))
    out = etoro.splice(main, rth, pd.Timestamp("2025-10-03"))
    assert out.to_list() == [1, 20]  # 9/30 用一般；10/1 用 RTH；10/2 沒有 RTH，跳過；10/3 是今天，不用
    none = pd.Series(dtype=float)
    assert etoro.splice(main, none, pd.Timestamp("2025-10-03")).to_list() == [1, 2, 3]  # 沒有 .RTH 的股票


def test_第一個月也要算():
    idx = pd.bdate_range("2024-01-15", "2024-03-29")
    nav = pd.Series(1.0, index=idx)
    nav[idx >= "2024-01-25"] = 0.7  # 第一個月（不完整）跌 30%
    assert abs(pf.stats(nav + np.linspace(0, 1e-9, len(nav)))["worst_month"] + 0.3) < 1e-6
    late = pd.Series([1, 1.1, 1.21], index=pd.to_datetime(["2024-01-31", "2024-02-29", "2024-03-29"]))
    assert len(pf.month_returns(late)) == 2  # 1/31 收盤才買，一月不算


def test_期間變短要說():
    s = {"OLD": fake_prices()["A"], "NEW": fake_prices()["B"].iloc[320:]}
    a = Namespace(start=None, method="equal")
    first, last = s["NEW"].index[0], s["NEW"].index[-1]
    got = pf.notes(s, first, first, last, a)
    assert "NEW" in got[0] and "不到一年" in got[1]
    assert pf.notes({"OLD": s["OLD"]}, s["OLD"].index[0], s["OLD"].index[0], s["OLD"].index[-1], a) == []
    a = Namespace(start=None, method="invvol")
    assert "60 個交易日" in pf.notes({"OLD": s["OLD"]}, s["OLD"].index[0], s["OLD"].index[61], s["OLD"].index[-1], a)[0]


def test_價格不動要停():
    px = fake_prices()
    px["B"] = 10.0
    assert "B" in stops(pf.target_weights, px, 100, "invvol", None)


if __name__ == "__main__":
    tests = [(k, v) for k, v in list(globals().items()) if k.startswith("test_")]
    for name, f in tests:
        f()
        print("通過", name)
    print(f"{len(tests)} 項全部通過")
