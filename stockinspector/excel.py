"""把報價寫成 Excel。"""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from .quotes import Quote

COLUMNS = [
    ("日期", "date", None, 12),
    ("股名", "name", None, 14),
    ("股號", "code", None, 9),
    ("市場", "market", None, 7),
    ("股價", "price", "#,##0.00", 10),
    ("漲跌", "change", "+#,##0.00;-#,##0.00;0.00", 10),
    ("漲跌幅(%)", "change_pct", "+0.00;-0.00;0.00", 10),
    ("買進", "bid", "#,##0.00", 10),
    ("賣出", "ask", "#,##0.00", 10),
    ("開盤", "open", "#,##0.00", 10),
    ("昨收", "prev_close", "#,##0.00", 10),
    ("最高", "high", "#,##0.00", 10),
    ("最低", "low", "#,##0.00", 10),
    ("成交量(張)", "volume", "#,##0", 12),
    ("時間", "time", None, 10),
]
COLORED = {"price", "change", "change_pct"}
UP = Font(color="D32F2F")  # 台股習慣：漲紅
DOWN = Font(color="2E7D32")  # 跌綠

LATEST_NAME = "latest_watchlist.xlsx"


class ExcelError(Exception):
    """寫檔失敗，訊息可以直接顯示給使用者。"""


def build_workbook(quotes: list[Quote]) -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = "自選股"

    ws.append([title for title, *_ in COLUMNS])
    header_fill = PatternFill("solid", fgColor="E8EAF6")
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center")

    for quote in quotes:
        ws.append([getattr(quote, attr) for _, attr, *_ in COLUMNS])
        row = ws.max_row
        color = UP if (quote.change or 0) > 0 else DOWN if (quote.change or 0) < 0 else None
        for index, (_, attr, number_format, _) in enumerate(COLUMNS, start=1):
            cell = ws.cell(row=row, column=index)
            if number_format:
                cell.number_format = number_format
            if color is not None and attr in COLORED:
                cell.font = color

    for index, (*_, width) in enumerate(COLUMNS, start=1):
        ws.column_dimensions[ws.cell(row=1, column=index).column_letter].width = width
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    return wb


def write_excel(quotes: list[Quote], out_dir: Path) -> tuple[Path, list[str]]:
    """寫出 watchlist_<資料日期>.xlsx 與 latest_watchlist.xlsx。

    回傳 (日期檔路徑, 警告訊息)。latest 檔若正被 Excel 開著，只會產生警告。
    """
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ExcelError(f"無法建立輸出資料夾：{out_dir}（{exc}）") from exc

    data_date = max((q.date for q in quotes if q.date), default="unknown")
    dated_path = out_dir / f"watchlist_{data_date}.xlsx"
    latest_path = out_dir / LATEST_NAME
    wb = build_workbook(quotes)
    warnings: list[str] = []

    try:
        wb.save(dated_path)
    except PermissionError as exc:
        raise ExcelError(f"{dated_path.name} 正在被其他程式（通常是 Excel）開啟，請關閉後再試。") from exc
    except OSError as exc:
        raise ExcelError(f"無法寫入 {dated_path}（{exc}）") from exc

    try:
        wb.save(latest_path)
    except PermissionError:
        warnings.append(f"{LATEST_NAME} 正在被 Excel 開啟，這次沒有更新它；資料已存到 {dated_path.name}。")
    except OSError as exc:
        warnings.append(f"無法更新 {LATEST_NAME}（{exc}）")

    return dated_path, warnings
