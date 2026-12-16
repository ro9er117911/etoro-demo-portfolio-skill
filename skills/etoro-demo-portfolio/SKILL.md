---
name: etoro-demo-portfolio
description: 用一句中文或英文回測投資組合，並把 10 萬美元（虛擬）照規則分好，產生報告、走勢圖和配置表。資料來自 eToro API，只讀、只用虛擬帳戶（Demo），不下單。使用者說「回測這個組合」「這幾檔平均分會怎樣」「10 萬美元怎麼分」「eToro 虛擬帳戶」「backtest my portfolio」「allocate 100k」時使用。Not for 真錢帳戶、下單、平倉、入金、台股代號。
---

# eToro 虛擬帳戶：一句話回測＋10 萬美元模擬配置

## 不能違反的規則

1. 只用虛擬帳戶。不呼叫網址含 `/real/` 的 API。
2. 這個 skill 沒有下單功能。使用者要求下單時，說「這個 skill 不下單」，請他自己到 eToro 網頁的虛擬投資組合操作。不要自己寫下單程式，也不要改用別的工具下單。
3. 不讀、不印、不搬 `~/.etoro-demo/.env`。使用者把金鑰貼進對話時，請他刪掉那把金鑰，重建一把。
4. 報告裡的數字一律照抄程式輸出。不要自己估，也不要補程式沒算的數字。
5. 結果叫「模擬配置」。不要說成「你應該買」或「保證賺」。
6. 程式失敗就停下來，把錯誤訊息和下一步告訴使用者。不要改用 Yahoo 或其他資料，不要自己另寫程式算，也不要給估計的數字。沒有 eToro 的資料，就沒有結果。

## 步驟

1. 把使用者的話變成設定（見下表）。缺的用預設值。
2. 先用一小段話列出設定：組合、分法、調整頻率、期間、基準、成本、金額。
   - 使用者沒說要哪幾檔股票：停下來問。不要自己選股。
   - 其他項目沒說：用預設值，標明「預設」，直接往下做。
3. 執行程式。`<SKILL_DIR>` 換成這個 `SKILL.md` 所在資料夾的絕對路徑：

   ```bash
   ~/.etoro-demo/venv/bin/python <SKILL_DIR>/scripts/portfolio.py backtest --portfolio GEN:25,FTNT:25,QLYS:25,PANW:25 --rebalance monthly --out etoro_report
   ```

   Windows 的 Python 在 `~/.etoro-demo/venv/Scripts/python.exe`。
   Codex 的沙盒預設不能連網。這個指令要連 `public-api.etoro.com`，請先要求連網許可。
4. 讀 `etoro_report/report.md`，用使用者的語言回報四件事，照這個順序：
   1. 跟基準比，賺得多還是少、跌得深還是淺。
   2. 10 萬美元怎麼分（整張表）。
   3. 歷史上最慘的那段重來一次，會少多少美元。
   4. 這份結果不能證明什麼（至少說「股票是用今天的眼光挑的」和「資料只有約 4 年」）。

   報告裡有「注意」的話，一定要轉告使用者（例如某一檔太新，期間被縮短）。
5. 附上 `report.md`、`equity.png`、`allocation.csv` 的位置。

## 一句話怎麼變成設定

| 使用者說 | 參數 |
|---|---|
| 「GEN、FTNT 各一半」 | `--portfolio GEN:50,FTNT:50` |
| 「AAPL、MSFT、KO 平均分」 | `--portfolio AAPL,MSFT,KO --method equal` |
| 「比較穩的分多一點」「照風險分」 | `--portfolio AAPL,MSFT,KO --method invvol` |
| 「八成 SPY、兩成現金」 | `--portfolio SPY:80,CASH:20` |
| 「買了就不動」 | `--rebalance none` |
| 「每季調一次」 | `--rebalance quarterly`（預設 `monthly`） |
| 「從 2024 年開始」 | `--start 2024-01-01`（預設用最早的資料） |
| 「跟那斯達克 100 比」 | `--benchmark QQQ`（預設 `SPY`） |
| 「5 萬美元」 | `--capital 50000`（預設 `100000`） |
| 「成本算 0.1%」 | `--cost-bps 10`（預設 `15`，是假設值） |
| 「台積電」 | eToro 沒有 2330，用 `TSM`，並告訴使用者這是美國掛牌的 ADR |

## 出錯時

| 訊息 | 做什麼 |
|---|---|
| 找不到金鑰檔、少了 ETORO_API_KEY 或 ETORO_USER_KEY | 停下來。請使用者照 [references/setup.md](references/setup.md) 填金鑰，填好再跑 |
| 401 | 請使用者檢查兩把金鑰有沒有貼反或少貼字 |
| 403 | 請使用者補勾「交易 – 模擬 Read」和「市場資料 Read」 |
| 連不上 eToro | 檢查網路。在 Codex 裡，要求連網許可後重跑 |
| 查不到股票 | 告訴使用者，問他要換哪一檔。不要自己換 |

只想檢查金鑰能不能用：`~/.etoro-demo/venv/bin/python <SKILL_DIR>/scripts/portfolio.py check`

計算方法和已知限制：[references/method.md](references/method.md)
