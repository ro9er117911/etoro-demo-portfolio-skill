# 一句話回測投資組合（股價來自 Yahoo Finance）

這是一包 AI skill，Claude Code 和 Codex 都能用。不用開戶、不用金鑰，裝完就能說話。你打一句中文，它會：

1. 從 [Yahoo Finance](https://finance.yahoo.com/) 抓股價，回測你說的投資組合。
2. 跟 SPY 比，告訴你賺多少、最慘跌多少，畫四張圖。
3. 把 10 萬美元（虛擬）照同一套規則分好。
4. 用你自己的紀錄，幫你整理一週模擬交易的期末報告。

**沒有下單功能。** 結果是模擬配置，不是個人投資建議。這不是 Yahoo 或 eToro 的官方產品。

名字裡有 eToro，是因為一開始只用 eToro API 抓股價、配的是 eToro 虛擬帳戶；現在預設改用 Yahoo，名字沒有改。

## 範例

四檔平均分、每月調回原比例、跟 SPY 比（2022-11-17 到 2026-12-15）。全文：[examples/report.md](examples/report.md)

![回測總覽](examples/dashboard.png)

自己查股價：[GEN](https://finance.yahoo.com/quote/GEN/history/)、[FTNT](https://finance.yahoo.com/quote/FTNT/history/)、[QLYS](https://finance.yahoo.com/quote/QLYS/history/)、[PANW](https://finance.yahoo.com/quote/PANW/history/)、[SPY](https://finance.yahoo.com/quote/SPY/history/)

## 安裝

先準備好：Python 3.9 以上、Git，以及 Claude Code 或 Codex。

```bash
git clone https://github.com/ro9er117911/etoro-demo-portfolio-skill
```

```bash
cd etoro-demo-portfolio-skill
```

用 Claude Code：

```bash
python3 install.py claude
```

用 Codex：

```bash
python3 install.py codex
```

Windows 把 `python3` 換成 `python`。（Windows 還沒實測。）

以前裝過的人也要重跑一次，才會裝到新的套件。

檢查抓不抓得到股價：

```bash
~/.etoro-demo/venv/bin/python skills/etoro-demo-portfolio/scripts/portfolio.py check
```

## 用一句話回測

打開 `claude` 或 `codex`，直接說：

> 幫我回測 GEN、FTNT、QLYS、PANW 四檔平均分，每月調整一次，跟 SPY 比。然後告訴我 10 萬美元怎麼分。

也可以這樣說：

- 「八成 SPY、兩成現金，從 2024 年開始，買了就不動。」
- 「AAPL、MSFT、KO 照風險分，跟 QQQ 比。」

沒說開始日期，就往回看 4 年。

用 Codex 時多做兩件事：

1. 允許連網。Codex 預設不讓程式連網。抓股價會連 `query1.finance.yahoo.com`、`query2.finance.yahoo.com`、`fc.yahoo.com`。
2. 句子前面加 `$etoro-demo-portfolio`。新版 Codex 預設只先看 skill 的名字，直接點名最穩。

## 期末報告

一週模擬交易的作業可以這樣說：

> 幫我建期末作業的資料夾。

> 用我的紀錄產生期末報告。

**先看老師公告：** 作業原文要用 eToro API 讀行情和虛擬帳戶。這個工具預設用 Yahoo，也不讀你的帳戶。

淨值和成交要你自己記，Yahoo 只有股價，沒有你的帳戶。你自己的 Agent 程式放進 `hw/我的程式/`，會一起打包。做法看 [references/homework.md](skills/etoro-demo-portfolio/references/homework.md)。格式範例在 [examples/homework_sample/](examples/homework_sample/)（假資料）。

## 資料來源

- 股價頁：`https://finance.yahoo.com/quote/代號/history/`
- 抓資料的套件：[yfinance](https://github.com/ranaroussi/yfinance)。它不是 Yahoo 官方套件，可能被限流，Yahoo 改版時也可能壞掉。
- 資料供個人學習。使用前請看 [Yahoo 的使用條款](https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html)。

## 選用：改用 eToro API

想用 eToro 的股價，才需要開戶和金鑰。

1. 開戶、通過身分驗證、建立金鑰，照 [references/setup.md](skills/etoro-demo-portfolio/references/setup.md) 做。
2. 用文字編輯器打開 `~/.etoro-demo/.env`，填兩把金鑰。不要貼到 AI 對話裡。
3. 檢查能不能用：

```bash
~/.etoro-demo/venv/bin/python skills/etoro-demo-portfolio/scripts/portfolio.py check --source etoro
```

之後跟 AI 說「用 eToro 的資料」。

## 為什麼碰不到真錢

1. 程式沒有下單、平倉、入金的功能。
2. 預設只讀 Yahoo 的股價，不連任何帳戶。
3. 選用 eToro 時：只准呼叫 3 個網址，而且只能讀（[etoro_client.py](skills/etoro-demo-portfolio/scripts/etoro_client.py) 的 `ALLOWED`）。建金鑰時不要勾「交易 – 真實」。程式看不出你勾了什麼，這一步要自己檢查。

## 限制

預設只看 4 年、沒有加回股利、成本是假設值、股票是事後挑的。全文：[references/method.md](skills/etoro-demo-portfolio/references/method.md)

## 測試

不用金鑰，不連網：

```bash
~/.etoro-demo/venv/bin/python tests/test_offline.py
```

```bash
~/.etoro-demo/venv/bin/python tests/test_charts.py
```

```bash
~/.etoro-demo/venv/bin/python tests/test_homework.py
```

## 授權

MIT
