"""回測一個投資組合，並把 10 萬美元（虛擬）照同一套規則分好。只讀資料，不下單。

股價預設從 Yahoo Finance 抓，不用金鑰。--source etoro 改用 eToro API（選用，要金鑰）。

用法：
  portfolio.py check
  portfolio.py backtest --portfolio GEN:25,FTNT:25,QLYS:25,PANW:25 --rebalance monthly
  portfolio.py backtest --portfolio AAPL,MSFT,KO --method invvol --start 2024-01-01 --benchmark SPY
輸出（--out 資料夾）：report.md、equity.png、dashboard.png、monthly.png、holdings.png、allocation.csv、result.json
計算方法寫在 ../references/method.md。
"""
from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

import etoro_client as etoro
import yahoo_client as yahoo

VOL_DAYS = 60  # 反波動：看調整日之前 60 個交易日
CASH = "CASH"
DEFAULT_YEARS = 4  # 沒說開始日期時，往回看幾年（只用在 Yahoo；eToro 本來就只給約 4 年）
SOURCES = {"yahoo": yahoo, "etoro": etoro}


# ---------- 讀懂輸入 ----------
def parse_portfolio(text: str, method: str) -> tuple[list[str], dict | None]:
    """'GEN:25,FTNT:75' → 固定比例；'GEN,FTNT' → 交給 method。回傳 (代號, 比例或 None)。"""
    text = unicodedata.normalize("NFKC", text).replace("、", ",").upper()  # 全形逗號、冒號也看得懂
    parts = [[x.strip() for x in p.split(":")] for p in text.split(",") if p.strip()]
    has_weight = [len(p) > 1 for p in parts]
    if any(len(p) > 2 or not all(p) for p in parts):
        sys.exit("--portfolio 看不懂。寫法是 GEN:25,FTNT:75 或 GEN,FTNT。")
    if not parts or (any(has_weight) and not all(has_weight)):
        sys.exit("--portfolio 要嘛每一檔都寫比例（GEN:25,FTNT:75），要嘛都不寫（GEN,FTNT）。")
    names = [p[0] for p in parts]
    if len(set(names)) != len(names):
        sys.exit("代號重複了。")
    if not any(has_weight):
        if CASH in names:
            sys.exit("要放現金就請每一檔都寫比例，例如 SPY:80,CASH:20。")
        return names, None
    if method != "equal":
        sys.exit("已經寫了比例，就不能再用 --method。")
    try:
        w = {n: float(x) / 100 for n, x in parts}
    except ValueError:
        sys.exit("比例要是數字，例如 GEN:25。")
    if not all(0 < x <= 1 for x in w.values()) or abs(sum(w.values()) - 1) > 1e-4:
        sys.exit(f"比例要大於 0，而且加起來等於 100。現在是 {sum(w.values()) * 100:g}。不夠的部分可以寫 CASH。")
    tickers = [n for n in names if n != CASH]
    if not tickers:
        sys.exit("至少要有一檔股票或 ETF。")
    return tickers, {t: w[t] for t in tickers}


# ---------- 計算 ----------
def target_weights(px: pd.DataFrame, i: int, method: str, fixed: dict | None) -> np.ndarray:
    """第 i 天要調成的比例。反波動只看第 i 天以前的價格，不偷看未來。"""
    if fixed:
        return np.array([fixed[t] for t in px.columns])
    if method == "equal":
        return np.full(px.shape[1], 1 / px.shape[1])
    vol = px.iloc[i - VOL_DAYS - 1:i].pct_change().std().to_numpy()
    if not (vol > 0).all():
        sys.exit(f"{px.columns[~(vol > 0)][0]} 有一段 {VOL_DAYS} 天價格完全沒動，反波動算不出來。請改用平均分，或自己寫比例。")
    return (1 / vol) / (1 / vol).sum()


def rebalance_days(index: pd.DatetimeIndex, rule: str) -> set[int]:
    if rule == "none":
        return set()
    p = index.to_period("M" if rule == "monthly" else "Q")
    return {i for i in range(1, len(index)) if p[i] != p[i - 1]}


def simulate(px: pd.DataFrame, first: int, rule: str, cost: float, method="equal", fixed=None) -> pd.Series:
    """從第 first 天收盤買進，投入 1 元，回傳每天的總值。沒投入的比例是現金，報酬 0。"""
    p, days = px.to_numpy(), rebalance_days(px.index, rule)
    w = target_weights(px, first, method, fixed)
    total = 1 - cost * w.sum()
    hold, cash = w * total, (1 - w.sum()) * total
    nav = [total]
    for i in range(first + 1, len(px)):
        hold = hold * p[i] / p[i - 1]
        if i in days:
            total = hold.sum() + cash
            w = target_weights(px, i, method, fixed)
            total -= cost * np.abs(w * total - hold).sum()
            hold, cash = w * total, (1 - w.sum()) * total
        nav.append(hold.sum() + cash)
    return pd.Series(nav, index=px.index[first:])


def month_returns(nav: pd.Series) -> pd.Series:
    """每月報酬。頭尾兩個月可能不滿一個月，也算進去。"""
    last = nav.resample("ME").last().dropna()
    r = last / last.shift(fill_value=nav.iloc[0]) - 1
    return r if nav.index[1] <= last.index[0] else r.iloc[1:]  # 月底最後一天才買，那個月不算


def stats(nav: pd.Series) -> dict:
    """nav 從 1 元開始算（第一天已扣買進成本）。"""
    r = nav.pct_change().dropna()
    years = (nav.index[-1] - nav.index[0]).days / 365.25
    vol = r.std() * np.sqrt(len(r) / years)
    cagr = nav.iloc[-1] ** (1 / years) - 1
    dd = nav / nav.cummax() - 1
    year = (nav.shift(-252) / nav - 1).dropna()
    out = {"total_return": nav.iloc[-1] - 1, "cagr": cagr, "volatility": vol,
           "sharpe_rf0": r.mean() * (len(r) / years) / vol,
           "max_drawdown": dd.min(), "drawdown_peak": str(nav[:dd.idxmin()].idxmax().date()),
           "drawdown_trough": str(dd.idxmin().date()), "worst_month": month_returns(nav).min()}
    if len(year) >= 60:
        out["one_year_loss_share"], out["one_year_worst"] = float((year < 0).mean()), year.min()
    return {k: v if isinstance(v, str) else float(v) for k, v in out.items()}


def run(px: pd.DataFrame, bench: pd.Series, a) -> dict:
    """px、bench 已對齊日期。回傳報告需要的全部數字。"""
    need = VOL_DAYS + 1 if a.method == "invvol" else 0
    start = pd.Timestamp(a.start) if a.start else px.index[0]
    first = max(int(px.index.searchsorted(start)), need)
    if len(px) - first < 60:
        sys.exit("可用的資料不到 60 個交易日，太短，不回測。請把開始日期往前調。")
    cost = a.cost_bps / 10000
    nav = simulate(px, first, a.rebalance, cost, a.method, a.fixed)
    bnav = simulate(bench.to_frame(), first, "none", cost)
    m, bm = month_returns(nav), month_returns(bnav)
    last_w = target_weights(px, len(px), a.method, a.fixed)
    price = px.iloc[-1].to_numpy()
    alloc = pd.DataFrame({"ticker": px.columns, "weight": last_w, "usd": last_w * a.capital,
                          "price": price, "units": last_w * a.capital / price})
    ret = px.iloc[first:].pct_change().dropna()
    corr = ret.corr().to_numpy()[np.triu_indices(px.shape[1], 1)]
    return {"nav": nav, "bench_nav": bnav, "portfolio": stats(nav), "benchmark": stats(bnav),
            "months_beating_benchmark": float((m > bm).mean()), "alloc": alloc,
            "cash_usd": float(a.capital * (1 - last_w.sum())),
            "avg_corr": float(corr.mean()) if len(corr) else None}


# ---------- 報告 ----------
def yahoo_url(ticker: str) -> str:
    return f"https://finance.yahoo.com/quote/{ticker}/history/"


def pct(x: float) -> str:
    return f"{x:+.1%}"


def verdict(p: dict, b: dict) -> str:
    gain = "賺得比較多" if p["cagr"] > b["cagr"] else "賺得沒有比較多"
    risk = "跌得比較深" if p["max_drawdown"] < b["max_drawdown"] else "跌得沒有比較深"
    return f"這段期間，這個組合比基準{gain}，最慘的時候也{risk}。"


def build_report(res: dict, spec: dict, insts: list[dict]) -> str:
    p, b, cap = res["portfolio"], res["benchmark"], spec["capital"]
    rows = [("總報酬", "total_return"), ("年化報酬（平均一年）", "cagr"), ("年化波動（晃多大）", "volatility"),
            ("最大回撤（從高點往下）", "max_drawdown"), ("最差的一個月", "worst_month")]
    if "one_year_worst" in p and "one_year_worst" in b:
        rows += [("任選一天買、抱一年：最差", "one_year_worst"), ("任選一天買、抱一年：虧錢的比例", "one_year_loss_share")]
    fmt = {"volatility", "one_year_loss_share"}
    L = ["# 投資組合回測與 10 萬美元模擬配置" if cap == 100000 else "# 投資組合回測與模擬配置", "",
         "> 金額是虛擬的。這是照規則算出來的模擬配置，不是個人投資建議，也沒有下單。", "",
         "## 1. 這次算的是什麼", ""]
    L += [f"- {k}：{v}" for k, v in spec["readable"].items()]
    L += [f"- **注意：{x}**" for x in spec["notes"]]
    L += ["", "## 2. 回測結果", "", verdict(p, b), "", f"| | 這個組合 | 基準 {spec['benchmark']} |", "|---|---|---|"]
    for name, k in rows:
        f = (lambda x: f"{x:.1%}") if k in fmt else pct
        L.append(f"| {name} | {f(p[k])} | {f(b[k])} |")
    L += [f"| Sharpe（每承擔一分晃動換到多少報酬，無風險利率當 0） | {p['sharpe_rf0']:.2f} | {b['sharpe_rf0']:.2f} |", "",
          f"- 最大回撤發生在 {p['drawdown_peak']} 到 {p['drawdown_trough']}。",
          f"- 有 {res['months_beating_benchmark']:.0%} 的月份贏過基準。", "", "![累積淨值與回撤](equity.png)", "",
          "![回測總覽](dashboard.png)", "", "![每月報酬](monthly.png)", "", "![各檔表現](holdings.png)", "",
          f"## 3. {cap:,.0f} 美元（虛擬）怎麼分", "", "| 代號 | 名稱 | 比例 | 金額（美元） | 參考價 | 約幾股 |", "|---|---|---|---|---|---|"]
    name = {i["ticker"]: i["name"] for i in insts}
    for r in res["alloc"].itertuples():
        L.append(f"| {r.ticker} | {name[r.ticker]} | {r.weight:.1%} | {r.usd:,.2f} | {r.price:,.2f} | {r.units:,.4f} |")
    if res["cash_usd"] > 0.005:
        L.append(f"| 現金 | | {res['cash_usd'] / cap:.1%} | {res['cash_usd']:,.2f} | | |")
    L += ["", f"參考價是 {spec['data_end']} 的收盤價，不是現在的價格。", "", "## 4. 先想好能不能承受", "",
          f"- 如果歷史上最慘的那段重來一次，{cap:,.0f} 美元大約會少 {-p['max_drawdown'] * cap:,.0f} 美元。",
          f"- 如果最差的那個月重來一次，大約會少 {max(-p['worst_month'], 0) * cap:,.0f} 美元。"]
    if res["alloc"]["weight"].max() > 0.4:
        L.append(f"- 太集中：{res['alloc'].loc[res['alloc']['weight'].idxmax(), 'ticker']} 超過 40%。")
    if res["avg_corr"] is not None and res["avg_corr"] > 0.5:
        L.append(f"- 這幾檔常常一起漲跌（平均相關係數 {res['avg_corr']:.2f}，超過 0.5），分散的效果有限。")
    L += ["", "## 5. 這份結果不能證明什麼", "",
          "- 股票是用今天的眼光挑的，又都活到今天，所以回測會偏好看。",
          f"- 這次只有 {spec['years']:.1f} 年，可能沒遇過大崩盤。{spec['limit']}",
          "- 價格沒有加回股利；組合和基準都一樣沒有加。",
          f"- 交易成本用每次買賣金額的 {spec['cost_bps']:g} 個基點（{spec['cost_bps'] / 100:g}%）估計，是假設值，不是你帳戶的實際費率。",
          "- 過去的結果不保證未來。", "",
          "## 6. 自己查股價（Yahoo Finance）", "", "| 代號 | 每日股價 |", "|---|---|"]
    L += [f"| {t} | {yahoo_url(t)} |" for t in dict.fromkeys([i["ticker"] for i in insts] + [spec["benchmark"]])]
    L += ["", "點進去看「Close」那一欄。「Adj Close」有加回股利，這裡沒有用。", ""]
    return "\n".join(L)


def draw(res: dict, spec: dict, px: pd.DataFrame, out: Path):
    """畫圖（equity、dashboard、monthly、holdings）。px 是回測期間各檔收盤價。"""
    import charts  # 用到才載入 matplotlib

    charts.draw_all(res, spec, px, month_returns(res["nav"]), month_returns(res["bench_nav"]), out)


def notes(series: dict, common: pd.Timestamp, first: pd.Timestamp, last: pd.Timestamp, a) -> list[str]:
    """期間跟使用者想的不一樣時，說清楚為什麼。"""
    out, week = [], pd.Timedelta(days=7)
    begin = {t: s.index[0] for t, s in series.items()}
    late = max(begin, key=begin.get)
    # 每檔都只給約 1000 筆，起點本來就會差幾週；差 90 天以上才算「這一檔太新」
    if begin[late] > min(begin.values()) + pd.Timedelta(days=90) and (not a.start or begin[late] > a.start + week):
        out.append(f"{late} 的資料從 {begin[late].date()} 才開始，所以全部都只能從那時算起。")
    elif a.start and common > a.start + week:
        out.append(f"想從 {a.start.date()} 開始，但 {SOURCES[a.source].NAME} 的資料最早只到 {common.date()}。")
    if a.method == "invvol" and first > max(common, a.start or common) + week:
        out.append(f"反波動要先看 {VOL_DAYS} 個交易日的波動，所以 {first.date()} 才開始買。")
    if (last - first).days < 365:
        out.append("期間不到一年。年化報酬是推算的，很不準，請看總報酬。")
    return out


# ---------- 指令 ----------
def day(text: str) -> pd.Timestamp:
    try:
        return pd.Timestamp(pd.to_datetime(text, format="%Y-%m-%d"))
    except ValueError:
        raise argparse.ArgumentTypeError(f"日期要寫成 2024-01-01，現在是 {text}") from None


def cmd_check(a):
    if a.source == "yahoo":
        last = yahoo.find_instrument({}, "SPY")["close"]
        print(f"Yahoo Finance：可以用。SPY 最新收盤 {last.index[-1].date()}：{last.iloc[-1]:,.2f} 美元")
        print(f"自己對照：{yahoo_url('SPY')}")
        return
    env = etoro.load_env()
    etoro.find_instrument(env, "SPY")
    print("市場資料 Read：可以用")
    etoro.get(env, etoro.DEMO_PNL_PATH)
    print("交易 – 模擬 Read：可以用")
    print("請自己到 eToro 網頁確認：金鑰沒有勾「交易 – 真實」。程式看不出來。")


def window(series: dict, bench: pd.Series, a) -> tuple[dict, pd.Series]:
    """Yahoo 會給幾十年的資料。沒說開始日期就只看最近 DEFAULT_YEARS 年；反波動多留前面的日子算波動。"""
    end = min(s.index[-1] for s in [*series.values(), bench])
    if a.end:
        end = min(end, a.end)
    if a.start is None:
        a.start = end - pd.DateOffset(years=DEFAULT_YEARS)
    lo = a.start - pd.Timedelta(days=2 * VOL_DAYS) if a.method == "invvol" else a.start
    cut = {t: s[s.index >= lo] for t, s in series.items()}
    empty = [t for t, s in {**cut, a.benchmark: bench[bench.index >= lo]}.items() if s.empty]
    if empty:
        sys.exit(f"{'、'.join(empty)} 在 {a.start.date()} 之後沒有股價。請把開始日期往前調。")
    return cut, bench[bench.index >= lo]


def cmd_backtest(a):
    tickers, a.fixed = parse_portfolio(a.portfolio, a.method)
    if not 0 < a.capital < float("inf") or not 0 <= a.cost_bps <= 1000:
        sys.exit("金額要大於 0；成本要在 0 到 1000 個基點（10%）之間。")
    if a.start and a.end and a.start >= a.end:
        sys.exit("開始日期要早於結束日期。")
    a.benchmark = a.benchmark.strip().upper()
    if not a.benchmark:
        sys.exit("--benchmark 不能是空的，例如 SPY。")
    src = SOURCES[a.source]
    env = src.load_env()
    insts = [src.find_instrument(env, t) for t in tickers]
    series = {i["ticker"]: src.daily_close(env, i) for i in insts}
    bench = series.get(a.benchmark)
    if bench is None:
        bench = src.daily_close(env, src.find_instrument(env, a.benchmark))
    if a.source == "yahoo":
        series, bench = window(series, bench, a)
    both = pd.concat([*series.values(), bench.rename("__bench__")], axis=1, sort=True).dropna()
    if a.end:
        both = both[both.index <= a.end]
    if both.empty:
        sys.exit("這些股票沒有共同的日期可以算。")
    bad = [c for c in both if not (both[c] > 0).all()]
    if bad:
        sys.exit(f"{src.NAME} 給的價格有 0 或負數（{'、'.join(bad).replace('__bench__', a.benchmark)}），不能算。")
    res = run(both[tickers], both["__bench__"], a)
    first, last = res["nav"].index[0], res["nav"].index[-1]
    how = ("照你寫的比例" if a.fixed else {"equal": "平均分", "invvol": f"反波動（過去 {VOL_DAYS} 天晃得越小，分越多）"}[a.method])
    spec = {"portfolio": a.portfolio.upper(), "method": "fixed" if a.fixed else a.method, "rebalance": a.rebalance,
            "benchmark": a.benchmark, "cost_bps": a.cost_bps, "capital": a.capital,
            "data_start": str(first.date()), "data_end": str(last.date()), "years": (last - first).days / 365.25,
            "readable": {"組合": a.portfolio.upper(), "分法": how,
                         "多久調回原比例一次": {"none": "不調", "monthly": "每月", "quarterly": "每季"}[a.rebalance],
                         "期間": f"{first.date()} 到 {last.date()}（{len(res['nav'])} 個交易日）", "比較基準": a.benchmark,
                         "資料": src.READABLE},
            "source": a.source, "limit": src.LIMIT,
            "notes": notes({**series, a.benchmark: bench}, both.index[0], first, last, a)}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    report = build_report(res, spec, insts)
    (out / "report.md").write_text(report, encoding="utf-8")
    res["alloc"].to_csv(out / "allocation.csv", index=False, encoding="utf-8-sig")
    draw(res, spec, both[tickers].loc[res["nav"].index], out)
    keep = {k: res[k] for k in ("portfolio", "benchmark", "months_beating_benchmark", "cash_usd", "avg_corr")}
    (out / "result.json").write_text(json.dumps({"spec": spec, **keep, "allocation": res["alloc"].to_dict("records")},
                                                ensure_ascii=False, indent=2), encoding="utf-8")
    print(report)
    print(f"檔案都在：{out.resolve()}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="回測投資組合，並分配 10 萬美元（虛擬）。只讀，不下單。")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="檢查抓不抓得到資料")
    c.add_argument("--source", choices=list(SOURCES), default="yahoo")
    c.set_defaults(f=cmd_check)
    p = sub.add_parser("backtest", help="回測並產生模擬配置")
    p.add_argument("--portfolio", required=True, help="GEN:25,FTNT:75 或 GEN,FTNT；現金寫 CASH:20")
    p.add_argument("--method", choices=["equal", "invvol"], default="equal", help="沒寫比例時怎麼分")
    p.add_argument("--rebalance", choices=["none", "monthly", "quarterly"], default="monthly")
    p.add_argument("--source", choices=list(SOURCES), default="yahoo", help="股價從哪裡來。yahoo 不用金鑰；etoro 要金鑰")
    p.add_argument("--start", type=day, help=f"YYYY-MM-DD，預設往回看 {DEFAULT_YEARS} 年")
    p.add_argument("--end", type=day, help="YYYY-MM-DD，預設用最新的收盤")
    p.add_argument("--benchmark", default="SPY")
    p.add_argument("--cost-bps", type=float, default=15, help="每次買賣金額的成本，1 個基點是 0.01%%（假設值）")
    p.add_argument("--capital", type=float, default=100000)
    p.add_argument("--out", default="portfolio_report")
    p.set_defaults(f=cmd_backtest)
    a = ap.parse_args(argv)
    try:
        a.f(a)
    except OSError as e:
        if not e.filename:
            raise
        sys.exit(f"寫不進 {e.filename}。用 Excel 開著就先關掉；不然用 --out 換一個資料夾。")


if __name__ == "__main__":
    main()
