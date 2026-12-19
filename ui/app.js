"use strict";
const $ = (id) => document.getElementById(id);
const COMMON = ["股名", "股號", "股價", "漲跌", "漲跌幅(%)", "成交量(張)"];
const HIDDEN = ["日期"]; // 標題已顯示日期
const WEEKDAYS = ["日", "一", "二", "三", "四", "五", "六"];

let settings = { theme: "water", browser: "chrome", copyHeaders: false, waterColumns: "all", noteColumns: "common" };
let sheet = null; // { date, columns, rows, demo }
let viewingOld = false;
let busy = false;

/* ---------- 後端 ---------- */

async function call(name, ...args) {
  const reply = await window.pywebview.api[name](...args);
  if (reply.ok) return reply.data;
  const error = new Error(reply.message);
  error.code = reply.code;
  throw error;
}

// 執行使用者觸發的動作；失敗時把原因顯示出來。
async function attempt(action) {
  try {
    return await action();
  } catch (error) {
    toast(error.message, error.code === "login");
    return undefined;
  }
}

function toast(message, offerLogin = false) {
  $("toast").querySelector("span").textContent = message;
  $("toast").querySelector("[data-login]").hidden = !offerLogin;
  $("toast").hidden = false;
}

/* ---------- 格式 ---------- */

const isNumber = (value) => typeof value === "number";
const price = (n) => n.toLocaleString("en-US", { minimumFractionDigits: n < 100 ? 2 : n < 1000 ? 1 : 0, maximumFractionDigits: 2 });
const percent = (n) => `${n > 0 ? "+" : n < 0 ? "−" : ""}${Math.abs(n).toFixed(2)}%`;
const direction = (n) => (n > 0 ? "up" : n < 0 ? "dn" : "");

function display(name, value) {
  if (value === null || value === undefined) return "–";
  if (!isNumber(value)) return String(value);
  if (name === "漲跌") return value === 0 ? "0.00" : `${value > 0 ? "▲" : "▼"} ${Math.abs(value).toFixed(2)}`;
  if (name === "漲跌幅(%)") return percent(value);
  if (name === "成交量(張)") return value.toLocaleString("en-US");
  return price(value);
}

const weekday = (date) => `星期${WEEKDAYS[new Date(`${date}T00:00`).getDay()]}`;

function chineseDate(date) {
  const digits = ["", "一", "二", "三", "四", "五", "六", "七", "八", "九"];
  const number = (n) => (n < 10 ? digits[n] : `${n < 20 ? "" : digits[Math.floor(n / 10)]}十${digits[n % 10]}`);
  const [, month, day] = date.split("-").map(Number);
  return `${number(month)}月${number(day)}日`;
}

function element(tag, text, className) {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (className) el.className = className;
  return el;
}

/* ---------- 表格 ---------- */

const columnsKey = () => `${settings.theme}Columns`;
let shown = []; // 目前顯示的欄位在 sheet.columns 的索引
let selection = null; // { mode: "col" | "cell" | "all", anchor, focus }
let dragging = false;

function renderSheet() {
  const has = Boolean(sheet);
  $("empty").hidden = has;
  $("wrap").hidden = !has;
  document.querySelector("[data-view=list] footer").hidden = !has;
  $("export").hidden = !has || Boolean(sheet.demo);
  $("refresh").hidden = !has || Boolean(sheet.demo);
  $("back").hidden = !viewingOld && !sheet?.demo;
  $("back").textContent = sheet?.demo ? "離開範例" : "回到最新";
  $("list-meta").replaceChildren();
  if (sheet?.demo) $("list-meta").append("範例資料，非真實行情");
  else if (has) $("list-meta").append(element("span", `${sheet.date.replaceAll("-", "/")}，`, "meta-date"), `共 ${sheet.rows.length} 檔`);

  const grid = $("grid");
  grid.replaceChildren();
  selection = null;
  if (has) {
    const common = settings[columnsKey()] === "common";
    shown = sheet.columns.map((_, i) => i).filter((i) =>
      !HIDDEN.includes(sheet.columns[i]) && (!common || COMMON.includes(sheet.columns[i])));
    const numeric = shown.map((i) => sheet.rows.some((row) => isNumber(row[i])));
    const cell = (tag, text, r, c, extra = "") => {
      const el = element(tag, text, `${numeric[c] ? "num" : ""} ${extra}`.trim());
      el.dataset.r = r;
      el.dataset.c = c;
      return el;
    };
    grid.createTHead().insertRow().append(...shown.map((i, c) => {
      const th = cell("th", sheet.columns[i].replace("(%)", "").replace("(CST)", ""), -1, c);
      th.title = "點一下選取整欄";
      return th;
    }));
    const body = grid.createTBody();
    sheet.rows.forEach((row, r) => body.insertRow().append(...shown.map((i, c) => {
      const name = sheet.columns[i];
      const signed = name === "漲跌" || name === "漲跌幅(%)";
      return cell("td", display(name, row[i]), r, c, signed ? direction(row[i]) : "");
    })));
    $("columns").textContent = common ? "顯示全部欄位" : "只顯示常用欄位";
  }
  paint();
  renderSummary();
}

/* ---------- 選取與複製 ---------- */

function bounds() {
  if (!selection || !sheet?.rows.length) return null;
  const { mode, anchor, focus } = selection;
  const last = { r: sheet.rows.length - 1, c: shown.length - 1 };
  if (mode === "all") return { r1: 0, r2: last.r, c1: 0, c2: last.c };
  return {
    r1: mode === "col" ? 0 : Math.min(anchor.r, focus.r),
    r2: mode === "col" ? last.r : Math.max(anchor.r, focus.r),
    c1: Math.min(anchor.c, focus.c),
    c2: Math.max(anchor.c, focus.c),
  };
}

function describe(b) {
  const count = b.r2 - b.r1 + 1, width = b.c2 - b.c1 + 1;
  if (selection.mode !== "col") return ` ${count} 列 × ${width} 欄`;
  return width === 1 ? `「${sheet.columns[shown[b.c1]]}」整欄，${count} 筆` : ` ${width} 個整欄，各 ${count} 筆`;
}

function paint() {
  const b = bounds();
  for (const el of $("grid").querySelectorAll("th, td")) {
    const r = +el.dataset.r, c = +el.dataset.c;
    const on = Boolean(b) && c >= b.c1 && c <= b.c2 && (r < 0 ? selection.mode !== "cell" : r >= b.r1 && r <= b.r2);
    el.classList.toggle("sel", on);
    el.classList.toggle("sel-l", on && c === b.c1);
    el.classList.toggle("sel-r", on && c === b.c2);
  }
  $("copy").disabled = !b;
  $("status").textContent = b ? `已選取${describe(b)}` : "點欄名選取整欄，拖曳可選多欄";
}

function cellAt(event) {
  const el = event.target.closest?.("th, td");
  return el && { r: +el.dataset.r, c: +el.dataset.c, el };
}

$("grid").addEventListener("mousedown", (event) => {
  const at = cellAt(event);
  if (!at || event.button !== 0) return;
  event.preventDefault();
  $("wrap").focus({ preventScroll: true });
  const mode = at.r < 0 ? "col" : "cell";
  const extend = event.shiftKey && selection?.mode === mode;
  selection = { mode, anchor: extend ? selection.anchor : at, focus: at };
  dragging = true;
  paint();
});
$("grid").addEventListener("mouseover", (event) => {
  const at = dragging && cellAt(event);
  if (!at) return;
  selection.focus = { r: Math.max(at.r, 0), c: at.c };
  at.el.scrollIntoView({ block: "nearest", inline: "nearest" });
  paint();
});
window.addEventListener("mouseup", () => { dragging = false; });

document.addEventListener("keydown", (event) => {
  if (document.body.dataset.page !== "list" || !sheet) return;
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "a") {
    event.preventDefault();
    selection = { mode: "all" };
    paint();
  } else if (event.key === "Escape") {
    selection = null;
    paint();
  }
});

document.addEventListener("copy", (event) => {
  const b = document.body.dataset.page === "list" && bounds();
  if (!b) return;
  const picked = shown.slice(b.c1, b.c2 + 1);
  const lines = sheet.rows.slice(b.r1, b.r2 + 1).map((row) => picked.map((i) => row[i] ?? ""));
  if (settings.copyHeaders) lines.unshift(picked.map((i) => sheet.columns[i]));
  event.clipboardData.setData("text/plain", lines.map((line) => line.join("\t")).join("\r\n"));
  event.preventDefault();
  $("status").textContent = `已複製${describe(b)}`;
});
$("copy").addEventListener("click", () => document.execCommand("copy"));
$("columns").addEventListener("click", () =>
  save(columnsKey(), settings[columnsKey()] === "common" ? "all" : "common").then(renderSheet));

/* ---------- 手帳左頁摘要 ---------- */

let summaryToken = 0;

async function renderSummary() {
  const token = ++summaryToken;
  const root = $("summary");
  root.replaceChildren();
  if (settings.theme !== "note") return;
  if (!sheet) {
    root.append(element("h2", "新的一頁"), element("p", "抓到資料後，這裡會記下當天的重點。"));
    return;
  }
  root.append(element("h2", chineseDate(sheet.date)), element("p", sheet.demo ? "範例資料" : weekday(sheet.date)));
  const [name, code, last, pct, volume] = ["股名", "股號", "股價", "漲跌幅(%)", "成交量(張)"]
    .map((column) => sheet.columns.indexOf(column));
  const best = (index, sign, ok = () => true) => sheet.rows
    .filter((row) => isNumber(row[index]) && ok(row[index]))
    .sort((a, b) => sign * (b[index] - a[index]))[0];
  const gainer = best(pct, 1, (n) => n > 0);
  const busiest = best(volume, 1);
  for (const [label, row, none] of [
    ["漲最多", gainer, "今天沒有上漲的股票"],
    ["跌最多", best(pct, -1, (n) => n < 0), "今天沒有下跌的股票"],
    ["成交最多", busiest, "沒有成交量資料"],
  ]) {
    const box = element("div", undefined, "pick");
    const line = element("span", row ? `收 ${display("股價", row[last])}，` : none);
    if (row) line.append(element("span", display("漲跌幅(%)", row[pct]), direction(row[pct])));
    box.append(element("span", label), element("b", row ? row[name] : "–"), line);
    root.append(box);
  }

  const star = gainer ?? busiest;
  if (!star) return;
  let points;
  try {
    points = sheet.demo ? DEMO_TREND : await call("trend", star[code], sheet.date);
  } catch {
    return; // 走勢圖只是輔助，讀不到就不畫
  }
  // 兩天以上才看得出走勢。
  if (token !== summaryToken || points.length < 2) return;
  root.append(element("p", `${star[name]}近 ${points.length} 次收盤`), trendChart(points.map((p) => p[1])));
}

function trendChart(values) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const line = document.createElementNS(svg.namespaceURI, "polyline");
  const min = Math.min(...values), range = Math.max(...values) - min || 1;
  svg.setAttribute("viewBox", "0 0 300 130");
  svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", `由 ${price(values[0])} 到 ${price(values.at(-1))}`);
  line.setAttribute("points", values.map((v, i) => `${i / (values.length - 1) * 300},${126 - (v - min) / range * 122}`).join(" "));
  line.setAttribute("style", "fill:none;stroke:var(--accent);stroke-width:3;vector-effect:non-scaling-stroke;stroke-linejoin:round");
  svg.append(line);
  return svg;
}

/* ---------- 抓取與登入 ---------- */

function setBusy(label) {
  busy = Boolean(label);
  $("refresh").disabled = busy;
  $("refresh").textContent = label || "重新抓取";
  for (const button of document.querySelectorAll("[data-login]")) {
    button.disabled = busy;
    if (button.closest("#empty")) button.textContent = label || "登入 Yahoo";
  }
}

async function openSheet(date = null) {
  try {
    sheet = await call("load", date);
  } catch (error) {
    if (error.code !== "empty") throw error;
    sheet = null;
  }
  viewingOld = date !== null;
  renderSheet();
}

async function refresh() {
  if (busy) return;
  setBusy("抓取中…");
  $("toast").hidden = true;
  await attempt(async () => {
    await call("scrape");
    await openSheet();
  });
  setBusy("");
}

async function login() {
  if (busy) return;
  setBusy("等待登入視窗關閉…");
  toast("登入並看到自選股後，請關閉那個瀏覽器視窗。");
  const done = await attempt(async () => { await call("login"); return true; });
  setBusy("");
  if (done) {
    go("list");
    await refresh();
  }
}

$("refresh").addEventListener("click", refresh);
$("export").addEventListener("click", () => attempt(async () => {
  const name = await call("export", sheet.date);
  if (name) toast(`已匯出 ${name}`);
}));
$("back").addEventListener("click", () => attempt(() => openSheet()));
$("demo").addEventListener("click", () => { sheet = DEMO; renderSheet(); });
for (const button of document.querySelectorAll("[data-login]")) button.addEventListener("click", login);
$("toast-close").addEventListener("click", () => { $("toast").hidden = true; });

/* ---------- 頁面 ---------- */

const onEnter = {
  async history() {
    const dates = await call("history");
    $("files").replaceChildren(...dates.map((date) => {
      const item = element("li"), button = element("button", date.replaceAll("-", "/"));
      button.type = "button";
      button.append(element("span", weekday(date)));
      button.addEventListener("click", () => attempt(async () => {
        await openSheet(date === dates[0] ? null : date);
        go("list");
      }));
      item.append(button);
      return item;
    }));
    if (!dates.length) $("files").append(element("li", "還沒有檔案，抓取一次後就會出現在這裡。"));
  },
  async schedule() {
    $("schedule-state").textContent = "讀取中…";
    $("schedule-save").disabled = true;
    let task;
    try {
      task = await call("get_schedule");
    } catch (error) {
      $("schedule-state").textContent = "讀不到目前的排程狀態";
      throw error;
    }
    $("schedule-save").disabled = false;
    $("schedule-state").textContent = !task ? "目前沒有開啟自動抓取"
      : `每天 ${task.time} 自動抓取${task.next ? `，下次是 ${task.next.replaceAll("-", "/")}` : ""}`;
    if (task) $("at").value = task.time;
    $("schedule-save").textContent = task ? "更新時間" : "開啟排程";
    $("schedule-off").hidden = !task;
  },
};

function go(page) {
  document.body.dataset.page = page;
  for (const view of document.querySelectorAll("[data-view]")) view.hidden = view.dataset.view !== page;
  for (const button of $("nav").children) {
    if (button.dataset.go === page) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  if (onEnter[page]) attempt(onEnter[page]);
}
$("nav").addEventListener("click", (event) => {
  const page = event.target.closest("[data-go]")?.dataset.go;
  if (page) go(page);
});

async function changeSchedule(...request) {
  $("schedule-save").disabled = $("schedule-off").disabled = true;
  $("schedule-state").textContent = "設定中…";
  await attempt(() => call(...request));
  $("schedule-off").disabled = false;
  await attempt(onEnter.schedule);
}
$("schedule-form").addEventListener("submit", (event) => {
  event.preventDefault();
  changeSchedule("set_schedule", $("at").value);
});
$("schedule-off").addEventListener("click", () => changeSchedule("remove_schedule"));

/* ---------- 設定 ---------- */

function applySettings() {
  document.body.dataset.theme = settings.theme;
  $("copy-headers").checked = settings.copyHeaders;
  for (const name of ["theme", "browser"]) {
    for (const input of document.getElementsByName(name)) input.checked = input.value === settings[name];
  }
}

async function save(key, value) {
  await attempt(async () => { settings = await call("set_setting", key, value); });
  applySettings(); // 失敗時會還原成原本的選項
}
for (const name of ["theme", "browser"]) {
  for (const input of document.getElementsByName(name)) {
    input.addEventListener("change", async () => {
      await save(name, input.value);
      if (name === "theme") renderSheet();
    });
  }
}
$("copy-headers").addEventListener("change", (event) => save("copyHeaders", event.target.checked));

/* ---------- 範例資料 ---------- */

const DEMO = {
  demo: true,
  date: "2026-12-18",
  columns: ["股名", "股號", "股價", "漲跌", "漲跌幅(%)", "買進", "賣出", "開盤", "昨收", "最高", "最低", "成交量(張)", "時間(CST)"],
  // 股名、股號、股價、昨收、開盤、最高、最低、成交量
  rows: [
    ["台積電", "2330.TW", 1085, 1070, 1075, 1090, 1070, 28415], ["鴻海", "2317.TW", 212.5, 209, 209.5, 214, 208.5, 46230],
    ["聯發科", "2454.TW", 1390, 1345, 1350, 1400, 1345, 6128], ["台達電", "2308.TW", 418, 421.5, 422, 424, 416, 8854],
    ["廣達", "2382.TW", 296.5, 291, 292, 298, 290.5, 19340], ["富邦金", "2881.TW", 92.4, 91.8, 91.9, 92.8, 91.6, 14206],
    ["國泰金", "2882.TW", 66.3, 66.7, 66.8, 67, 66.1, 17592], ["中華電", "2412.TW", 126, 125.5, 125.5, 126.5, 125, 7310],
    ["長榮", "2603.TW", 203, 208.5, 207, 208, 202, 21876], ["統一", "1216.TW", 81.2, 80.9, 81, 81.5, 80.6, 5483],
    ["元大台灣50", "0050.TW", 196.2, 194.3, 194.8, 196.8, 194.3, 12067], ["環球晶", "6488.TWO", 385, 392, 391, 393, 383.5, 2941],
  ].map(([name, code, p, y, open, high, low, volume]) => {
    const tick = p >= 1000 ? 5 : p >= 100 ? 0.5 : 0.1;
    const round = (n) => Math.round(n * 100) / 100;
    return [name, code, p, round(p - y), round((p - y) / y * 100), p, round(p + tick), open, y, high, low, volume, "13:30"];
  }),
};
const DEMO_TREND = [1290, 1305, 1300, 1320, 1285, 1270, 1295, 1310, 1325, 1315, 1340, 1330, 1345, 1390].map((v, i) => [i, v]);

/* ---------- 啟動 ---------- */

// 字體非同步載入，離線時改用系統字體，不會卡住畫面。
const fonts = document.createElement("link");
fonts.rel = "stylesheet";
fonts.href = "https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;700&family=LXGW+WenKai+TC:wght@400;700&family=Noto+Sans+TC:wght@400;500;700&display=swap";
document.head.append(fonts);

async function start() {
  await attempt(async () => { settings = await call("get_settings"); });
  applySettings();
  go("list");
  await attempt(() => openSheet());
}
if (window.pywebview?.api) start();
else window.addEventListener("pywebviewready", start, { once: true });
