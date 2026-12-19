# StockInspector

把 Yahoo 台股自選股頁面匯出成 Excel，使用 Selenium 登入與抓取動態頁面，再用 pandas / openpyxl 產生檔案。

## 安裝

需要 Python 3.10 或更新版本。

先確認目前版本：

```powershell
python --version
```

如果尚未安裝 Python，或版本低於 3.10，可以用 Windows 內建的 `winget` 安裝。以下範例安裝 Python 3.12：

```powershell
winget install -e --id Python.Python.3.12
```

安裝後請重新開啟 PowerShell，再確認版本：

```powershell
python --version
pip --version
```

接著安裝專案套件：

```powershell
python -m pip install -r requirements.txt
```

如果 Selenium 第一次啟動瀏覽器時需要 driver，它會透過 Selenium Manager 自動處理。

## 桌面 App

雙擊 `開啟自選股.bat`，或執行：

```powershell
python app.py
```

第一次使用時按「登入 Yahoo」，在跳出的瀏覽器完成登入並看到自選股後，關閉那個視窗，App 就會自動抓取。這個視窗是一般的瀏覽器，不是由 Selenium 開啟。

- **自選股**：點欄名選取整欄，拖曳或按住 Shift 可選多欄，`Ctrl+C` 複製後可貼到 Excel
- **歷史檔案**：查看之前每天的資料
- **每日排程**：設定每天自動抓取的時間
- **設定**：切換介面風格（靜水／投資手帳）、複製時是否包含欄名、抓取用的瀏覽器

設定存在 `settings.json`。介面字體由 Google Fonts 載入，離線時會改用 Windows 內建字體。

以下是命令列用法，兩者共用同一份登入狀態與輸出檔案。

## 第一次登入

```powershell
python main.py login
```

程式會開啟 Yahoo 自選股頁面。請手動完成 Yahoo 登入，看到自選股資料後回到終端機按 Enter。登入狀態會保存在：

```text
.selenium_profile/
```

之後自動抓取會沿用這份瀏覽器 session，不需要把帳號密碼寫進程式。

## Google 顯示「目前無法登入帳戶」

如果你用 Google 帳號登入 Yahoo，Google 可能會擋 Selenium 開出的瀏覽器，畫面會顯示「目前無法登入帳戶」或「這個瀏覽器或應用程式可能有安全疑慮」。這不是帳號密碼錯誤，而是 Google 對自動化瀏覽器的風控。

建議改用 debug browser 流程：

```powershell
.\open_debug_browser.ps1
```

它會開一個獨立的 Chrome 視窗。請在這個視窗手動登入 Yahoo / Google，直到看到自選股資料。

登入成功後，保留這個瀏覽器開著，另開一個 PowerShell 執行：

```powershell
python main.py scrape --browser chrome --debugger-address 127.0.0.1:9222
```

如果要讓每日排程沿用同一份登入狀態，請先關閉這個 debug browser，再用它的 profile 執行抓取：

```powershell
python main.py scrape --browser chrome --profile-dir .manual_browser_profile/chrome
```

如果你想用 Edge：

```powershell
.\open_debug_browser.ps1 -Browser edge
python main.py scrape --browser edge --debugger-address 127.0.0.1:9222
python main.py scrape --browser edge --profile-dir .manual_browser_profile/edge
```

這個方式的重點是：登入動作由你在正常瀏覽器中完成，程式只負責讀取已登入後的自選股資料。

## 手動匯出 Excel

```powershell
python main.py scrape
```

輸出檔案：

```text
outputs/watchlist_YYYY-MM-DD.xlsx
outputs/latest_watchlist.xlsx
```

`latest_watchlist.xlsx` 每次執行都會覆蓋，適合直接打開看最新結果。

如果抓取失敗，程式會把截圖與 HTML 存在：

```text
debug/
```

## 用滑鼠選取並複製整欄

```powershell
python main.py view
```

會把最新一次匯出的資料開成瀏覽器表格（`outputs/latest_watchlist.html`）：

- 點欄名：選取整欄；在欄名上拖曳或按住 Shift 再點：選取連續多欄
- 點列號：選取整列；在儲存格上拖曳：選取範圍
- `Ctrl+A` 全選，`Esc` 取消選取
- `Ctrl+C` 或「複製」按鈕：複製後可直接貼到 Excel

預設只複製資料，要連欄名一起複製請勾選「複製時包含欄名」。

要看其他日期的檔案：

```powershell
python main.py view --file outputs/watchlist_2026-01-02.xlsx
```

## 每日收盤後自動執行

台股 13:30 收盤，建議排程在 13:40 執行。

```powershell
.\register_daily_task.ps1
```

如果你是用 debug browser 成功登入 Google / Yahoo，建議讓排程沿用 `.manual_browser_profile`：

```powershell
.\register_daily_task.ps1 -ProfileDir ".manual_browser_profile/chrome"
```

也可以指定時間：

```powershell
.\register_daily_task.ps1 -At "13:45"
```

如果要看等價的 `schtasks` 指令：

```powershell
python main.py task-command
```

## 欄位

Excel 會輸出：

- 日期
- 股名
- 股號
- 股價
- 漲跌
- 漲跌幅(%)
- 買進
- 賣出
- 開盤
- 昨收
- 最高
- 最低
- 成交量(張)
- 時間(CST)

## 常見狀況

如果 Yahoo 要求重新登入，請再執行一次：

```powershell
python main.py login
```

若無頭模式抓不到資料，可以用可視化瀏覽器除錯：

```powershell
python main.py scrape --headed
```
