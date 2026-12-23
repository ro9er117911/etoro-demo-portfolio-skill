"""期末報告指令的離線測試。基準價用假資料注入，不連網、不用金鑰。
用法：~/.etoro-demo/venv/bin/python tests/test_homework.py"""
import csv
import io
import json
import sys
import tempfile
import zipfile
from contextlib import redirect_stdout
from pathlib import Path

import pandas as pd

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "etoro-demo-portfolio" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import homework as hw  # noqa: E402

# 作業的計算示例。日期、成交都是假資料
NAV = [["2026-12-09 21:00", "100,000", 100000, 0, 0, 0, 0, ""], ["2026-12-11 21:00", "102,000", 70000, 30000, 2000, 2, 0, ""],
       ["2026-12-14 21:00", "98,940", 70000, 30000, -1060, 2, 0, ""], ["2026-12-16 23:30", "101,200", 101200, 0, 0, 0, 0, ""]]
TRADES = [["2026-12-09 22:40", "2026-12-16 22:40", "AAA", "甲", "做空", 40, 5, 100, 60, 800, "1,600", 2, "P1"],
          ["2026-12-09 22:45", "2026-12-14 23:00", "BBB", "乙", "買入", 20, 1, 100, 80, 2000, -400, 0, "P2"]]
LOG = [["2026-12-09 22:30", "AAA", "2026-12-08 收盤", "乖離率", "-2%", "-1%", "做空", 800, "照做", "符合門檻", "v1"]]


def fake(ticker):
    idx = pd.to_datetime(["2026-12-08", "2026-12-10", "2026-12-11", "2026-12-14", "2026-12-15"])
    base = {"SPY": [100, 99, 101, 102, 100.7], "AAA": [100, 98, 90, 70, 60], "BBB": [100, 95, 90, 85, 80]}
    if ticker not in base:
        sys.exit(f"Yahoo 查不到「{ticker}」。")
    return pd.Series(base[ticker], index=idx, dtype=float)


def write(folder, name, rows, encoding="utf-8-sig"):
    with open(folder / name, "w", encoding=encoding, newline="") as f:
        w = csv.writer(f)
        w.writerow(hw.COLUMNS[name])
        w.writerows(rows)


def run(*args, fetch=fake):
    out = io.StringIO()
    with redirect_stdout(out):
        hw.main(list(args), fetch=fetch)
    return out.getvalue()


def stops(*args):
    try:
        run(*args)
    except SystemExit as e:
        return str(e)
    raise AssertionError("應該要停止，但沒有停")


class Box:
    """一個填好的暫存作業資料夾。"""

    def __init__(self, nav=NAV, trades=TRADES, log=LOG, **settings):
        self.args = (nav, trades, log, settings)

    def __enter__(self):
        nav, trades, log, settings = self.args
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name) / "hw"
        run("init", "--dir", str(d))
        s = {**hw.SETTING_DEFAULTS, "姓名": "王測試", "學號": "T1234567", "策略名稱": "測試", "基準理由": "大盤",
             "開始日期": "2026-12-09", "結束日期": "2026-12-16", **settings}
        (d / hw.SETTINGS).write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
        write(d, hw.NAV, nav)
        write(d, hw.TRADES, trades)
        write(d, hw.LOG, log)
        return d

    def __exit__(self, *a):
        self.tmp.cleanup()


def result(d):
    return json.loads((d / "結果.json").read_text(encoding="utf-8"))


def text(d, name="核對.md"):
    return (d / name).read_text(encoding="utf-8")


def test_作業示例():
    with Box() as d:
        run("report", "--dir", str(d))
        r = result(d)
        assert abs(r["淨損益"] - 1200) < 1e-9 and abs(r["報酬率"] - 1.2) < 1e-9 and abs(r["最大回撤"] - 3) < 1e-9
        assert abs(r["基準"]["報酬率"] - 0.7) < 1e-9
        assert r["顯示"]["相對績效（百分點）"] == "+0.50"
        assert r["回撤高點"].startswith("2026-12-11") and r["回撤低點"].startswith("2026-12-14")
        assert (r["基準"]["起日"], r["基準"]["迄日"]) == ("2026-12-08", "2026-12-15")
        assert r["差額"] == 0 and r["各商品"]["AAA"]["損益"] == 1600 and r["所選部位編號"] == "P1"
        report = text(d, "報告.md")
        heads = [report.index(f"## {h}") for h in ("一、投資摘要", "二、策略與 Agent", "三、交易決策", "四、績效歸因", "五、檢討與改進")]
        assert heads == sorted(heads) and "https://finance.yahoo.com/quote/SPY/history/" in report
        api = json.loads((d / "api" / "yahoo_基準_SPY.json").read_text(encoding="utf-8"))
        assert api["資料"][0] == {"日期（紐約）": "2026-12-08", "Close": 100.0}
        assert {p.name for p in (d / "圖").iterdir()} == {"流程.png", "淨值.png", "回撤.png", "對基準.png", "各商品損益.png",
                                                       "損益瀑布.png", "所選交易股價.png", "現金與投入.png"}


def test_基準時間():
    d = pd.Timestamp
    assert hw.ny_cutoff(d("2026-12-23 05:30")) == d("2026-12-21")  # 紐約 12/22 下午 4:30，還不到 5 點
    assert hw.ny_cutoff(d("2026-12-23 06:00")) == d("2026-12-22")
    s = pd.Series([1.0, 2.0], index=pd.to_datetime(["2026-12-23", "2026-12-24"]))
    assert hw.quote(s, d("2026-12-26 09:00"))[0] == d("2026-12-24")  # 12/25 休市


def test_缺日和期末沒清():
    nav = [NAV[0], ["2026-12-11 21:00", "102,000", "", "", "", 1, "", ""]]
    with Box(nav=nav) as d:
        run("report", "--dir", str(d))
        t = text(d)
        for day in ("2026-12-10", "2026-12-12", "2026-12-16"):
            assert f"{day}：缺" in t
        assert "還不到期末日" in t and "期末持倉筆數是 1" in t and "沒填「未成交單數」" in t
        assert result(d)["期末淨值"] == 102000  # 缺的不補


def test_對不上只說需要說明():
    bad = [r[:] for r in TRADES]
    bad[1][10] = -300  # 價差 × 數量是 -400
    bad[0][0] = "2026-12-08 22:00"
    with Box(trades=bad) as d:
        run("report", "--dir", str(d))
        t = text(d)
        assert "差 -100.00。需要你說明" in t  # a
        assert "第 3 列 BBB" in t and "差 100.00" in t  # b
        assert "早於期初紀錄" in t
        assert "其他差額" not in text(d, "報告.md")


def test_數字逗號沒加引號():
    """98,940 沒加引號會變兩格。不能算出 99.90% 的回撤卻說沒問題。"""
    for line in ("2026-12-14 21:00,98,940,0,0,0,0,0,", "2026-12-14 21:00,98,940", "2026-12-14 21:00,98,940,0,0,0,0,0"):
        with Box() as d:
            p = d / hw.NAV
            rows = p.read_text(encoding="utf-8-sig").splitlines()
            rows[3] = line
            p.write_text("\n".join(rows), encoding="utf-8-sig")
            out = run("report", "--dir", str(d))
            assert "每日淨值.csv 第 4 列" in text(d) and "注意：每日淨值.csv 第 4 列" in out, line
            if len(next(csv.reader([line]))) != len(hw.COLUMNS[hw.NAV]):
                assert result(d)["最大回撤"] < 1 and "2026-12-14" in result(d)["缺日"], line


def test_做空和槓桿():
    with Box() as d:  # P1 做空、5 倍槓桿：數量已經是實際部位，不再乘槓桿
        run("report", "--dir", str(d))
        assert "第 2 列 AAA" not in text(d)


def test_分母含現金():
    nav = [["2026-12-09 21:00", 100000, 99000, 1000, 0, 1, 0, ""], ["2026-12-16 23:30", 100100, 100100, 0, 0, 0, 0, ""]]
    with Box(nav=nav, trades=[], 基準代號="現金") as d:
        run("report", "--dir", str(d))
        r = result(d)
        assert abs(r["報酬率"] - 0.1) < 1e-9 and r["基準"]["報酬率"] == 0 and r["最大回撤"] == 0
        assert not (d / "api" / "yahoo_基準_現金.json").exists()


def test_同一天多筆():
    nav = [NAV[0], ["2026-12-09 22:00", 90000, "", "", "", "", "", ""], ["2026-12-09 23:00", 101000, "", "", "", "", "", ""], NAV[3]]
    with Box(nav=nav) as d:
        run("report", "--dir", str(d))
        assert "第 3 列沒有用" in text(d) and result(d)["最大回撤"] == 0


def test_空檔缺檔():
    with Box(trades=[], log=[]) as d:
        (d / hw.UNFILLED).write_bytes(b"")
        (d / hw.STRATEGY).unlink()
        run("report", "--dir", str(d))
        t = text(d)
        assert "沒有任何成交" in t and "缺檔案：策略.md" in t and "未成交.csv 缺欄位" in t
        assert result(d)["所選部位編號"] is None
    with Box(nav=[]) as d:
        assert "沒有期間內可用的紀錄" in stops("report", "--dir", str(d))
    assert "init" in stops("report", "--dir", "不存在的資料夾")


def test_壞格式說第幾列():
    nav = [NAV[0], ["昨天", "很多", "", "", "", "", "", ""], ["2026-13-01 10:00", 1, "", "", "", "", "", ""], NAV[3]]
    bad = [["2026-12-09 22:40", "", "AAA", "", "賣出", "四十", 1, 100, "", "", "", "", "P9"]]
    with Box(nav=nav, trades=bad) as d:
        run("report", "--dir", str(d))
        t = text(d)
        assert "每日淨值.csv 第 3 列" in t and "每日淨值.csv 第 4 列" in t
        assert "第 2 列「方向」" in t and "第 2 列「數量」看不懂：四十" in t and "沒填「平倉損益（美元）」" in t
    with Box() as d:
        (d / hw.SETTINGS).write_text("{壞掉", encoding="utf-8")
        assert "格式壞了" in stops("report", "--dir", str(d))


def test_Excel另存Big5和上午下午():
    with Box() as d:
        write(d, hw.NAV, [["2026/12/9 下午 09:00:00", *NAV[0][1:]], *NAV[1:]], "cp950")
        run("report", "--dir", str(d))
        assert result(d)["期初淨值"] == 100000
    assert hw.moment("2026/12/9 下午 09:00").hour == 21


def test_基準抓不到():
    with Box(基準代號="ZZZ") as d:
        run("report", "--dir", str(d))
        assert result(d)["顯示"]["相對績效（百分點）"] == "缺" and "基準 ZZZ 抓不到" in text(d)


def test_基準價太舊要提醒():
    with Box() as d:
        run("report", "--dir", str(d))
        assert "晚點再跑" not in text(d)
        run("report", "--dir", str(d), fetch=lambda t: fake(t).iloc[:-1])
        assert "基準終點用的是 2026-12-14" in text(d)
        assert "注意：基準終點" in run("report", "--dir", str(d), fetch=lambda t: fake(t).iloc[:-1])
    assert hw.expected_close(pd.Timestamp("2026-12-28 21:00")) == pd.Timestamp("2026-12-24")  # 跳過週末和聖誕節


def test_輸出和本人決定分開():
    with Box(資料來源="eToro API") as d:
        run("report", "--dir", str(d))
        t = text(d, "報告.md")
        assert "| Agent 輸出 | Agent建議 | 做空 |" in t and "| 本人確認 | 理由 | 符合門檻 |" in t
        assert "| Agent 輸出 | 理由" not in t and "換成你實際用的那一段" in t and "「資料來源」" not in t


def test_整張表錯位():
    """每列都沒加引號又漏掉備註，格數剛好對。用現金＋已投資＋未實現抓出來。"""
    lines = ["2026-12-09 21:00,100,000,100000,0,0,0,0", "2026-12-16 23:30,101,200,101200,0,0,0,0"]
    with Box() as d:
        p = d / hw.NAV
        head = p.read_text(encoding="utf-8-sig").splitlines()[0]
        p.write_text("\n".join([head, *lines]), encoding="utf-8-sig")
        assert run("report", "--dir", str(d)).count("差超過 1%") == 2


def test_第一章負數的寫法():
    nums = {"期初淨值（美元）": "100,000.00", "期末淨值（美元）": "98,800.00", "淨損益（美元）": "-1,200.00", "一週報酬率": "-1.20%",
            "最大回撤": "3.00%", "基準（SPY）報酬率": "-4.94%", "相對績效（百分點）": "+3.74"}
    table = "\n".join(f"| {k} | {v} |" for k, v in nums.items())

    def check(line):
        return hw.compare_numbers(f"## 一、投資摘要\n\n{line}\n\n{table}\n\n## 二、\n", nums)
    for good in ("期末淨值下跌至 98,800。", "期末淨值（12/30）為 98,800。", "期初淨值與期末淨值分別為 100,000 和 98,800。",
                 "淨損益 -$1,200。", "淨損益為虧損 US$1,200。", "一週報酬率是 −1.20%。", "領先基準 3.74 個百分點。",
                 "最大回撤 -3.00%。", "基準 SPY 同期下跌，報酬率 -4.94%。", "SPY 也跌，報酬率 -4.94%。", "基準 SPY 同期報酬率 -4.94%。"):
        assert check(good) == [], (good, check(good))
    for bad in ("淨損益 +$1,200。", "淨損益 $1,200。", "本週賠錢，報酬率 1.20%。", "期末淨值（12/30）為 99,800。", "落後基準 3.74 個百分點。",
                "基準 SPY 報酬率 4.94%。", "贏過基準 SPY，報酬率 1.20%。", "跟大盤比，本次操作不差，報酬率 1.20%。", "SPY 是我的基準，報酬率 9.99%。"):
        assert check(bad), bad


def test_第一章文字比對():
    with Box() as d:
        run("report", "--dir", str(d))
        good = text(d, "報告.md")
        for a, b in (("相對基準 SPY 是 +0.50 個", "相對基準 SPY 是 +5.00 個"), ("相對基準 SPY 是 +0.50 個", "落後基準 0.50 個"),
                     ("一週報酬率 1.20%，", "一週報酬率達到 9.99%，"), ("一週報酬率 1.20%，", "一週報酬率為虧損 1.20%，"),
                     ("最大回撤 3.00%，", "最大回撤 **4.00%**，"), ("最大回撤 3.00%，", "最大回撤 3.00%，基準 SPY 報酬率 0.90%，")):
            assert good.count(a) == 1, a
            (d / "報告.md").write_text(good.replace(a, b), encoding="utf-8")
            assert "不一致" in run("html", "--dir", str(d)), b
        same = good.replace("一週報酬率 1.20%，", "一週報酬率達到 **1.20%**，同期基準 SPY 報酬率為 0.70%，").replace("是 +0.50 個", "領先 0.50 個")
        (d / "報告.md").write_text(same, encoding="utf-8")
        assert "不一致" not in run("html", "--dir", str(d))


def test_代號對不上不畫股價():
    wrong = [TRADES[0][:7] + [9000, 8960, 800, 1600, 0, "P1"]]
    with Box(trades=wrong) as d:
        run("report", "--dir", str(d))
        assert "可能不是同一個商品" in text(d) and not (d / "圖" / "所選交易股價.png").exists()


def test_不覆蓋():
    with Box() as d:
        run("report", "--dir", str(d))
        (d / "報告.md").write_text("我寫的", encoding="utf-8")
        run("report", "--dir", str(d))
        run("init", "--dir", str(d))
        assert text(d, "報告.md") == "我寫的" and "王測試" in text(d, hw.SETTINGS)
        run("report", "--dir", str(d), "--force", "--position", "P2")
        assert result(d)["所選部位編號"] == "P2"
        assert "沒有部位編號" in stops("report", "--dir", str(d), "--position", "X")


def test_html安全和數字比對():
    with Box() as d:
        run("report", "--dir", str(d))
        out = run("html", "--dir", str(d))
        assert "一致" in out and "待補" in out
        assert "data:image/png;base64," in text(d, "報告.html")
        (d.parent / "secret.png").write_bytes(b"TOPSECRET")
        (d / ".env").write_text("K=TOPSECRET", encoding="utf-8")
        md = text(d, "報告.md").replace("| 一週報酬率 | 1.20% |", "| 一週報酬率 | 9.90% |") + (
            "\n<script>alert(1)</script>\n\n字<img src=x onerror=alert(2)>\n\n[點](javascript:alert(3))\n\n"
            "![a](../secret.png)\n![b](.env)\n![c](https://example.com/x.png)\n![d][r]\n\n[r]: /etc/hosts\n")
        (d / "報告.md").write_text(md, encoding="utf-8")
        out = run("html", "--dir", str(d))
        page = text(d, "報告.html")
        assert "<script" not in page and "<img src=x" not in page and "javascript:" not in page
        assert "&lt;script&gt;" in page and "VE9QU0VDUkVU" not in page and 'src="http' not in page and 'src="/' not in page
        assert "不一致" in out and "一週報酬率" in out


def test_打包():
    with Box() as d:
        run("report", "--dir", str(d))
        (d / "截圖" / "期初.png").write_bytes(b"x")
        (d / "截圖" / ".env").write_text("ETORO_API_KEY=abc", encoding="utf-8")
        (d / ".env").write_text("ETORO_API_KEY=abc", encoding="utf-8")
        run("pack", "--dir", str(d))
        with zipfile.ZipFile(d / "附件.zip") as z:
            names = z.namelist()
            assert {"截圖/期初.png", "成交明細.csv", "核對.md", "程式/homework.py", "api/yahoo_基準_SPY.json"} <= set(names)
            assert not any(".env" in n or "報告" in n for n in names)
            s = json.loads(z.read("設定.json"))
            assert "姓名" not in s and "學號" not in s and s["策略名稱"] == "測試"
        long_reason = "因為MSFT跌破20日均線而且大盤同時轉弱所以決定照著建議做空但金額減半避免單一商品曝險太高超過原本上限" * 2
        write(d, hw.LOG, [LOG[0][:9] + [long_reason, "v1"]])
        run("pack", "--dir", str(d))
        fake_key = "Ab3" * 30
        (d / "api" / "x.json").write_text('{"x-api-key": "' + fake_key + '"}', encoding="utf-8")
        msg = stops("pack", "--dir", str(d))
        assert "api/x.json 第 1 行" in msg and fake_key not in msg and not (d / "附件.zip").exists()
        (d / "api" / "x.json").write_text('{"note": "王測試"}', encoding="utf-8")
        assert "姓名或學號" in stops("pack", "--dir", str(d))


def test_打包擋個資也收自己的程式():
    with Box() as d:
        assert (d / hw.MINE).is_dir()
        run("report", "--dir", str(d))
        assert "我的程式/ 是空的" in text(d) and "只有 Yahoo 的基準價" in text(d)
        (d / hw.MINE / "agent.py").write_text("MA = 20\n", encoding="utf-8")
        (d / "my_agent.py").write_text("MA = 20\n", encoding="utf-8")
        (d / "api" / "etoro.json").write_text('{"positionID": 123, "instrumentID": 1, "netProfit": 2.5, "CID": 0, "userName": null, "email": ""}', encoding="utf-8")
        run("report", "--dir", str(d))
        assert "我的程式/ 是空的" not in text(d) and "只有 Yahoo 的基準價" not in text(d)
        out = run("pack", "--dir", str(d))
        assert "沒收進去的檔：my_agent.py" in out
        with zipfile.ZipFile(d / "附件.zip") as z:
            assert "我的程式/agent.py" in z.namelist() and "api/etoro.json" in z.namelist()
        for body in ('{"username":"someone"}', '{"CID": 12345678}', '{"note": "a.b@example.com"}'):
            (d / "api" / "etoro.json").write_text(body, encoding="utf-8")
            assert "api/etoro.json 第 1 行" in stops("pack", "--dir", str(d)) and not (d / "附件.zip").exists(), body
        (d / "api" / "etoro.json").unlink()
        (d / "截圖" / "王測試_t1234567.png").write_bytes(b"x")
        assert "檔名 截圖/王測試" in stops("pack", "--dir", str(d))


def test_打包看得懂別的編碼():
    with Box() as d:
        run("report", "--dir", str(d))
        write(d, hw.LOG, [LOG[0][:9] + ["王測試照做", "v1"]], "cp950")
        assert hw.LOG in stops("pack", "--dir", str(d))
        write(d, hw.LOG, LOG, "cp950")
        run("pack", "--dir", str(d))
        for enc in ("utf-16", "utf-16-le", "utf-16-be"):
            (d / "api" / "r.json").write_bytes('{"userName":"CANARY"}'.encode(enc))
            assert "api/r.json" in stops("pack", "--dir", str(d)) and not (d / "附件.zip").exists(), enc
        for junk in (b"\xff\x81\xff", b'{"userName":"CANARY"}\0\0\0', b'{"userName":"CANARY"}\0'):
            (d / "api" / "r.json").write_bytes(junk)
            assert "讀不出文字" in stops("pack", "--dir", str(d)), junk
        (d / "api" / "r.json").unlink()
        (d / "api" / "acct.csv").write_text("Username,CID\nx,1\n", encoding="utf-8")
        assert "api/acct.csv 第 1 行" in stops("pack", "--dir", str(d))


def test_打包分得出變數和金鑰():
    real = "Zx9Kq27LmPw4Rt8VbN3c"
    good = {"a.py": "api_key = settings.etoro_public_key\nuser_key = load_key_from_file(path)\nheaders = {'x-api-key': api_key}\nuser_id = row.user_id\n",
            "s.ipynb": json.dumps({"cells": [{"source": ["api_key = settings.etoro_public_key\n", "x = 1"],
                                              "outputs": [{"data": {"image/png": "iVBORw0KGgo" + "aB3" * 40}}]}]})}
    jwt, dotted = "eyJhbGciOiJIUzI1NiIsInR5cCI6.eyJzdWIiOiIxMjM0NTY3ODkw.sflKxwRJSMeKKF2QT4", "SG.xxx123abc.yyy789def"
    letters = "QwErTyUiOpAsDfGhJkLzXcVb"
    bad = {"g.sh": f"export TOKEN={jwt}", "h.sh": f"export API_KEY={dotted}", "i.sh": f"export TOKEN={letters}", "j.py": f"TOKEN={jwt}",
           "k.py": f"API_KEY={dotted}", "u.ipynb": json.dumps({"cells": [{"source": [f"%env ETORO_TOKEN={letters}\n"]}]}),
           "v.ipynb": json.dumps({"cells": [{"source": [f"!export TOKEN={jwt}\n"]}]}),
           "a.py": f'api_key = "{real}"', "b.py": f"API_KEY={real}", "c.sh": f"export ETORO_API_KEY={real}", "d.py": 'username = "someone"',
           "e.py": "cid = 12345678", "f.txt": "password: correcthorsebattery",
           "s.ipynb": json.dumps({"cells": [{"source": [f'api_key = "{real}"\n']}]}),
           "t.ipynb": json.dumps({"cells": [{"outputs": [{"text": ["mail a.b@example.com\n"]}]}]})}
    with Box() as d:
        run("report", "--dir", str(d))
        for name, body in good.items():
            (d / hw.MINE / name).write_text(body, encoding="utf-8")
        run("pack", "--dir", str(d))
        for f in (d / hw.MINE).iterdir():
            f.unlink()
        for name, body in bad.items():
            (d / hw.MINE / name).write_text(body, encoding="utf-8")
            msg = stops("pack", "--dir", str(d))
            assert f"我的程式/{name}" in msg and real not in msg, name
            (d / hw.MINE / name).unlink()


if __name__ == "__main__":
    tests = [(k, v) for k, v in list(globals().items()) if k.startswith("test_")]
    for name, f in tests:
        f()
        print("通過", name)
    print(f"{len(tests)} 項全部通過")
