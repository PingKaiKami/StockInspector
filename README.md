# StockInspector

把台股自選股的收盤資料匯出成 Excel。資料來自臺灣證券交易所「基本市況報導網站」的公開報價，上市、上櫃、ETF 都支援，**不需要登入任何帳號**。

## 使用方式（一般使用者）

1. 下載 `StockInspector.exe`，放在固定的位置（例如 `文件\StockInspector`）。不需要安裝 Python。
2. 雙擊開啟。第一次執行時 Windows 可能會跳出「Windows 已保護您的電腦」，按「其他資訊 → 仍要執行」。
3. 在上方輸入股票代號，按「加入」。可以一次貼上多個，例如 `2330 0050 6488`。
4. 按「立即匯出」，Excel 會存到 `文件\StockInspector\`：
   - `watchlist_YYYY-MM-DD.xlsx`：以資料日期命名，每天一份
   - `latest_watchlist.xlsx`：每次都會覆蓋，打開它就是最新結果
5. 想要每天自動匯出：勾選「每週一到五自動匯出」，預設 13:40（台股 13:30 收盤）。電腦當時沒開機的話，開機後會補跑。

> 開啟自動匯出之後，如果把 exe 搬到別的資料夾，請重新勾選一次，排程才會指向新位置。

## Excel 欄位

日期、股名、股號、市場（上市/上櫃）、股價、漲跌、漲跌幅(%)、買進、賣出、開盤、昨收、最高、最低、成交量(張)、時間。漲的顯示紅色，跌的顯示綠色。

## 常見問題

- **假日或休市日匯出**：會拿到最近一個交易日的資料，檔名用的是資料日期，所以不會產生重複的檔案。
- **`latest_watchlist.xlsx` 沒更新**：通常是因為它正被 Excel 開著。資料還是會存到當天的 `watchlist_日期.xlsx`，關掉 Excel 後再匯出一次就會更新。
- **查不到某個代號**：請確認代號正確（例如 `2330`，不用加 `.TW`）。興櫃股票可能不在這個資料來源裡。
- **設定與紀錄存在哪**：`%LOCALAPPDATA%\StockInspector\`（`settings.json`、`stockinspector.log`）。

## 開發者

需要 Python 3.10 以上，建議用 [uv](https://docs.astral.sh/uv/)：

```powershell
uv venv --python 3.12 --python-preference only-managed
uv pip install -r requirements.txt
.venv\Scripts\python.exe main.py            # 開啟視窗
.venv\Scripts\python.exe main.py --export   # 不開視窗直接匯出（排程用）
.venv\Scripts\python.exe -m unittest        # 測試
```

打包成單一執行檔：

```powershell
.\build.ps1
```

產出 `dist\StockInspector.exe`。腳本會先跑測試，測試沒過就不打包。

程式結構：

| 檔案 | 用途 |
| --- | --- |
| `stockinspector/quotes.py` | 呼叫證交所 MIS 公開 API、解析報價 |
| `stockinspector/excel.py` | 產生 Excel |
| `stockinspector/export.py` | 匯出流程（視窗與排程共用），寫紀錄 |
| `stockinspector/scheduler.py` | 註冊/取消 Windows 工作排程（不需系統管理員權限） |
| `stockinspector/config.py` | 使用者設定 |
| `stockinspector/gui.py` | tkinter 視窗介面 |
