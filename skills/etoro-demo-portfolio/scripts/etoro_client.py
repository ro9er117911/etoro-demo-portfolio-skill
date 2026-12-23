"""eToro 連線層：只讀、只碰虛擬帳戶（Demo）。沒有任何下單功能。

摘要：
  1. 只會送 GET。白名單只有 3 個網址（ALLOWED），其他一律拒絕。
  2. 金鑰只從 ~/.etoro-demo/.env 讀（可用環境變數 ETORO_ENV_FILE 改位置），不印出來。
  3. .env 的 ETORO_ENV 不是 demo 就停止。
  4. 不跟轉址；遇到 429（太快）會等，最多試 3 次。
限制：程式看不出金鑰本身勾了哪些權限。建金鑰時不要勾「交易 – 真實」，這一步只能靠人。
"""
from __future__ import annotations

import os
import re
import sys
import time
import uuid
from pathlib import Path

import pandas as pd
import requests

NAME = "eToro"
READABLE = "eToro API 每日收盤價"
LIMIT = "eToro 一次最多給約 1000 個交易日。"
BASE = "https://public-api.etoro.com"
SEARCH_PATH = "/api/v1/market-data/search"
CANDLES_PATH = "/api/v1/market-data/instruments/{}/history/candles/desc/OneDay/1000"
DEMO_PNL_PATH = "/api/v1/trading/info/demo/pnl"
ALLOWED = [
    re.compile(r"/api/v1/market-data/search"),
    re.compile(r"/api/v1/market-data/instruments/[0-9]+/history/candles/desc/OneDay/1000"),
    re.compile(r"/api/v1/trading/info/demo/pnl"),
]
# eToro 有些股票可以在盤前、盤後交易，一般代號的日收盤價會混進盤後價。
# 2026-12-16 拿 12 檔跟 Yahoo 正式收盤價比：2025 年第 4 季起，「代號.RTH」（只算正常開盤）比較準；
# 更早的日子，一般代號比較準。所以在這一天切換。
RTH_FROM = pd.Timestamp("2025-10-01")
BAD_SHAPE = "eToro 回的資料格式跟以前不一樣，不能算。可能是它改版了。"


def env_file() -> Path:
    return Path(os.environ.get("ETORO_ENV_FILE", Path.home() / ".etoro-demo" / ".env")).expanduser()


def load_env() -> dict:
    path = env_file()
    if not path.exists():
        sys.exit(f"找不到金鑰檔 {path}。請先跑 install.py，再把兩把金鑰填進去。")
    env = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():  # Windows 記事本會多存一個看不見的 BOM
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    for k in ("ETORO_API_KEY", "ETORO_USER_KEY", "ETORO_ENV"):
        if not env.get(k):
            sys.exit(f"{path} 少了 {k}。請自己用文字編輯器填，不要貼到對話裡。")
        if not env[k].isascii() or " " in env[k]:
            sys.exit(f"{path} 的 {k} 有中文或空白，不像金鑰。等號後面只留金鑰，不要加註解。")
    if env["ETORO_ENV"].lower() != "demo":
        sys.exit("ETORO_ENV 必須是 demo。這個 skill 只碰虛擬帳戶。")
    return env


def is_allowed(path: str) -> bool:
    return any(rx.fullmatch(path) for rx in ALLOWED)


def get(env: dict, path: str, params: dict | None = None) -> dict:
    if not is_allowed(path):
        sys.exit(f"拒絕：{path} 不在白名單。這個 skill 只讀虛擬帳戶和市場資料。")
    for attempt in range(3):
        headers = {"x-api-key": env["ETORO_API_KEY"], "x-user-key": env["ETORO_USER_KEY"],
                   "x-request-id": str(uuid.uuid4())}
        try:
            r = requests.get(BASE + path, headers=headers, params=params, timeout=30, allow_redirects=False)
        except requests.exceptions.RequestException as e:
            if attempt == 2:
                sys.exit(f"連不上 eToro（{type(e).__name__}）。請檢查網路；用 Codex 時要允許連網。")
            time.sleep(3)
            continue
        if r.status_code != 429:
            break
        if attempt < 2:
            wait = r.headers.get("Retry-After", "")
            time.sleep(int(wait) if wait.isdigit() else 60)
    else:
        sys.exit("eToro 說太快了（429），等 3 次還是不行。請過幾分鐘再跑。")
    if r.status_code == 401:
        sys.exit("401：金鑰不對。請檢查兩把金鑰有沒有貼反、少貼字、或已經刪掉。")
    if r.status_code == 403:
        sys.exit("403：金鑰沒有這個權限。需要勾「交易 – 模擬 Read」和「市場資料 Read」。")
    if r.status_code != 200:
        sys.exit(f"eToro 回了錯誤 HTTP {r.status_code}（{path}）。請過幾分鐘再跑。")
    try:
        return r.json()
    except ValueError:
        sys.exit("eToro 回的不是資料，可能在維護。請過幾分鐘再跑。")


def find_instrument(env: dict, ticker: str) -> dict:
    """代號 → {'ticker', 'id', 'rth_id', 'name', 'type'}。只收股票和 ETF，代號要完全相同（或加 .US）。"""
    reply = get(env, SEARCH_PATH, {"internalSymbolFull": ticker})
    try:
        by_symbol = {i["internalSymbolFull"]: i for i in reply["items"]
                     if i["internalAssetClassName"] in ("Stocks", "ETF") and i["internalInstrumentId"]}
    except (KeyError, TypeError):
        sys.exit(BAD_SHAPE)
    hit = by_symbol.get(ticker) or by_symbol.get(ticker + ".US")
    if not hit:
        sys.exit(f"eToro 查不到股票或 ETF「{ticker}」。台股（例如 2330）這裡沒有，可以改用美國掛牌的 TSM。")
    rth = by_symbol.get(ticker + ".RTH")
    return {"ticker": ticker, "id": hit["internalInstrumentId"], "rth_id": rth and rth["internalInstrumentId"],
            "name": hit.get("internalInstrumentDisplayName", ""), "type": hit["internalAssetClassName"]}


def _candles(env: dict, instrument_id: int) -> pd.Series:
    reply = get(env, CANDLES_PATH.format(int(instrument_id)))
    try:
        groups = reply["candles"] or []
        rows = groups[0]["candles"] if groups else []
        if not rows:
            return pd.Series(dtype=float)
        idx = pd.to_datetime([r["fromDate"] for r in rows]).tz_localize(None).normalize()
        return pd.Series([float(r["close"]) for r in rows], index=idx).sort_index()
    except (KeyError, TypeError, ValueError):
        sys.exit(BAD_SHAPE)


def splice(main: pd.Series, rth: pd.Series, today: pd.Timestamp) -> pd.Series:
    """RTH_FROM 起改用 .RTH。.RTH 中間缺的日子直接跳過，不拿一般代號補（那天可能是盤後價或假日）。
    今天（紐約時間）還沒收盤，不用。"""
    s = main
    if len(rth):
        rth = rth[rth.index >= RTH_FROM]
    if len(rth):
        s = pd.concat([main[(main.index < rth.index[0]) | (main.index > rth.index[-1])], rth]).sort_index()
    return s[s.index < today]


def daily_close(env: dict, inst: dict) -> pd.Series:
    """每日收盤價，最多約 1000 個交易日。已調整股票分割，沒有加回股利。"""
    today = pd.Timestamp.now(tz="America/New_York").tz_localize(None).normalize()
    main = _candles(env, inst["id"])
    rth = _candles(env, inst["rth_id"]) if inst["rth_id"] else pd.Series(dtype=float)
    return splice(main, rth, today).rename(inst["ticker"])
