"""期末報告：用同學自己的紀錄算績效、畫圖、排版、找缺漏。只讀寫作業資料夾，不下單。

用法：
  homework.py init   --dir hw                     建立空白範本（已有的檔不覆蓋）
  homework.py report --dir hw [--position 編號]    產生 報告.md、核對.md、圖/、結果.json
  homework.py html   --dir hw                     報告.md → 報告.html（用瀏覽器列印成 PDF）
  homework.py pack   --dir hw                     產生 附件.zip
算得出來的由程式填；「待補」的地方由 AI 依檔案寫、同學自己核對。缺的資料只標缺，不補數字。
"""
from __future__ import annotations

import argparse
import base64
import csv
import html
import io
import json
import re
import sys
import unicodedata
import zipfile
from pathlib import Path

import pandas as pd

import yahoo_client as yahoo

SKILL = Path(__file__).resolve().parents[1]
TW, NY = "Asia/Taipei", "America/New_York"

SETTINGS, STRATEGY, LOG, TRADES, UNFILLED, NAV = "設定.json", "策略.md", "決策日誌.csv", "成交明細.csv", "未成交.csv", "每日淨值.csv"
COLUMNS = {
    LOG: ["日期時間（台灣）", "商品", "資料時間", "指標名稱", "指標值", "觸發門檻", "Agent建議", "建議金額（美元）",
          "你的決定", "理由", "規則版本"],
    TRADES: ["開倉時間（台灣）", "平倉時間（台灣）", "商品", "名稱", "方向", "數量", "槓桿倍數", "開倉價", "平倉價",
             "投入金額（美元）", "平倉損益（美元）", "費用（美元）", "部位編號"],
    UNFILLED: ["委託時間（台灣）", "商品", "方向", "數量或金額", "狀態", "原因"],
    NAV: ["記錄時間（台灣）", "帳戶總淨值（美元）", "可用現金", "已投資金額", "未實現損益", "持倉筆數", "未成交單數", "備註"],
}
SETTING_DEFAULTS = {"姓名": "", "學號": "", "策略名稱": "", "開始日期": "2026-12-23", "結束日期": "2026-12-30",
                    "基準代號": "SPY", "基準理由": "", "資料來源": ""}
MINE = "我的程式"  # 同學自己的 Agent 或策略程式放這裡，pack 會收
STRATEGY_HEADINGS = ["假設", "標的", "資料頻率", "進出場門檻", "每筆比例", "總曝險上限", "停損", "暫停條件", "規則版本與生效時間"]
BLANK = "（請填）"

PROMPT = """你是我的投資顧問助理。只能用這個資料夾裡的檔案：設定.json、策略.md、決策日誌.csv、成交明細.csv、
未成交.csv、每日淨值.csv、結果.json、核對.md、api/。
1. 先自己把淨損益、報酬率、最大回撤、相對績效重算一次，跟結果.json 對，不一樣就停下來告訴我。
2. 把核對.md 的每一項念給我聽，需要我說明的不要替我猜原因。
3. 再把報告.md 裡要補的段落寫好。檔案裡看得到的寫成事實；你推論的句子開頭寫「推測：」。
4. 沒有資料就寫「缺」。不補數字、不拿回測當本週成交、不推估一年會賺多少。"""


# ---------- 讀檔 ----------
def decode(raw: bytes) -> str | None:
    """讀檔和打包前的掃描共用，才不會讀得懂卻掃不到。解不開回 None。"""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):  # PowerShell 的 > 常存成 UTF-16
        tries = ["utf-16"]
    elif b"\0" in raw:  # 沒有開頭記號的 UTF-16：英數字每隔一格是 0。不夠明顯就當作看不懂，不要亂猜
        odd, even, enough = raw[1::2].count(0), raw[::2].count(0), len(raw) * 0.15
        tries = ["utf-16-le"] if odd > enough and not even else ["utf-16-be"] if even > enough and not odd else []
    else:
        tries = ["utf-8-sig", "cp950"]  # cp950：Excel 另存成 CSV 常是 Big5
    for enc in tries:
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return None


def read_text(path: Path) -> str:
    text = decode(path.read_bytes())
    if text is None:
        sys.exit(f"{path.name} 讀不出中文。請用 Excel 另存成「CSV UTF-8」再跑一次。")
    return text


def key(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "").replace(" ", "")


def read_table(folder: Path, name: str, issues: list) -> list[dict]:
    """回傳每一列 {'列': Excel 看到的列號, 欄位: 文字}。缺檔、缺欄記到 issues['缺']。"""
    path = folder / name
    if not path.is_file():
        issues["缺"].append(f"缺檔案：{name}")
        return []
    rows = list(csv.reader(io.StringIO(read_text(path), newline="")))
    head = [key(h) for h in rows[0]] if rows else []
    lost = [c for c in COLUMNS[name] if key(c) not in head]
    if lost:
        issues["缺"].append(f"{name} 缺欄位：{'、'.join(lost)}")
    out = []
    for n, row in enumerate(rows[1:], start=2):
        if any(x.strip() for x in row):
            if len(row) != len(head):  # 98,940 沒加引號會變成兩格，後面全部錯位
                issues["格式"].append(f"{name} 第 {n} 列有 {len(row)} 格，欄位名稱有 {len(head)} 格，不採用。"
                                    "數字裡有逗號就拿掉（98,940 寫成 98940），空的欄位也要留逗號")
                continue
            got = dict(zip(head, (x.strip() for x in row)))
            out.append({"列": n, **{c: got.get(key(c), "") for c in COLUMNS[name]}})
    return out


def number(text: str) -> float | None:
    """'1,200'、'$98,940.5'、'−3' 都可以。空白回 None；看不懂丟 ValueError。"""
    t = unicodedata.normalize("NFKC", text or "").replace(",", "").replace("$", "").replace("−", "-").strip()
    if not t:
        return None
    x = float(t)
    if x != x or abs(x) == float("inf"):
        raise ValueError(text)
    return x


def moment(text: str) -> pd.Timestamp | None:
    t = unicodedata.normalize("NFKC", text or "").strip()
    if not t:
        return None
    m = re.fullmatch(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?:[ T]+(上午|下午)? *(\d{1,2}):(\d{2})(?::\d{2})?)?", t)
    if not m:
        raise ValueError(text)
    y, mo, d, half, h, mi = m.groups()
    h = int(h or 0)
    if half:
        h = h % 12 + (12 if half == "下午" else 0)
    return pd.Timestamp(year=int(y), month=int(mo), day=int(d), hour=h, minute=int(mi or 0))


def cell(row: dict, col: str, parse, name: str, issues: dict, required=False):
    try:
        v = parse(row[col])
    except ValueError:
        issues["格式"].append(f"{name} 第 {row['列']} 列「{col}」看不懂：{row[col]}")
        return None
    if v is None and required:
        issues["缺"].append(f"{name} 第 {row['列']} 列沒填「{col}」")
    return v


def load_settings(folder: Path) -> dict:
    path = folder / SETTINGS
    if not path.is_file():
        sys.exit(f"{folder.name} 裡沒有 {SETTINGS}。先跑 homework.py init --dir 你的資料夾。")
    try:
        s = json.loads(read_text(path))
        s = {**SETTING_DEFAULTS, **{k: str(v).strip() for k, v in s.items()}}
    except (ValueError, AttributeError):
        sys.exit(f"{SETTINGS} 格式壞了。檢查引號和逗號，或改名後重跑 init 拿一份空白的。")
    try:
        s["_start"], s["_end"] = moment(s["開始日期"]).normalize(), moment(s["結束日期"]).normalize()
    except (ValueError, AttributeError):
        sys.exit(f"{SETTINGS} 的開始日期、結束日期要寫成 2026-12-23。")
    if s["_start"] > s["_end"]:
        sys.exit(f"{SETTINGS} 的開始日期比結束日期晚，請改正。")
    s["基準代號"] = s["基準代號"].upper() or "SPY"
    return s


def load_nav(folder: Path, s: dict, issues: dict) -> list[dict]:
    """依時間排好。同一天多筆時留：第一列（期初）、每天最後一列、最後一列（期末）。"""
    rows = []
    for r in read_table(folder, NAV, issues):
        t = cell(r, "記錄時間（台灣）", moment, NAV, issues, True)
        v = cell(r, "帳戶總淨值（美元）", number, NAV, issues, True)
        if t is not None and ":" not in r["記錄時間（台灣）"]:
            issues["格式"].append(f"{NAV} 第 {r['列']} 列只有日期沒有時間，基準價先當 00:00 算，請補上時間")
        if v is not None and v <= 0:
            issues["格式"].append(f"{NAV} 第 {r['列']} 列淨值不是正數，不採用")
            v = None
        if t is None or v is None:
            continue
        if not s["_start"] <= t.normalize() <= s["_end"]:
            issues["其他"].append(f"{NAV} 第 {r['列']} 列（{t.date()}）不在期間內，不採用")
            continue
        extra = {c: cell(r, c, number, NAV, issues) for c in COLUMNS[NAV][2:7]}
        parts = [extra[c] for c in ("可用現金", "已投資金額", "未實現損益")]
        if None not in parts and abs(sum(parts) - v) > v * 0.01:
            issues["格式"].append(f"{NAV} 第 {r['列']} 列：現金＋已投資＋未實現損益是 {sum(parts):,.2f}，跟總淨值 {v:,.2f} "
                                "差超過 1%。請對照畫面，看是不是逗號讓欄位錯位")
        rows.append({"列": r["列"], "時間": t, "淨值": v, **extra})
    if not rows:
        sys.exit("\n".join([f"{NAV} 沒有期間內可用的紀錄。請填「記錄時間」和「帳戶總淨值」，並檢查 {SETTINGS} 的日期。",
                            *issues["格式"]]))
    rows.sort(key=lambda r: r["時間"])
    for before, r in zip(rows, rows[1:]):
        if abs(r["淨值"] / before["淨值"] - 1) > 0.2:
            issues["格式"].append(f"{NAV} 第 {r['列']} 列淨值是 {r['淨值']:,.2f}，跟前一筆 {before['淨值']:,.2f} 差超過 20%。"
                                "請對照畫面，看是不是打錯或逗號讓欄位錯位")
    last = {r["時間"].date(): i for i, r in enumerate(rows)}
    keep = {0, len(rows) - 1, *last.values()}
    dropped = [str(r["列"]) for i, r in enumerate(rows) if i not in keep]
    if dropped:
        issues["其他"].append(f"同一天有多筆淨值：保留期初、每天最後一列、期末；第 {'、'.join(dropped)} 列沒有用")
    return [r for i, r in enumerate(rows) if i in keep]


def load_trades(folder: Path, issues: dict) -> list[dict]:
    out = []
    for r in read_table(folder, TRADES, issues):
        def get(col, parse, required=False):
            return cell(r, col, parse, TRADES, issues, required)
        side = key(r["方向"])
        if side not in ("買入", "做空"):
            issues["格式"].append(f"{TRADES} 第 {r['列']} 列「方向」要寫 買入 或 做空")
        for col in ("商品", "部位編號"):
            if not r[col]:
                issues["缺"].append(f"{TRADES} 第 {r['列']} 列沒填「{col}」")
        t = {**r, "商品": r["商品"].upper() or "（沒填）", "方向": side,
             "開": get("開倉時間（台灣）", moment, True), "平": get("平倉時間（台灣）", moment, True),
             "量": get("數量", number, True), "開價": get("開倉價", number, True), "平價": get("平倉價", number, True),
             "損益": get("平倉損益（美元）", number, True), "費用": get("費用（美元）", number),
             "投入": get("投入金額（美元）", number)}
        get("槓桿倍數", lambda x: number(x.lower().replace("x", "")), True)
        out.append(t)
    return out


# ---------- 計算 ----------
def ny_cutoff(t: pd.Timestamp) -> pd.Timestamp:
    """台灣時間 t 當下，紐約最晚哪一天算已收盤（下午 5 點後才算，跟 yahoo_client 一樣）。"""
    ny = t.tz_localize(TW).tz_convert(NY).tz_localize(None)
    return (ny - pd.Timedelta(hours=17)).normalize()


def quote(close: pd.Series, t: pd.Timestamp) -> tuple[pd.Timestamp, float] | None:
    s = close[close.index <= ny_cutoff(t)]
    return None if s.empty else (s.index[-1], float(s.iloc[-1]))


def fetch_close(ticker: str) -> pd.Series:
    return yahoo.find_instrument({}, ticker)["close"]


def expected_close(t: pd.Timestamp) -> pd.Timestamp:
    """t 當下應該已經有收盤價的最近一天。只認得週末、元旦和聖誕節；其他休市日會多提醒一次。"""
    d = ny_cutoff(t)
    while d.weekday() >= 5 or (d.month, d.day) in ((1, 1), (12, 25)):
        d -= pd.Timedelta(days=1)
    return d


def url(ticker: str) -> str:
    return f"https://finance.yahoo.com/quote/{ticker}/history/"


def benchmark(s: dict, nav: list, fetch, issues: dict) -> tuple[dict, list]:
    """回傳 (基準資料, 每個淨值時點的累積報酬 %)。抓不到就標缺，其他照算。"""
    code = s["基準代號"]
    if code in ("現金", "CASH"):
        return {"代號": "現金", "報酬率": 0.0}, [0.0] * len(nav)
    try:
        close = fetch(code)
    except SystemExit as e:
        issues["缺"].append(f"基準 {code} 抓不到，相對績效缺。原因：{e}")
        return {"代號": code, "連結": url(code), "報酬率": None}, []
    got = [quote(close, r["時間"]) for r in nav]
    if any(q is None for q in got):
        issues["缺"].append(f"Yahoo 沒有 {code} 在期初之前的收盤價，相對績效缺")
        return {"代號": code, "連結": url(code), "報酬率": None}, []
    (d0, p0), (d1, p1) = got[0], got[-1]
    for label, r, d in (("起點", nav[0], d0), ("終點", nav[-1], d1)):
        expect = expected_close(r["時間"])
        if d < expect:
            issues["基準"].append(f"基準{label}用的是 {d.date()} 的收盤價。如果 {expect.date()} 紐約有開市，"
                                "代表 Yahoo 還沒給那天的價格，晚點再跑 report --force")
    if d0 == d1:
        issues["基準"].append(f"基準起訖用到同一天（{d0.date()}）的收盤價，報酬是 0。期間還沒過完時會這樣")
    info = {"代號": code, "連結": url(code), "起日": str(d0.date()), "起價": p0, "迄日": str(d1.date()), "迄價": p1,
            "報酬率": (p1 / p0 - 1) * 100, "_close": close}
    return info, [(q[1] / p0 - 1) * 100 for q in got]


def save_api(folder: Path, info: dict):
    close = info["_close"]
    part = close[(close.index >= pd.Timestamp(info["起日"])) & (close.index <= pd.Timestamp(info["迄日"]))]
    data = {"來源": "Yahoo Finance（用 yfinance 套件抓，非官方套件；這裡是整理過的回應）", "代號": info["代號"],
            "連結": info["連結"], "欄位": "Close（已調整分割，沒有加回股利）",
            "抓取時間（台灣）": pd.Timestamp.now(tz=TW).strftime("%Y-%m-%d %H:%M"),
            "資料": [{"日期（紐約）": str(d.date()), "Close": round(float(v), 4)} for d, v in part.items()]}
    (folder / "api").mkdir(exist_ok=True)
    name = re.sub(r"[^A-Z0-9.\-]", "_", info["代號"])
    (folder / "api" / f"yahoo_基準_{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def calculate(nav: list, trades: list) -> dict:
    v = pd.Series([r["淨值"] for r in nav])
    dd = (v.cummax() - v) / v.cummax() * 100
    low = int(dd.idxmax())
    high = int(v[:low + 1].idxmax())
    by = {}
    for t in trades:
        g = by.setdefault(t["商品"], {"筆數": 0, "損益": 0.0, "費用": 0.0, "沒填損益": 0})
        g["筆數"] += 1
        g["費用"] += t["費用"] or 0
        if t["損益"] is None:
            g["沒填損益"] += 1
        else:
            g["損益"] += t["損益"]
    net = v.iloc[-1] - v.iloc[0]
    total = sum(g["損益"] for g in by.values())
    return {"期初淨值": float(v.iloc[0]), "期末淨值": float(v.iloc[-1]), "淨損益": float(net),
            "報酬率": float(net / v.iloc[0] * 100), "最大回撤": float(dd.max()), "高點": high, "低點": low,
            "各商品": by, "平倉損益合計": float(total), "差額": float(net - total)}


def checks(folder: Path, s: dict, nav: list, trades: list, res: dict, log: list, issues: dict) -> list[tuple[str, list]]:
    today = pd.Timestamp.now(tz=TW).tz_localize(None).normalize()
    first, last = nav[0], nav[-1]
    until = s["_end"] if today > s["_end"] else max(last["時間"].normalize(), today - pd.Timedelta(days=1))
    have = {r["時間"].date() for r in nav}
    missing = [str(d.date()) for d in pd.date_range(s["_start"], until) if d.date() not in have]

    a = []
    if abs(res["差額"]) >= 0.005:
        fee = sum(g["費用"] for g in res["各商品"].values())
        a.append(f"期末減期初是 {money(res['淨損益'])}，平倉損益合計是 {money(res['平倉損益合計'])}，"
                 f"差 {money(res['差額'])}。需要你說明。（成交明細的費用合計 {money(fee)}，這裡沒有另外扣。）")
    b = []
    for t in trades:
        if None in (t["量"], t["開價"], t["平價"], t["損益"]) or t["方向"] not in ("買入", "做空"):
            continue
        expect = (t["平價"] - t["開價"]) * t["量"] * (1 if t["方向"] == "買入" else -1)
        if abs(t["損益"] - expect) > max(1.0, abs(expect) * 0.001):
            b.append(f"第 {t['列']} 列 {t['商品']}：價差 × 數量是 {money(expect)}，平倉損益是 {money(t['損益'])}，"
                     f"差 {money(t['損益'] - expect)}。需要你說明。")
    d = [f"第 {t['列']} 列 {t['商品']}：開倉 {t['開']}，早於期初紀錄 {first['時間']}" for t in trades
         if t["開"] is not None and t["開"] < first["時間"]]
    d += [f"第 {t['列']} 列 {t['商品']}：平倉 {t['平']}，晚於期末日" for t in trades
          if t["平"] is not None and t["平"].normalize() > s["_end"]]
    e = []
    if last["時間"].normalize() < s["_end"]:
        e.append(f"最後一筆淨值是 {last['時間'].date()}，還不到期末日 {s['_end'].date()}。現在的數字是暫時的。")
    for col in ("持倉筆數", "未成交單數"):
        if last[col] is None:
            e.append(f"期末那一列沒填「{col}」，無法確認是 0")
        elif last[col] != 0:
            e.append(f"期末{col}是 {last[col]:g}，不是 0。作業要求通知老師，未實現損益要分開列。")

    f = list(issues["缺"])
    for r in log:
        lost = [c for c in COLUMNS[LOG] if not r[c] and c != "建議金額（美元）"]
        if lost:
            f.append(f"{LOG} 第 {r['列']} 列沒填：{'、'.join(lost)}")
    if not log:
        f.append(f"{LOG} 沒有任何紀錄")
    if not trades:
        f.append(f"{TRADES} 沒有任何成交（作業要求至少開倉一次）")
    path = folder / STRATEGY
    if not path.is_file():
        f.append(f"缺檔案：{STRATEGY}")
    elif BLANK in read_text(path):
        f.append(f"{STRATEGY} 還有{BLANK}沒寫")
    f += [f"{SETTINGS} 沒填「{k}」" for k in ("姓名", "學號", "策略名稱", "基準理由") if not s[k]]
    shots = [p for p in (folder / "截圖").glob("*") if not p.name.startswith(".")]
    if len(shots) < 2:
        f.append(f"截圖/ 只有 {len(shots)} 個檔。作業要期初和期末畫面")

    if not any(p.is_file() and not p.name.startswith(".") for p in (folder / MINE).rglob("*")):
        f.append(f"{MINE}/ 是空的。作業附件要核心程式或設定，把你的 Agent 程式放進去（先拿掉金鑰）")

    other = list(issues["其他"])
    if all(p.name.startswith((".", "yahoo_基準_")) for p in (folder / "api").glob("*")):
        other.append("api/ 裡只有 Yahoo 的基準價。作業要 API 讀取結果；你有用 eToro API，就把回應範例放進 api/（先拿掉帳號資料）")
    if abs(first["淨值"] - 100000) >= 0.005:
        other.append(f"期初淨值是 {money(first['淨值'])}，不是 100,000。作業要求首筆下單前向老師報備")
    res["缺日"] = missing
    return [("a. 期末減期初 對 平倉損益合計", a), ("b. 每筆價差 × 數量 對 平倉損益（不乘槓桿，容許 1 美元或 0.1%）", b),
            ("c. 缺淨值的日期（休市也要記）", [f"{x}：缺" for x in missing]), ("d. 交易時間超出期間", d),
            ("e. 期末持倉與未成交單", e), ("f. 缺的檔案和欄位", f), ("g. 格式看不懂的列", issues["格式"]),
            ("h. 基準價", issues["基準"]), ("其他說明", other)]


# ---------- 文字 ----------
def money(x: float) -> str:
    return f"{x + 0:,.2f}"


def pct(x: float) -> str:
    return f"{round(x, 2) + 0:.2f}%"  # +0 把 -0.00 變 0.00


def shown(res: dict, bench: dict) -> dict:
    """報告和 html 檢查共用的關鍵數字寫法。"""
    br = bench["報酬率"]
    # 相對績效用兩個顯示出來的數相減，讀者自己驗算才對得上
    rel = None if br is None else round(res["報酬率"], 2) - round(br, 2)
    return {"期初淨值（美元）": money(res["期初淨值"]), "期末淨值（美元）": money(res["期末淨值"]),
            "淨損益（美元）": money(res["淨損益"]), "一週報酬率": pct(res["報酬率"]), "最大回撤": pct(res["最大回撤"]),
            f"基準（{bench['代號']}）報酬率": "缺" if br is None else pct(br),
            "相對績效（百分點）": "缺" if br is None else f"{round(rel, 2) + 0:+.2f}"}


def esc(x) -> str:
    return str("缺" if x is None or x == "" else x).replace("\n", " ").replace("|", "\\|")


def table(head: list, rows: list) -> list[str]:
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head),
            *("| " + " | ".join(esc(x) for x in r) + " |" for r in rows), ""]


def pick_trade(trades: list, position: str | None) -> dict | None:
    if position:
        hit = [t for t in trades if t["部位編號"] == position]
        if not hit:
            sys.exit(f"{TRADES} 裡沒有部位編號「{position}」。打開檔案確認編號。")
        return hit[0]
    done = [t for t in trades if t["損益"] is not None and t["平"] is not None]
    return max(done, key=lambda t: abs(t["損益"])) if done else None


def build_report(folder: Path, s: dict, nav: list, trades: list, log: list, unfilled: list, res: dict,
                 bench: dict, trade: dict | None, figs: dict, problems: int) -> str:
    nums = shown(res, bench)
    values = list(nums.values())
    rel = values[-1]
    compare = "相對績效缺（基準抓不到）" if rel == "缺" else f"相對基準 {bench['代號']} 是 {rel} 個百分點"

    def fig(name, alt):
        return [f"![{alt}](圖/{figs[name]})", ""] if name in figs else [f"（{alt}：資料不足，沒有畫。原因看核對.md。）", ""]

    L = ["# 一週績效報告", ""]
    if s.get("備註"):
        L += [f"> **{esc(s['備註'])}**", ""]
    L += ["## 一、投資摘要", ""]
    L += table(["項目", "內容"], [[k, s[k] or "（設定.json 沒填）"] for k in ("姓名", "學號", "策略名稱")]
               + [["交易期間（台灣日期）", f"{s['_start'].date()} 到 {s['_end'].date()}"]])
    L += [f"期初淨值 {values[0]} 美元，期末淨值 {values[1]} 美元，淨損益 {values[2]} 美元，一週報酬率 {values[3]}，"
          f"最大回撤 {values[4]}，{compare}。", ""]
    L += table(["指標", "數值"], [[k, v] for k, v in nums.items()])

    L += ["## 二、策略與 Agent", ""]
    text = read_text(folder / STRATEGY) if (folder / STRATEGY).is_file() else ""
    text = re.sub(r"(?m)^# .*\n?", "", text)
    text = re.sub(r"(?m)^(#{2,4}) ", r"#\1 ", text).strip()
    L += [text, ""] if text else [f"待補：寫假設、進出場與風控規則（看 {STRATEGY}）。", ""]
    if BLANK in text:
        L += [f"待補：{STRATEGY} 裡標{BLANK}的地方還沒寫。", ""]
    L += ["### 從取數到核對的流程", ""] + fig("流程", "流程圖")
    if not s["資料來源"]:
        L += [f"待補：在 {SETTINGS} 的「資料來源」寫你的 Agent 從哪個 API 取數，再重跑 report --force，圖會跟著改。", ""]
    L += ["待補：流程圖是通用版。你的做法不一樣就在這裡寫清楚（資料從哪個 API 來、誰確認、在哪裡下單）。", "",
          "### 一組實際輸入與輸出", ""]
    sample = next((r for r in log if r["指標值"] and r["Agent建議"]), None)
    if sample:
        L += [f"取自 {LOG} 第 {sample['列']} 列。", ""]
        L += table(["", "欄位", "內容"], [["輸入", c, sample[c]] for c in ("商品", "資料時間", "指標名稱", "指標值", "觸發門檻")]
                   + [["Agent 輸出", c, sample[c]] for c in ("Agent建議", "建議金額（美元）")]
                   + [["本人確認", c, sample[c]] for c in ("你的決定", "理由")])
    else:
        L += [f"待補：貼一組 Agent 實際收到的資料和它的回答（{LOG} 目前沒有可用的列）。", ""]

    L += ["## 三、交易決策", ""]
    if trade:
        L += [f"挑的是部位編號 {esc(trade['部位編號'])}（{TRADES} 第 {trade['列']} 列）。", ""]
        L += table(["欄位", "成交紀錄"], [[c, trade[c]] for c in COLUMNS[TRADES]])
        L += fig("股價", "所選交易的股價與開平倉點")
        same = [r for r in log if r["商品"].upper() == trade["商品"]]
        L += [f"### {trade['商品']} 的決策日誌", ""]
        L += table(["時間", "指標", "值", "門檻", "Agent建議", "你的決定", "理由", "版本"],
                   [[r[c] for c in ("日期時間（台灣）", "指標名稱", "指標值", "觸發門檻", "Agent建議", "你的決定", "理由", "規則版本")]
                    for r in same]) if same else [f"{LOG} 裡沒有這個商品的紀錄。", ""]
        L += [f"待補：對照當時的指標、AI 建議和實際成交，寫出為什麼平倉（看上面兩張表和 {STRATEGY}）。", ""]
    else:
        L += [f"待補：{TRADES} 沒有完整的平倉交易。先補成交紀錄，再重跑 report --force。", ""]
    L += [f"待補：有沒有否決過 AI 的建議或改過規則？有就寫判斷依據和改版時間，沒有就寫沒有（看 {LOG}）。", ""]
    if unfilled:
        L += ["### 遭拒或未成交的委託", ""]
        L += table(COLUMNS[UNFILLED], [[r[c] for c in COLUMNS[UNFILLED]] for r in unfilled])

    L += ["## 四、績效歸因", "", "### 每日淨值與回撤", ""] + fig("淨值", "每日淨值與最大回撤高低點")
    high, low = nav[res["高點"]], nav[res["低點"]]
    if res["最大回撤"] > 0:
        L += [f"最大回撤 {values[4]}：{high['時間'].date()} 的 {money(high['淨值'])} 跌到 "
              f"{low['時間'].date()} 的 {money(low['淨值'])}。", ""]
    else:
        L += ["期間內記錄到的淨值沒有回撤。", ""]
    if res["缺日"]:
        L += [f"缺淨值的日期：{'、'.join(res['缺日'])}。缺的日子沒有補值，回撤可能比實際小。", ""]
    L += fig("回撤", "回撤走勢") + ["### 各商品損益", ""]
    L += table(["商品", "筆數", "平倉損益（美元）", "費用（美元）", "缺損益的筆數"],
               [[k, g["筆數"], money(g["損益"]), money(g["費用"]), g["沒填損益"]] for k, g in res["各商品"].items()]
               + [["合計", len(trades), money(res["平倉損益合計"]),
                   money(sum(g["費用"] for g in res["各商品"].values())),
                   sum(g["沒填損益"] for g in res["各商品"].values())]])
    L += [f"淨損益和平倉損益合計的差額是 {money(res['差額'])} 美元。", ""]
    L += fig("各商品", "各商品損益") + fig("瀑布", "期初到期末的損益瀑布")
    L += ["### 跟基準比", ""]
    if bench["代號"] == "現金":
        L += ["基準是零報酬現金，沒有起訖報價。", ""]
    elif bench["報酬率"] is None:
        L += [f"{bench['代號']} 的報價缺。自己查：{bench['連結']}", ""]
    else:
        L += table(["", "紐約收盤日", "收盤價（美元）"], [["起點", bench["起日"], money(bench["起價"])],
                                                    ["終點", bench["迄日"], money(bench["迄價"])]])
        L += [f"資料來源：Yahoo Finance {bench['連結']} 。起點和終點各用淨值記錄時間當下，紐約已收盤的最後一個收盤價"
              "（紐約下午 5 點後才算當天）。價格沒有加回股利。", ""]
    L += [f"基準理由：{s['基準理由']}" if s["基準理由"] else f"待補：為什麼選這個基準（寫在 {SETTINGS} 或這裡）。", ""]
    L += fig("對基準", "策略與基準的累積報酬") + fig("現金", "現金與投入金額")
    L += ["待補：主要的賺賠來自哪個商品、哪個決定？只寫表和圖看得到的事實，你推論的句子開頭寫「推測：」。", ""]

    L += ["## 五、檢討與改進", "",
          f"限制：這份資料只有 {len(nav)} 個淨值點、{len(trades)} 筆成交，期間約一週。"
          "分不出是策略有效還是運氣，也不能推到一整年。", "",
          "待補：提一項下次可以測的調整，寫清楚改哪條規則、用什麼數字判斷有沒有變好。", "",
          "### 生成報告的提示詞", "", "```text", PROMPT, "```", "",
          "待補：上面是這個工具附的提示詞。換成你實際用的那一段；真的照用，就把這一行改成「照用」。", "",
          "### 我怎麼核對 AI 的數字與結論", "",
          f"程式重算了績效，並列出 {problems} 個核對項目（見附件的核對.md）。", "",
          "待補：寫你自己實際對了什麼（例如拿哪個畫面對期末淨值、哪幾筆對成交紀錄）、哪裡不一樣、怎麼處理。", ""]
    return "\n".join(L)


def check_text(groups: list) -> str:
    L = ["# 核對清單", "", "程式只找不一致和缺漏，不猜原因。列號是 Excel 打開 CSV 看到的列號。", ""]
    for title, items in groups:
        L += [f"## {title}", ""] + ([f"- {x}" for x in items] or ["- 沒有發現問題"]) + [""]
    return "\n".join(L)


# ---------- 指令 ----------
def folder_of(a) -> Path:
    folder = Path(a.dir)
    if not folder.is_dir():
        sys.exit(f"找不到資料夾 {a.dir}。先跑 homework.py init --dir {a.dir}")
    return folder


def cmd_init(a, fetch):
    folder = Path(a.dir)
    for sub in ("截圖", "api", MINE):
        (folder / sub).mkdir(parents=True, exist_ok=True)
    files = {SETTINGS: json.dumps(SETTING_DEFAULTS, ensure_ascii=False, indent=2) + "\n",
             STRATEGY: "# 策略\n\n" + "".join(f"## {h}\n\n{BLANK}\n\n" for h in STRATEGY_HEADINGS)}
    files.update({name: ",".join(cols) + "\r\n" for name, cols in COLUMNS.items()})
    if not any((folder / x).exists() for x in (".git", ".gitignore")):
        (folder / ".gitignore").write_text("# 有姓名、學號和淨值，整個資料夾不進 git\n*\n", encoding="utf-8")
    for name, text in files.items():
        path = folder / name
        if path.exists():
            print(f"已經有了，不動：{name}")
            continue
        path.write_bytes(text.encode("utf-8-sig" if name.endswith(".csv") else "utf-8"))
        print(f"建立：{name}")
    print("\n下一步：填 設定.json 和 策略.md；每天記 每日淨值.csv、決策日誌.csv；成交後記 成交明細.csv；截圖放 截圖/；"
          f"自己的 Agent 程式放 {MINE}/。")


def cmd_report(a, fetch):
    import homework_charts as charts

    folder = folder_of(a)
    s = load_settings(folder)
    issues = {"缺": [], "格式": [], "基準": [], "其他": []}
    nav = load_nav(folder, s, issues)
    trades = load_trades(folder, issues)
    log = read_table(folder, LOG, issues)
    unfilled = read_table(folder, UNFILLED, issues)
    res = calculate(nav, trades)
    bench, bench_path = benchmark(s, nav, fetch, issues)
    if "_close" in bench:
        save_api(folder, bench)
    trade = pick_trade(trades, a.position)
    price = None
    if trade:
        price, why = trade_prices(trade, fetch)
        if why:
            issues["其他"].append(f"{trade['商品']} 的股價圖略過：{why}")
    groups = checks(folder, s, nav, trades, res, log, issues)
    figs, font_ok, skipped = charts.draw_all(folder / "圖", s, nav, res, bench, bench_path, trade, price)
    groups[-1][1].extend(skipped)
    if not font_ok:
        groups[-1][1].append("電腦找不到中文字型，圖上的中文會變方框。裝 Noto Sans CJK TC 後重跑")
    problems = sum(len(items) for _, items in groups[:-1])
    (folder / "核對.md").write_text(check_text(groups), encoding="utf-8")
    keep = {k: v for k, v in bench.items() if not k.startswith("_")}
    out = {**{k: res[k] for k in ("期初淨值", "期末淨值", "淨損益", "報酬率", "最大回撤", "平倉損益合計", "差額", "各商品", "缺日")},
           "回撤高點": str(nav[res["高點"]]["時間"]), "回撤低點": str(nav[res["低點"]]["時間"]), "基準": keep,
           "所選部位編號": trade["部位編號"] if trade else None, "顯示": shown(res, bench)}
    (folder / "結果.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    report = folder / "報告.md"
    if report.exists() and not a.force:
        print("報告.md 已經有了，沒有覆蓋（你寫的內容還在）。裡面的數字可能是舊的：跑 html 會幫你比對，要重做加 --force。")
    else:
        report.write_text(build_report(folder, s, nav, trades, log, unfilled, res, bench, trade, figs, problems),
                          encoding="utf-8")
        print("寫好 報告.md")
    for k, v in shown(res, bench).items():
        print(f"  {k}：{v}")
    for x in issues["格式"] + issues["基準"]:  # 會讓上面數字不對的，直接印出來
        print(f"  注意：{x}")
    print(f"核對.md 有 {problems} 個項目要看。下一步：把「待補」寫好，再跑 html。")


def trade_prices(trade: dict, fetch) -> tuple[dict | None, str]:
    """所選交易前後的 Yahoo 收盤價。代號對不上（例如加密貨幣）就不畫。"""
    if trade["開"] is None or trade["開價"] is None:
        return None, "成交紀錄缺開倉時間或開倉價"
    code = re.sub(r"\.(US|RTH)$", "", trade["商品"])
    try:
        close = fetch(code)
    except SystemExit as e:
        return None, str(e)

    def point(t, p):
        if t is None or p is None:
            return None
        return t.tz_localize(TW).tz_convert(NY).tz_localize(None).normalize(), p

    opened, closed = point(trade["開"], trade["開價"]), point(trade["平"], trade["平價"])
    end = (closed or opened)[0]
    part = close[(close.index >= opened[0] - pd.Timedelta(days=30)) & (close.index <= end + pd.Timedelta(days=7))]
    near = close[close.index <= opened[0]]
    if part.empty or near.empty or not 0.8 < opened[1] / near.iloc[-1] < 1.25:
        return None, f"Yahoo 的「{code}」價格跟成交價對不上，可能不是同一個商品"
    return {"代號": code, "close": part, "開倉": opened, "平倉": closed, "方向": trade["方向"]}, ""


# ---------- html ----------
CSS = """@page { size: A4; margin: 16mm 14mm; }
body { font-family: "PingFang TC", "Microsoft JhengHei", "Noto Sans CJK TC", sans-serif; font-size: 10.5pt;
  line-height: 1.6; color: #222; max-width: 182mm; margin: 0 auto; padding: 8px; }
h1 { font-size: 18pt; } h2 { font-size: 14pt; border-bottom: 2px solid #1f6fb4; margin-top: 1.6em; } h3 { font-size: 11.5pt; }
h1, h2, h3 { break-after: avoid; }
table { border-collapse: collapse; width: 100%; margin: 8px 0; font-size: 9pt; }
th, td { border: 1px solid #ccc; padding: 3px 6px; text-align: left; vertical-align: top; overflow-wrap: anywhere; }
th { background: #eef3f8; } tr, img, blockquote { break-inside: avoid; }
img { display: block; max-width: 100%; max-height: 120mm; margin: 8px auto; }
pre { background: #f5f5f5; padding: 8px; white-space: pre-wrap; overflow-wrap: anywhere; font-size: 9pt; }
a { color: #1f6fb4; overflow-wrap: anywhere; }"""
IMAGE_TYPES = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".gif": "gif", ".webp": "webp"}


def to_html(text: str, folder: Path) -> tuple[str, list]:
    """Markdown → HTML 內文。原始 HTML 一律當文字；圖只收作業資料夾裡的圖檔；連結只留 http(s)。"""
    try:
        import markdown
        from markdown.treeprocessors import Treeprocessor
    except ImportError:
        sys.exit("沒有裝 markdown。請重跑 install.py。")
    root, refused = folder.resolve(), []

    class Safe(Treeprocessor):
        def run(self, tree):
            for el in tree.iter():
                if el.tag == "a" and not re.match(r"(https?://|#)", el.get("href", "")):
                    el.attrib.pop("href", None)
                if el.tag != "img":
                    continue
                src = el.get("src", "")
                path = (root / src).resolve()
                kind = IMAGE_TYPES.get(path.suffix.lower())
                if kind and root in path.parents and path.is_file():
                    el.set("src", f"data:image/{kind};base64,{base64.b64encode(path.read_bytes()).decode()}")
                else:
                    refused.append(src)
                    el.set("src", "")
                    el.set("alt", f"（圖沒放進來：{src}）")

    md = markdown.Markdown(extensions=["tables", "fenced_code"])
    md.preprocessors.deregister("html_block")
    md.inlinePatterns.deregister("html")
    md.treeprocessors.register(Safe(md), "safe", 1)
    return md.convert(text), refused


def compare_numbers(text: str, nums: dict) -> list[str]:
    """第一章的指標表和摘要段落，有沒有跟 結果.json 一樣。文字換了寫法可能比不到，訊息裡要講。"""
    m = re.search(r"(?ms)^## 一、.*?(?=^## |\Z)", text)
    if not m:
        return ["找不到「## 一、投資摘要」這一章，沒辦法比對數字"]
    part, out = m.group(0), []
    rows = dict(re.findall(r"(?m)^\| *([^|\n]+?) *\| *([^|\n]+?) *\|$", part))
    for name, value in nums.items():
        if rows.get(name) != value:
            out.append(f"{name}：結果.json 是 {value}，報告的表是 {rows.get(name, '找不到')}")
    prose = "\n".join(x for x in part.splitlines() if not x.startswith("|"))
    prose = prose.replace("−", "-").replace("＋", "+").replace("＄", "$")
    prose = re.sub(r"([+\-]) *(?:US)?\$ *", r"\1", prose)  # +$1,200 → +1,200
    prose = re.sub(r"(?:US)?\$ *", "", prose)
    prose = re.sub(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}/\d{1,2}|\d{1,2} *月 *\d{1,2} *日", "", prose)  # 日期不是績效數字
    bench = next(k for k in nums if k.startswith("基準（"))
    gap, num = r"([^\d\n，。；+\-]{0,10})", r"([+\-]?\d[\d,]*(?:\.\d+)?)"
    said = [(m[0], m[1], m[2], name) for label, name in (
        ("期初淨值", "期初淨值（美元）"), ("期末淨值", "期末淨值（美元）"), ("淨損益", "淨損益（美元）"),
        (r"(?:(?:一週|本週|策略|帳戶)的?|(?<=[，。；\n]))報酬率", "一週報酬率"),
        ("最大回撤", "最大回撤"), (r"基準(?:（[^）\n]*）| *[A-Z][A-Z.\-]*)? *的?(?:同期)?報酬率?", bench))
        for m in re.finditer(label + gap + num, prose)]
    said += [(m[0], m[1], m[2], "相對績效（百分點）") for m in re.finditer(gap + num + r"\**(?= *個?百分點)", prose)]
    signed = ("淨損益（美元）", "一週報酬率", bench, "相對績效（百分點）")
    for whole, words, value, name in said:
        if "分別" in words:  # 「期初與期末分別是 A 和 B」看不出哪個是哪個，不比
            continue
        if nums[name] == "缺":
            out.append(f"第一章文字寫「{whole.strip()}」，但 結果.json 的{name}是缺")
            continue
        x, want = float(value.replace(",", "")), float(nums[name].strip("%").replace(",", ""))
        if name in signed and value[0] not in "+-" and re.search("虧|賠|跌|負|落後|輸", words):
            x = -x  # 「虧損 1.20%」就是 -1.20%
        if whole.startswith("報酬率") and nums[bench] != "缺" and x == float(nums[bench].strip("%").replace(",", "")):
            continue  # 「基準同期下跌，報酬率 -4.94%」講的是基準
        if x != want and not (name == "最大回撤" and abs(x) == want):
            out.append(f"第一章文字寫「{whole.strip()}」，結果.json 的{name}是 {nums[name]}")
    return out


def cmd_html(a, fetch):
    folder = folder_of(a)
    report, result = folder / "報告.md", folder / "結果.json"
    if not report.is_file() or not result.is_file():
        sys.exit("還沒有 報告.md 或 結果.json。先跑 report。")
    text = read_text(report)
    try:
        nums = json.loads(read_text(result))["顯示"]
    except (ValueError, KeyError, TypeError):
        sys.exit("結果.json 壞了。重跑 report。")
    body, refused = to_html(text, folder)
    page = ('<!DOCTYPE html>\n<html lang="zh-Hant"><head><meta charset="utf-8">\n'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; img-src data:; style-src \'unsafe-inline\'">\n'
            f'<title>{html.escape("一週績效報告")}</title>\n<style>{CSS}</style></head>\n<body>\n{body}\n</body></html>\n')
    (folder / "報告.html").write_text(page, encoding="utf-8")
    print("寫好 報告.html。用瀏覽器打開 → 列印 → 另存 PDF（紙張 A4，關掉頁首頁尾）。")
    print(f"還有 {text.count('待補：')} 個「待補」沒寫。")
    for src in refused:
        print(f"沒放進來的圖（只收這個資料夾裡的圖檔）：{src}")
    diff = compare_numbers(text, nums)
    if diff:
        print("數字跟 結果.json 不一致：\n  " + "\n  ".join(diff))
    else:
        print("第一章：指標表跟 結果.json 一致，文字裡找得到的數字也一致。")
    print("換過寫法的句子和其他章節，程式不一定看得到，請自己再對一次。")


# ---------- 打包 ----------
TEXT_TYPES = {".csv", ".json", ".md", ".txt", ".py", ".yml", ".yaml", ".toml", ".ini", ".html", ".log", ".har",
              ".ipynb", ".js", ".ts", ".sh", ".r"}
SHOT_TYPES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".pdf"}
# 字元只收 ASCII：\w 連中文都算，沒標點的長句會被當成金鑰
NAMED = re.compile(  # 名稱＝值
    r"(?i)(?:api[_-]?key|user[_-]?key|secret|token|password|authorization)[\"']?\s*[:=]\s*[\"']?(?:bearer\s+)?"
    r"[A-Za-z0-9_\-.+/=]{16,}", re.ASCII)
SHAPE = re.compile(  # 看長相就像金鑰，不管前面寫什麼
    r"(?i)eyJ[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{10,}|\bsk-[A-Za-z0-9_\-]{20,}"
    r"|(?<![A-Za-z0-9_/\-.])(?=[A-Za-z0-9_\-]*[0-9])(?=[A-Za-z0-9_\-]*[A-Za-z])[A-Za-z0-9_\-]{48,}(?![A-Za-z0-9_/\-.])",
    re.ASCII)
ACCOUNT = r"(?:user_?name|g?cid|(?:real|demo)_?cid|(?:customer|account|user)_?id|e_?mail|(?:first|last|full)_?name|phone)"
PERSONAL = re.compile(
    r"(?i)[A-Z0-9._%+\-]+@[A-Z0-9\-]+\.[A-Z0-9.\-]*[A-Z]"
    rf"|[\"']{ACCOUNT}[\"']\s*:(?!\s*(?:null|None|\"\"|''|0\b))")
ASSIGNED = re.compile(rf"(?i)\b{ACCOUNT}\s*=\s*(?:[\"'][^\"'\s]+[\"']|\d{{4,}})")  # 程式裡寫死的帳號
HEADER = re.compile(rf"(?i)(?:^|[,;\t])\s*[\"']?{ACCOUNT}[\"']?\s*(?=[,;\t]|$)")  # CSV 的欄位名稱
CODE_TYPES = {".py", ".js", ".ts", ".r", ".sh", ".ipynb"}
# 程式裡 api_key = settings.public_key 這種沒加引號的變數名稱，不是金鑰
VARIABLE = re.compile(r"(?i)(?:key|secret|token|password|authorization)\s*[:=]\s*"
                      r"(?:[A-Za-z_]+(?:\.[A-Za-z_]+)*|(?-i:[a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)+))(?![A-Za-z0-9_\-.+/=])")
OUTPUTS = {"報告.md", "報告.html", "附件.zip"}


def collect(folder: Path) -> tuple[dict, list]:
    """回傳 ({zip 裡的名字: 內容}, 沒收的檔)。"""
    files, skipped = {}, []
    for name in (LOG, TRADES, UNFILLED, NAV, STRATEGY, "核對.md", "結果.json"):
        path = folder / name
        if path.is_file() and not path.is_symlink():
            files[name] = path.read_bytes()
    s = load_settings(folder)
    public = {k: v for k, v in s.items() if not k.startswith("_") and k not in ("姓名", "學號")}
    files[SETTINGS] = json.dumps(public, ensure_ascii=False, indent=2).encode("utf-8")
    for sub, types in (("截圖", SHOT_TYPES), ("api", TEXT_TYPES), (MINE, TEXT_TYPES), ("圖", {".png"})):
        for path in sorted((folder / sub).rglob("*")):
            rel = path.relative_to(folder)
            if path.is_dir():
                continue
            if (path.is_symlink() or any(p.startswith(".") or p == "__pycache__" for p in rel.parts)
                    or ".env" in path.name.lower() or path.suffix.lower() not in types):
                skipped.append(rel.as_posix())
            else:
                files[rel.as_posix()] = path.read_bytes()
    skipped += [p.name for p in sorted(folder.iterdir()) if not p.name.startswith(".") and p.name not in OUTPUTS
                and (p.name not in files if p.is_file() else p.name not in ("截圖", "api", MINE, "圖"))]
    for path in [*sorted((SKILL / "scripts").glob("*.py")), SKILL / "requirements.txt", SKILL / "SKILL.md"]:
        if path.is_file():
            files[f"程式/{path.name}"] = path.read_bytes()
    return files, skipped


def scan_text(name: str, data: bytes) -> str | None:
    """給掃描用的文字。筆記本只看程式碼和文字輸出，圖片輸出是一長串亂碼，會被誤認成金鑰。"""
    text = decode(data)
    if text is None or not name.lower().endswith(".ipynb"):
        return text
    try:
        book = json.loads(text)
    except ValueError:
        return text
    out = []

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k.startswith("image/") and k != "image/svg+xml":
                    continue
                if isinstance(v, (str, int)):
                    out.append(json.dumps({k: v}, ensure_ascii=False))
                walk(v)
        elif isinstance(x, list):
            if all(isinstance(v, str) for v in x):
                out.append("".join(x))
            else:
                for v in x:
                    walk(v)
        elif isinstance(x, str):
            out.append(x)

    walk(book)
    return "\n".join(out)


def looks_secret(name: str, line: str) -> bool:
    if SHAPE.search(line):
        return True
    # .sh 和筆記本的 %env、!export 沒加引號也是真的值，不是變數名稱
    if Path(name).suffix.lower() in CODE_TYPES - {".sh"} and line.lstrip()[:1] not in ("%", "!"):
        line = VARIABLE.sub("", line)
    return bool(NAMED.search(line))


def cmd_pack(a, fetch):
    folder = folder_of(a)
    if not (folder / "結果.json").is_file():
        sys.exit("還沒有 結果.json 和 核對.md。先跑 report。")
    files, skipped = collect(folder)
    s = load_settings(folder)
    found, personal, unread = [], [], []
    mine = [s[k] for k in ("姓名", "學號") if len(s[k]) >= 2]
    for name, data in files.items():
        if any(x.lower() in name.lower() for x in mine):
            personal.append(f"檔名 {name}")
        if Path(name).suffix.lower() not in TEXT_TYPES:
            continue
        text = scan_text(name, data)
        if text is None:
            unread.append(name)
            continue
        kind = Path(name).suffix.lower()
        for n, line in enumerate(text.splitlines(), start=1):
            where = name if kind == ".ipynb" else f"{name} 第 {n} 行"  # 筆記本抽出文字後，行號跟檔案不同
            if looks_secret(name, line) and where not in found:
                found.append(where)
            if not name.startswith("程式/") and (
                    any(x.lower() in line.lower() for x in mine) or PERSONAL.search(line)
                    or (kind in CODE_TYPES and ASSIGNED.search(line)) or (kind == ".csv" and n == 1 and HEADER.search(line))):
                if where not in personal:
                    personal.append(where)
    if found or personal or unread:
        (folder / "附件.zip").unlink(missing_ok=True)
    if unread:
        sys.exit("停下來，沒有打包。這些檔讀不出文字，沒辦法檢查：" + "、".join(unread) + "。另存成 UTF-8 後重跑。")
    if found:
        sys.exit("停下來，沒有打包。這些地方像是金鑰（內容不印出來）：" + "、".join(found)
                 + "。是金鑰就刪掉再重跑，外流過就去撤銷；不是金鑰就換個寫法。")
    if personal:
        sys.exit("停下來，沒有打包。這些地方像是姓名或學號、email、帳號資料：" + "、".join(personal) + "。拿掉或改檔名後重跑。")
    with zipfile.ZipFile(folder / "附件.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    print(f"寫好 附件.zip（{len(files)} 個檔）。姓名與學號已從附件的 設定.json 拿掉。")
    if skipped:
        print("沒收進去的檔：" + "、".join(skipped) + f"。自己的程式放 {MINE}/，API 回應放 api/。")
    print("交之前請自己打開每張截圖，確認沒有姓名、帳號、email、金鑰。程式看不懂圖片和 PDF 的內容。")


def main(argv=None, fetch=fetch_close):
    ap = argparse.ArgumentParser(description="用自己的紀錄產生期末報告。不下單。")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, f, text in (("init", cmd_init, "建立空白範本"), ("report", cmd_report, "算績效、畫圖、產生報告"),
                          ("html", cmd_html, "報告.md 轉 html"), ("pack", cmd_pack, "打包附件")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--dir", default="hw", help="作業資料夾（預設 hw）")
        p.set_defaults(f=f)
        if name == "report":
            p.add_argument("--position", help="第三章要講哪一筆（部位編號）。預設挑損益絕對值最大的")
            p.add_argument("--force", action="store_true", help="覆蓋已經寫過的 報告.md")
    a = ap.parse_args(argv)
    try:
        a.f(a, fetch)
    except PermissionError as e:
        sys.exit(f"寫不進 {Path(e.filename or '').name}。用 Excel 開著就先關掉；沒有的話，是這個資料夾不能寫，換一個位置。")
    except Exception as e:  # 同學不需要看 traceback
        sys.exit(f"沒做完（{type(e).__name__}：{e}）。請檢查資料夾裡的檔案，或把這行訊息貼給 AI 看。")


if __name__ == "__main__":
    main()
