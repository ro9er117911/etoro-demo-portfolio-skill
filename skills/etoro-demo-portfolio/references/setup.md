# 選用：設定 eToro API

回測預設用 Yahoo Finance，不用做這一頁。只有想用 eToro 的股價（`--source etoro`）才需要。

## 1. 開戶和身分驗證（KYC）

1. 到 eToro 網頁開戶，驗證 email 和手機。
2. 上傳兩份文件：身分證明（護照最快）和地址證明（例如銀行或水電帳單）。兩份不能是同一張。
3. 等通過。官方說可能要幾天。
4. 不用入金。左上角切到「虛擬投資組合」，裡面有虛擬的 100,000 美元。

## 2. 建立金鑰（只能用網頁版，手機 App 不行）

1. 左上角確認是「虛擬投資組合」。
2. 設定 → 交易 → 往下捲到「API 金鑰管理」。看不到就把視窗拉寬，或檢查身分驗證有沒有通過。
3. 複製「公用金鑰」。這是第一把。
4. 按「建立 API 金鑰」。有環境選項時，只選 Demo。
5. 權限先按「清除」，再勾：

   | 權限 | 這個 skill 要用嗎 |
   |---|---|
   | 市場資料 Read | 要。拿股價 |
   | 交易 – 模擬 Read | 要。確認連到虛擬帳戶 |
   | 交易 – 模擬 Write | 不用。以後想自己寫虛擬下單程式才勾 |

   **不要勾「交易 – 真實」。** 程式看不出你勾了什麼，這一步只能靠你自己檢查。
6. 輸入手機驗證碼，複製新金鑰。這是第二把。

## 3. 把金鑰放進電腦

用文字編輯器打開 `~/.etoro-demo/.env`，填好存檔：

```
ETORO_API_KEY=公用金鑰
ETORO_USER_KEY=你建立的那把金鑰
ETORO_ENV=demo
```

不要貼到 AI 對話裡，不要放進 GitHub。

## 4. 檢查能不能用

```bash
~/.etoro-demo/venv/bin/python <SKILL_DIR>/scripts/portfolio.py check --source etoro
```

`<SKILL_DIR>` 是 `SKILL.md` 所在的資料夾。在 Codex 裡要允許連 `public-api.etoro.com`。錯誤訊息怎麼處理，看 [SKILL.md](../SKILL.md) 的「選用：eToro」。
