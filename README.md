# 一句話回測投資組合（eToro 虛擬帳戶）

這是一包 AI skill，Claude Code 和 Codex 都能用。你打一句中文，它會：

1. 用 eToro API 抓股價，回測你說的投資組合。
2. 跟 SPY 比，告訴你賺多少、最慘跌多少。
3. 把 10 萬美元（虛擬）照同一套規則分好。

**只用虛擬帳戶，只讀資料，沒有下單功能。** 結果是模擬配置，不是個人投資建議。這不是 eToro 官方的產品。

範例輸出：[examples/report.md](examples/report.md)

![走勢圖](examples/equity.png)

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

## 填金鑰

1. 開戶、通過身分驗證、建立金鑰，照 [references/setup.md](skills/etoro-demo-portfolio/references/setup.md) 做。
2. 用文字編輯器打開 `~/.etoro-demo/.env`，填兩把金鑰。不要貼到 AI 對話裡。
3. 檢查能不能用：

```bash
~/.etoro-demo/venv/bin/python skills/etoro-demo-portfolio/scripts/portfolio.py check
```

## 用一句話回測

打開 `claude` 或 `codex`，直接說：

> 幫我回測 GEN、FTNT、QLYS、PANW 四檔平均分，每月調整一次，跟 SPY 比。然後告訴我 10 萬美元怎麼分。

也可以這樣說：

- 「八成 SPY、兩成現金，從 2024 年開始，買了就不動。」
- 「AAPL、MSFT、KO 照風險分，跟 QQQ 比。」

用 Codex 時多做兩件事：

1. 允許連網。Codex 預設不讓程式連網，它如果問能不能連 `public-api.etoro.com`，按允許。（我測的時候連網已經先打開，沒看過它問的畫面。）
2. 句子前面加 `$etoro-demo-portfolio`。新版 Codex 預設只先看 skill 的名字，直接點名最穩。

## 為什麼碰不到真錢

1. 金鑰：建立時不要勾「交易 – 真實」。程式看不出你勾了什麼，這一步要自己檢查。
2. 程式：只准呼叫 3 個網址，而且只能讀（[etoro_client.py](skills/etoro-demo-portfolio/scripts/etoro_client.py) 的 `ALLOWED`）。
3. 功能：沒有下單、平倉、入金的程式。

## 限制

資料約 4 年、沒有加回股利、成本是假設值、股票是事後挑的。全文：[references/method.md](skills/etoro-demo-portfolio/references/method.md)

## 測試

不用金鑰，不連網：

```bash
~/.etoro-demo/venv/bin/python tests/test_offline.py
```

## 授權

MIT
