"""Yahoo Finance 連線層：只讀股價，不用金鑰。

摘要：
  1. 用 yfinance 套件抓每日收盤價。yfinance 不是 Yahoo 官方的套件，Yahoo 改版時可能會壞。
  2. 只收美元計價的股票和 ETF。台股（2330.TW）是台幣，交易日也不同，不能混在一起算。
  3. 收盤價已調整股票分割，沒有加回股利（auto_adjust=False 的 Close）。
  4. 還沒收盤的日子不用。紐約時間下午 5 點以後，才把當天算成已收盤。
函式名稱跟 etoro_client.py 一樣，portfolio.py 兩邊都能用。
"""
from __future__ import annotations

import sys

import pandas as pd

NAME = "Yahoo Finance"
READABLE = "Yahoo Finance 每日收盤價（用 yfinance 套件抓，非官方套件）"
LIMIT = "想看更久，可以用 --start 指定更早的日期。"


def load_env() -> dict:
    return {}  # 不用金鑰


def _history(ticker: str) -> tuple[pd.DataFrame, dict]:
    import yfinance as yf

    yf.config.debug.hide_exceptions = False
    t = yf.Ticker(ticker)
    return t.history(period="max", interval="1d", auto_adjust=False), t.history_metadata or {}


def find_instrument(env: dict, ticker: str) -> dict:
    """代號 → {'ticker', 'name', 'type', 'close'}。查不到、不是美元、不是股票或 ETF 就停。"""
    try:
        h, meta = _history(ticker)
    except ImportError:
        sys.exit("沒有裝 yfinance。請重跑 install.py。")
    except Exception as e:  # yfinance 的錯誤種類很多，這裡只分三種
        kind = type(e).__name__
        if "RateLimit" in kind:
            sys.exit("Yahoo 說太快了（限流）。請過幾分鐘再跑。")
        if kind in ("YFTzMissingError", "YFPricesMissingError", "YFTickerMissingError"):
            sys.exit(f"Yahoo 查不到「{ticker}」。請到 https://finance.yahoo.com 查正確代號（例如 BRK-B）。"
                     "如果每一檔都查不到，請檢查網路。")
        sys.exit(f"連不上 Yahoo（{kind}）。請檢查網路；用 Codex 時要允許連網。")
    if h.empty or "Close" not in h or not meta.get("currency"):
        sys.exit(f"Yahoo 沒有給「{ticker}」的每日股價，不能算。")
    if meta["currency"] != "USD":
        sys.exit(f"「{ticker}」是用 {meta['currency']} 計價。這裡只算美元。台積電請改用美國掛牌的 TSM。")
    if meta.get("instrumentType") not in ("EQUITY", "ETF"):
        sys.exit(f"「{ticker}」不是股票或 ETF（Yahoo 說是 {meta.get('instrumentType')}），這裡不算。")
    now = pd.Timestamp.now(tz="America/New_York").tz_localize(None)
    close = clean(h["Close"], (now - pd.Timedelta(hours=17)).normalize())
    if close.empty:
        sys.exit(f"Yahoo 沒有給「{ticker}」已收盤的股價，不能算。")
    return {"ticker": ticker, "name": meta.get("longName") or meta.get("shortName") or "",
            "type": meta["instrumentType"], "close": close}


def clean(close: pd.Series, last_done: pd.Timestamp) -> pd.Series:
    """日期去掉時區，丟掉空值和 last_done（最後一個已收盤的日子）之後的那幾筆。"""
    s = close.copy()
    s.index = s.index.tz_localize(None).normalize()
    return s[s.index <= last_done].dropna().sort_index()


def daily_close(env: dict, inst: dict) -> pd.Series:
    return inst["close"].rename(inst["ticker"])
