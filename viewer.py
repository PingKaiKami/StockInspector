"""把匯出的 Excel 轉成可用滑鼠選取、複製的單一 HTML 表格。"""

from __future__ import annotations

import html
import json
from pathlib import Path

from openpyxl import load_workbook


def write_viewer(xlsx_path: Path, html_path: Path) -> int:
    """讀取 xlsx 第一個工作表並寫出 HTML，回傳資料筆數。"""
    workbook = load_workbook(xlsx_path, read_only=True, data_only=True)
    try:
        rows = [
            ["" if value is None else value for value in row]
            for row in workbook.worksheets[0].iter_rows(values_only=True)
        ]
    finally:
        workbook.close()
    if not rows:
        raise RuntimeError(f"檔案沒有任何資料: {xlsx_path}")

    # "<" 需跳脫，避免資料內容提前結束 <script>。
    data = json.dumps(rows, ensure_ascii=False, default=str).replace("<", "\\u003c")
    page = TEMPLATE.replace("__TITLE__", html.escape(xlsx_path.name)).replace("__DATA__", data)
    html_path.write_text(page, encoding="utf-8")
    return len(rows) - 1


TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>自選股 - __TITLE__</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; height: 100vh; display: flex; flex-direction: column;
         font: 14px "Microsoft JhengHei", system-ui, sans-serif; color: #222; background: #fff; }
  #bar { display: flex; flex-wrap: wrap; gap: 8px 16px; align-items: center;
         padding: 8px 12px; border-bottom: 1px solid #ccc; }
  #bar button { font: inherit; padding: 4px 14px; cursor: pointer; }
  #status { color: #555; }
  #wrap { flex: 1; overflow: auto; }
  table { border-collapse: separate; border-spacing: 0; user-select: none; cursor: cell; }
  th, td { padding: 5px 12px; white-space: nowrap;
           border-right: 1px solid #ddd; border-bottom: 1px solid #ddd; }
  td { scroll-margin: 34px 0 0 60px; }
  td.num { text-align: right; font-variant-numeric: tabular-nums; }
  th { background: #f1f3f4; font-weight: 600; }
  thead th { position: sticky; top: 0; z-index: 1; cursor: s-resize; }
  tbody th { position: sticky; left: 0; color: #666; font-weight: 400; cursor: e-resize; }
  thead th:first-child { left: 0; z-index: 2; cursor: pointer; }
  td.sel { background: #d3e8dc; }
  th.sel { background: #107c41; color: #fff; }
</style>
</head>
<body>
<div id="bar">
  <button id="copy" type="button">複製</button>
  <label><input id="headers" type="checkbox"> 複製時包含欄名</label>
  <span id="status" role="status">點欄名選取整欄，拖曳可選多欄或範圍，Ctrl+C 複製</span>
</div>
<div id="wrap"><table id="grid"></table></div>
<script>
const [columns, ...rows] = __DATA__;
const grid = document.getElementById("grid");
const statusEl = document.getElementById("status");
const lastRow = rows.length - 1, lastCol = columns.length - 1;

// r / c 為 -1 代表欄名列 / 列號欄。
function cell(tag, text, r, c) {
  const el = document.createElement(tag);
  el.textContent = text;
  el.dataset.r = r;
  el.dataset.c = c;
  return el;
}
const headRow = grid.createTHead().insertRow();
headRow.append(cell("th", "", -1, -1), ...columns.map((name, c) => cell("th", name, -1, c)));
const body = grid.createTBody();
rows.forEach((row, r) => {
  const tr = body.insertRow();
  tr.append(cell("th", r + 1, r, -1), ...row.map((value, c) => {
    const td = cell("td", value, r, c);
    if (typeof value === "number") td.className = "num";
    return td;
  }));
});

let mode = null;      // "cell" | "col" | "row" | "all"
let anchor = null, focus = null, dragging = false;

function bounds() {
  if (!anchor || !rows.length) return null;
  const wholeCols = mode === "col" || mode === "all";
  const wholeRows = mode === "row" || mode === "all";
  return {
    r1: wholeCols ? 0 : Math.min(anchor.r, focus.r),
    r2: wholeCols ? lastRow : Math.max(anchor.r, focus.r),
    c1: wholeRows ? 0 : Math.min(anchor.c, focus.c),
    c2: wholeRows ? lastCol : Math.max(anchor.c, focus.c),
  };
}

function paint() {
  const b = bounds();
  for (const el of grid.querySelectorAll("th, td")) {
    const r = +el.dataset.r, c = +el.dataset.c;
    const inRow = b && r >= b.r1 && r <= b.r2, inCol = b && c >= b.c1 && c <= b.c2;
    el.classList.toggle("sel", Boolean(r < 0 ? inCol : c < 0 ? inRow : inRow && inCol));
  }
  statusEl.textContent = b
    ? `已選取 ${b.r2 - b.r1 + 1} 列 × ${b.c2 - b.c1 + 1} 欄，按 Ctrl+C 複製`
    : "尚未選取";
}

function at(event) {
  const el = event.target.closest?.("th, td");
  return el && { r: +el.dataset.r, c: +el.dataset.c, el };
}

grid.addEventListener("mousedown", (event) => {
  const p = at(event);
  if (!p || event.button !== 0) return;
  event.preventDefault();
  document.activeElement?.blur();
  const next = p.r < 0 && p.c < 0 ? "all" : p.r < 0 ? "col" : p.c < 0 ? "row" : "cell";
  if (!(event.shiftKey && anchor && mode === next)) anchor = p;
  mode = next;
  focus = p;
  dragging = true;
  paint();
});
grid.addEventListener("mouseover", (event) => {
  const p = dragging && at(event);
  if (!p) return;
  // 拖到欄名或列號上時，夾在資料範圍內。
  focus = { r: Math.max(p.r, 0), c: Math.max(p.c, 0) };
  if (p.el.tagName === "TD") p.el.scrollIntoView({ block: "nearest", inline: "nearest" });
  paint();
});
window.addEventListener("mouseup", () => { dragging = false; });

document.addEventListener("keydown", (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "a") {
    event.preventDefault();
    mode = "all";
    anchor = focus = { r: 0, c: 0 };
    paint();
  } else if (event.key === "Escape") {
    anchor = null;
    paint();
  }
});

document.addEventListener("copy", (event) => {
  const b = bounds();
  if (!b) return;
  const lines = rows.slice(b.r1, b.r2 + 1);
  if (document.getElementById("headers").checked) lines.unshift(columns);
  const text = lines.map((row) => row.slice(b.c1, b.c2 + 1).join("\t")).join("\r\n");
  event.clipboardData.setData("text/plain", text);
  event.preventDefault();
  statusEl.textContent = `已複製 ${b.r2 - b.r1 + 1} 列 × ${b.c2 - b.c1 + 1} 欄`;
});
document.getElementById("copy").addEventListener("click", () => {
  if (bounds()) document.execCommand("copy");
  else statusEl.textContent = "請先選取要複製的欄位";
});
</script>
</body>
</html>
"""
