---
name: etoro-demo-portfolio
description: 用一句中文或英文回測投資組合，把 10 萬美元（虛擬）照規則分好，產生報告、績效圖和配置表；也用使用者自己的紀錄產生一週模擬交易的期末報告。股價預設來自 Yahoo Finance，不用金鑰；eToro API 是選用。不下單。使用者說「回測這個組合」「這幾檔平均分會怎樣」「10 萬美元怎麼分」「用 Yahoo 股價算」「畫績效圖」「期末報告」「期末作業」「一週績效報告」「eToro 虛擬帳戶」「backtest my portfolio」「allocate 100k」時使用。Not for 真錢帳戶、下單、平倉、入金、台股代號。
---

# 投資組合回測＋10 萬美元模擬配置＋期末報告

股價預設從 Yahoo Finance 抓（用 [yfinance](https://github.com/ranaroussi/yfinance) 套件，非 Yahoo 官方）。不用開戶，不用金鑰。

## 不能違反的規則

1. 只碰虛擬帳戶。不呼叫網址含 `/real/` 的 API。
2. 這個 skill 沒有下單功能。使用者要求下單時，說「這個 skill 不下單」，請他自己到 eToro 網頁的虛擬投資組合操作。不要自己寫下單程式，也不要改用別的工具下單。
3. 不讀、不印、不搬 `~/.etoro-demo/.env`。使用者把金鑰貼進對話時，請他刪掉那把金鑰，重建一把。
4. 數字一律照抄程式的輸出（`report.md`、圖、`結果.json`）。不要自己估，也不要補程式沒算的數字。Beta 只在 `dashboard.png` 上，要講就看圖照抄。
5. 結果叫「模擬配置」。不要說成「你應該買」或「保證賺」。
6. 不要自己換資料來源。預設 Yahoo；使用者說要用 eToro，才加 `--source etoro`。程式失敗就停下來，把錯誤訊息和下一步告訴使用者。不要自己另寫程式算，也不要給估計的數字。

## 回測步驟

1. 把使用者的話變成設定（見下表）。缺的用預設值。
2. 先用一小段話列出設定：組合、分法、調整頻率、期間、基準、成本、金額、資料來源。
   - 使用者沒說要哪幾檔股票：停下來問。不要自己選股。
   - 其他項目沒說：用預設值，標明「預設」，直接往下做。
3. 執行程式。`<SKILL_DIR>` 換成這個 `SKILL.md` 所在資料夾的絕對路徑：

   ```bash
   ~/.etoro-demo/venv/bin/python <SKILL_DIR>/scripts/portfolio.py backtest --portfolio GEN:25,FTNT:25,QLYS:25,PANW:25 --rebalance monthly --out portfolio_report
   ```

   Windows 的 Python 在 `~/.etoro-demo/venv/Scripts/python.exe`。
   Codex 的沙盒預設不能連網，請先要求連網許可。要允許的網站：
   - `query1.finance.yahoo.com`、`query2.finance.yahoo.com`、`fc.yahoo.com`
   - 有些地區 Yahoo 會先要求同意條款，yfinance 這時可能再連 `guce.yahoo.com`、`consent.yahoo.com`（程式碼裡有，沒實際遇過）
4. 讀 `portfolio_report/report.md`，用使用者的語言回報四件事，照這個順序：
   1. 跟基準比，賺得多還是少、跌得深還是淺。
   2. 10 萬美元怎麼分（整張表）。
   3. 歷史上最慘的那段重來一次，會少多少美元。
   4. 這份結果不能證明什麼（至少說「股票是用今天的眼光挑的」和實際回測了幾年）。

   報告裡有「注意」的話，一定要轉告使用者（例如某一檔太新，期間被縮短）。
5. 附上 `report.md`、四張圖、`allocation.csv` 的位置，和報告第 6 節的 Yahoo 股價頁連結。

## 一句話怎麼變成設定

| 使用者說 | 參數 |
|---|---|
| 「GEN、FTNT 各一半」 | `--portfolio GEN:50,FTNT:50` |
| 「AAPL、MSFT、KO 平均分」 | `--portfolio AAPL,MSFT,KO --method equal` |
| 「比較穩的分多一點」「照風險分」 | `--portfolio AAPL,MSFT,KO --method invvol` |
| 「八成 SPY、兩成現金」 | `--portfolio SPY:80,CASH:20` |
| 「買了就不動」 | `--rebalance none` |
| 「每季調一次」 | `--rebalance quarterly`（預設 `monthly`） |
| 「從 2024 年開始」 | `--start 2024-01-01`（預設往回看 4 年；用 eToro 時是全部資料） |
| 「算到 6 月底」 | `--end 2026-06-30`（預設最新的收盤） |
| 「跟那斯達克 100 比」 | `--benchmark QQQ`（預設 `SPY`） |
| 「5 萬美元」 | `--capital 50000`（預設 `100000`） |
| 「成本算 0.1%」 | `--cost-bps 10`（預設 `15`，是假設值） |
| 「台積電」 | 這裡只算美元，用 `TSM`，並告訴使用者這是美國掛牌的 ADR |
| 「用 eToro 的資料」 | `--source etoro`（選用，要金鑰） |

## 每張圖在看什麼

每張圖底部都寫了資料來源和期間。藍色是組合，灰色是基準；格子圖藍色是賺（或贏），橘色是賠（或輸）。`*` 是不滿一個月或不滿一年。

| 檔案 | 在看什麼 |
|---|---|
| `equity.png` | 上面是虛擬淨值怎麼走；下面是回撤（從之前最高點往下幾 %）。標出最深那次的高點和低點 |
| `dashboard.png` | 一頁總覽：累積報酬線、指標表（含波動、最大回撤、Sharpe、Beta、贏基準的月份比例）、每月贏或輸基準幾個百分點 |
| `monthly.png` | 組合自己每個月和每年賺賠幾 %。月報酬不含第一天的買進成本 |
| `holdings.png` | 每一檔自己的走勢對基準，和期間報酬排行。個股不含交易成本和股利 |

Beta：基準動 1%，組合平均跟著動幾 %。

期末報告 `圖/` 裡的圖，看 [references/homework.md](references/homework.md) 的「報告裡的圖在看什麼」。

## 產生期末報告

一週模擬交易的作業（五章報告＋附件）。先讀 [references/homework.md](references/homework.md)。

先告訴使用者：作業原文要用 eToro API 讀行情和虛擬帳戶；這個工具預設用 Yahoo，也不讀帳戶。可不可以這樣做，以老師公告為準。

程式是 `<SKILL_DIR>/scripts/homework.py`，`--dir` 預設 `hw`。

1. **建資料夾**：

   ```bash
   ~/.etoro-demo/venv/bin/python <SKILL_DIR>/scripts/homework.py init --dir hw
   ```

2. **帶使用者記錄**：照 homework.md 一張一張問。只記使用者講的或畫面上看得到的。不替他編淨值、成交、指標值或決策理由。
3. **算績效**：

   ```bash
   ~/.etoro-demo/venv/bin/python <SKILL_DIR>/scripts/homework.py report --dir hw
   ```

   產生 `報告.md`、`核對.md`、`結果.json`、`圖/`、`api/`。要指定第三章講哪一筆，加 `--position 部位編號`。
4. **念核對清單**：把 `核對.md` 的項目告訴使用者。原因要他說，不要猜。紀錄改過要重跑；`報告.md` 已經存在時不會覆蓋，加 `--force` 才會重做。用 `--force` 前先另存一份，寫過的段落才不會不見。
5. **寫「待補」的段落**：
   - 只能依作業資料夾裡的檔案寫。
   - 每個數字照抄程式輸出。
   - 檔案裡看得到的寫成事實；推論的句子開頭寫「推測：」。
   - 缺資料就寫缺。
   - 為什麼下單、為什麼否決建議、自己核對了什麼：問使用者，不要替他編。
   - 不把回測當本週成交，不推估全年獲利。
6. **檢查**：

   ```bash
   ~/.etoro-demo/venv/bin/python <SKILL_DIR>/scripts/homework.py html --dir hw
   ```

   看它印出的「待補」個數和第一章數字是否一致。這個檢查只看第一章，換過寫法的句子也可能看不到；其他數字請使用者自己逐一核對。
7. **打包**（`待補` 寫完、使用者看過之後）：

   ```bash
   ~/.etoro-demo/venv/bin/python <SKILL_DIR>/scripts/homework.py pack --dir hw
   ```

   它看到金鑰、姓名、學號、email 或帳號欄位會停下來。使用者自己的 Agent 程式要放 `我的程式/`，eToro 的回應範例放 `api/`，才會打包。

   請使用者用瀏覽器把 `報告.html` 列印成 PDF，並打開每張截圖確認沒有個資。

## 出錯時

| 訊息 | 做什麼 |
|---|---|
| 沒有裝 yfinance／沒有裝 markdown | 請使用者重跑 `install.py` |
| Yahoo 說太快了（限流） | 過幾分鐘再跑。不要一直重試 |
| Yahoo 查不到「代號」 | 請使用者到 https://finance.yahoo.com 查代號，問他要換哪一檔。每一檔都查不到就先查網路 |
| 連不上 Yahoo | 檢查網路。在 Codex 裡，要求連網許可後重跑 |
| Yahoo 沒有給每日股價／已收盤的股價 | 告訴使用者，問他要換哪一檔 |
| 是用某某幣別計價 | 這裡只算美元。台股改用美國掛牌的 ADR，例如 TSM |
| 不是股票或 ETF | 指數、加密貨幣、期貨不算。問使用者要不要改用 ETF |
| 在某日之後沒有股價／不到 60 個交易日 | 請使用者把開始日期往前調 |
| 每日淨值.csv 沒有期間內可用的紀錄 | 檢查 `每日淨值.csv` 和 `設定.json` 的日期 |
| 寫不進某個檔 | 請使用者關掉 Excel 再跑；不是 Excel 的話，換一個能寫的資料夾 |
| 某一列的格數不對、不採用 | 那一列的數字有逗號，或少了空欄位的逗號。照畫面改好再跑 |

只想檢查抓不抓得到股價：`~/.etoro-demo/venv/bin/python <SKILL_DIR>/scripts/portfolio.py check`

## 選用：eToro

只有使用者說要用 eToro 時才看這段。先照 [references/setup.md](references/setup.md) 填金鑰。檢查：`portfolio.py check --source etoro`。回測加 `--source etoro`。Codex 要允許連 `public-api.etoro.com`。

| 訊息 | 做什麼 |
|---|---|
| 找不到金鑰檔、少了 ETORO_API_KEY 或 ETORO_USER_KEY | 停下來。請使用者照 setup.md 填金鑰，填好再跑 |
| 401 | 請使用者檢查兩把金鑰有沒有貼反或少貼字 |
| 403 | 請使用者補勾「交易 – 模擬 Read」和「市場資料 Read」 |
| 連不上 eToro | 檢查網路。在 Codex 裡，要求連網許可後重跑 |
| eToro 查不到股票 | 告訴使用者，問他要換哪一檔。不要自己換 |

計算方法和已知限制：[references/method.md](references/method.md)
