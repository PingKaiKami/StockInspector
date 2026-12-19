from __future__ import annotations

import argparse
import datetime as dt
import logging
import re
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from typing import Any

import pandas as pd
from selenium import webdriver
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.common.by import By
from selenium.webdriver.edge.options import Options as EdgeOptions
from selenium.webdriver.edge.service import Service as EdgeService
from selenium.webdriver.support.ui import WebDriverWait

from viewer import write_viewer


ROOT = Path(__file__).resolve().parent
DEFAULT_URL = "https://tw.stock.yahoo.com/portfolios/1"
DEFAULT_BROWSER = "chrome"
DEFAULT_CAPTURE_TIME = "13:40"
DEFAULT_DEBUGGER_ADDRESS = "127.0.0.1:9222"
SIGNED_OUT_TEXT = "登入開始建立自選股"
SIGNED_OUT_GRACE_SECONDS = 8

PROFILE_ROOT = ROOT / ".selenium_profile"
OUTPUT_DIR = ROOT / "outputs"
LOG_DIR = ROOT / "logs"
DEBUG_DIR = ROOT / "debug"

CODE_RE = re.compile(r"\b\d{4,6}[A-Z]?\.(?:TW|TWO)\b", re.IGNORECASE)
VALUE_RE = re.compile(
    r"\d{1,2}:\d{2}|(?:[▲▼]\s*)?[+-]?\d[\d,]*(?:\.\d+)?%?|--|—|-"
)

YAHOO_ROW_SCRIPT = r"""
const codeRe = /\b\d{4,6}[A-Z]?\.(?:TW|TWO)\b/i;
const visible = (el) => {
  const style = window.getComputedStyle(el);
  const rect = el.getBoundingClientRect();
  return style.display !== "none" &&
         style.visibility !== "hidden" &&
         rect.width > 0 &&
         rect.height > 0;
};

const selectors = [
  "table tbody tr",
  "[role='row']",
  "li",
  "div"
].join(",");

const candidates = [];
for (const el of Array.from(document.querySelectorAll(selectors))) {
  if (!visible(el)) continue;
  const text = (el.innerText || "").replace(/\u00a0/g, " ").trim();
  if (!codeRe.test(text)) continue;
  if (text.length > 900) continue;

  const rect = el.getBoundingClientRect();
  candidates.push({
    text,
    tag: el.tagName,
    x: rect.x,
    y: rect.y,
    width: rect.width,
    height: rect.height
  });
}
return candidates;
"""


class NotLoggedInError(RuntimeError):
    """需要使用者重新登入 Yahoo。"""


def setup_logging() -> None:
    LOG_DIR.mkdir(exist_ok=True)
    log_file = LOG_DIR / "stockinspector.log"
    handlers: list[logging.Handler] = [logging.FileHandler(log_file, encoding="utf-8")]
    if sys.stdout is not None:  # 用 pythonw 開啟 App 時沒有主控台
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=handlers,
    )


def build_driver(
    browser: str,
    headed: bool,
    debugger_address: str | None = None,
    profile_dir: Path | None = None,
) -> webdriver.Remote:
    # 從桌面 App 執行時，不要跳出 driver 的黑色主控台視窗。
    popen_kw = {"creation_flags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    if debugger_address:
        logging.info("連線到已開啟的 %s 瀏覽器: %s", browser, debugger_address)
        if browser == "edge":
            options = EdgeOptions()
            options.add_experimental_option("debuggerAddress", debugger_address)
            return webdriver.Edge(options=options, service=EdgeService(popen_kw=popen_kw))

        options = ChromeOptions()
        options.add_experimental_option("debuggerAddress", debugger_address)
        return webdriver.Chrome(options=options, service=ChromeService(popen_kw=popen_kw))

    profile_dir = profile_dir or PROFILE_ROOT / browser
    profile_dir.mkdir(parents=True, exist_ok=True)

    if browser == "edge":
        options = EdgeOptions()
        options.add_argument(f"--user-data-dir={profile_dir}")
        options.add_argument("--window-size=1440,1100")
        if not headed:
            options.add_argument("--headless=new")
        return webdriver.Edge(options=options, service=EdgeService(popen_kw=popen_kw))

    options = ChromeOptions()
    options.add_argument(f"--user-data-dir={profile_dir}")
    options.add_argument("--window-size=1440,1100")
    if not headed:
        options.add_argument("--headless=new")
    return webdriver.Chrome(options=options, service=ChromeService(popen_kw=popen_kw))


def is_login_page(driver: webdriver.Remote) -> bool:
    url = driver.current_url.lower()
    return "login.yahoo" in url or "api.login.yahoo" in url


def is_signed_out_page(driver: webdriver.Remote) -> bool:
    """未登入時 Yahoo 不一定會轉址，而是在原網址顯示登入介紹頁。"""
    return SIGNED_OUT_TEXT in (driver.find_element(By.TAG_NAME, "body").text or "")


def command_login(args: argparse.Namespace) -> None:
    attached = bool(args.debugger_address)
    driver = build_driver(
        args.browser,
        headed=True,
        debugger_address=args.debugger_address,
        profile_dir=args.profile_dir,
    )
    try:
        driver.get(args.url)
        print("\n請在瀏覽器完成 Yahoo 登入。")
        print("如果 Google 顯示「目前無法登入帳戶」，請改用 README 的 debug browser 流程。")
        print("登入後確認自選股頁面可以看到資料，再回到這個終端機按 Enter。")
        input("完成後按 Enter 繼續...")
        driver.get(args.url)
        wait_for_watchlist(driver, args.timeout)
        if args.debugger_address:
            logging.info("已確認 debug browser 的登入狀態可讀取自選股")
        else:
            logging.info("登入狀態已保存到 %s", PROFILE_ROOT / args.browser)
    finally:
        shutdown_driver(driver, attached=attached)


def command_scrape(args: argparse.Namespace) -> None:
    df = scrape_watchlist(
        url=args.url,
        browser=args.browser,
        headed=args.headed,
        timeout=args.timeout,
        debugger_address=args.debugger_address,
        profile_dir=args.profile_dir,
    )
    dated_path, latest_path = write_excel(df)
    logging.info("已輸出 %s 筆自選股資料", len(df))
    logging.info("每日檔案: %s", dated_path)
    logging.info("最新檔案: %s", latest_path)


def command_view(args: argparse.Namespace) -> None:
    source = args.file.resolve()
    if not source.is_file():
        raise SystemExit(f"找不到 {source}，請先執行 `python main.py scrape`。")

    OUTPUT_DIR.mkdir(exist_ok=True)
    html_path = OUTPUT_DIR / f"{source.stem}.html"
    count = write_viewer(source, html_path)
    logging.info("已產生 %s 筆資料的表格檢視: %s", count, html_path)
    if not args.no_open:
        webbrowser.open(html_path.as_uri())


def command_task_command(args: argparse.Namespace) -> None:
    python = Path(sys.executable)
    task_name = args.task_name
    script = ROOT / "main.py"
    debugger_arg = (
        f" --debugger-address {args.debugger_address}"
        if args.debugger_address
        else ""
    )
    profile_arg = f' --profile-dir "{args.profile_dir}"' if args.profile_dir else ""
    command = (
        f'schtasks /Create /TN "{task_name}" /SC DAILY /ST {args.at} '
        f'/TR "\\"{python}\\" \\"{script}\\" scrape --browser {args.browser}{debugger_arg}{profile_arg}" /F'
    )
    print(command)


def scrape_watchlist(
    url: str,
    browser: str,
    headed: bool,
    timeout: int,
    debugger_address: str | None = None,
    profile_dir: Path | None = None,
) -> pd.DataFrame:
    attached = bool(debugger_address)
    driver = build_driver(
        browser,
        headed=headed,
        debugger_address=debugger_address,
        profile_dir=profile_dir,
    )
    try:
        logging.info("開啟 Yahoo 自選股頁面: %s", url)
        driver.get(url)
        wait_for_watchlist(driver, timeout)
        rows = extract_rows(driver)
        if not rows:
            save_debug_artifacts(driver, "no_rows")
            raise RuntimeError("沒有解析到任何自選股資料，已保存 debug 截圖與 HTML。")

        df = pd.DataFrame(rows)
        df.insert(0, "日期", dt.datetime.now().strftime("%Y-%m-%d"))
        return df
    except Exception:
        save_debug_artifacts(driver, "error")
        raise
    finally:
        shutdown_driver(driver, attached=attached)


def shutdown_driver(driver: webdriver.Remote, attached: bool) -> None:
    if not attached:
        driver.quit()
        return

    service = getattr(driver, "service", None)
    if service is not None:
        service.stop()


def wait_for_watchlist(driver: webdriver.Remote, timeout: int) -> None:
    wait = WebDriverWait(driver, timeout)
    wait.until(lambda d: d.execute_script("return document.readyState") == "complete")

    if is_login_page(driver):
        raise NotLoggedInError("目前被導到 Yahoo 登入頁，請先執行 `python main.py login`。")

    signed_out_since: float | None = None

    def watchlist_loaded(d: webdriver.Remote) -> bool:
        nonlocal signed_out_since
        text = d.find_element(By.TAG_NAME, "body").text or ""
        if CODE_RE.search(text):
            return True
        # 登入介紹頁可能在載入時短暫出現，持續一段時間才視為未登入。
        if SIGNED_OUT_TEXT not in text:
            signed_out_since = None
        elif signed_out_since is None:
            signed_out_since = time.monotonic()
        elif time.monotonic() - signed_out_since >= SIGNED_OUT_GRACE_SECONDS:
            raise NotLoggedInError("尚未登入或登入狀態已失效，請重新執行 `python main.py login`。")
        return False

    try:
        wait.until(watchlist_loaded)
    except TimeoutException as exc:
        if is_login_page(driver) or is_signed_out_page(driver):
            raise NotLoggedInError("尚未登入或登入狀態已失效，請重新執行 `python main.py login`。") from exc
        raise RuntimeError("等待自選股資料載入逾時。") from exc


def extract_rows(driver: webdriver.Remote) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = driver.execute_script(YAHOO_ROW_SCRIPT)
    parsed: dict[str, dict[str, Any]] = {}

    for candidate in sorted(candidates, key=lambda item: (item["y"], item["x"], item["height"])):
        row = parse_row_text(candidate["text"])
        if not row:
            continue

        code = row["股號"]
        previous = parsed.get(code)
        if previous is None or row_quality(row) > row_quality(previous):
            row["_y"] = candidate["y"]
            row["_source_text"] = candidate["text"]
            parsed[code] = row

    rows = sorted(parsed.values(), key=lambda item: item.pop("_y", 0))
    for row in rows:
        row.pop("_source_text", None)
    return rows


def row_quality(row: dict[str, Any]) -> int:
    return sum(1 for value in row.values() if value not in (None, ""))


def parse_row_text(text: str) -> dict[str, Any] | None:
    text = normalize_text(text)
    match = CODE_RE.search(text)
    if not match:
        return None

    code = match.group(0).upper()
    name = extract_stock_name(text[: match.start()])
    values = VALUE_RE.findall(text[match.end() :])
    values = [normalize_text(value) for value in values if normalize_text(value)]

    if len(values) < 11:
        return None

    price, change, change_pct, bid, ask, open_, previous_close, high, low, volume, quote_time = values[:11]
    change_value, pct_value = resolve_signs(
        to_float(price), to_float(previous_close), to_float(change), to_float(change_pct)
    )
    return {
        "股名": name,
        "股號": code,
        "股價": to_float(price),
        "漲跌": change_value,
        "漲跌幅(%)": pct_value,
        "買進": to_float(bid),
        "賣出": to_float(ask),
        "開盤": to_float(open_),
        "昨收": to_float(previous_close),
        "最高": to_float(high),
        "最低": to_float(low),
        "成交量(張)": to_int(volume),
        "時間(CST)": quote_time,
    }


def resolve_signs(
    price: float | None,
    previous_close: float | None,
    change: float | None,
    change_pct: float | None,
) -> tuple[float | None, float | None]:
    """補回下跌的負號：Yahoo 可能只用顏色或圖示表示，文字裡沒有符號。"""
    if change is not None and change > 0 and price is not None and previous_close is not None:
        if abs((previous_close - price) - change) < 0.005:
            change = -change
    if change is not None and change < 0 and change_pct is not None:
        change_pct = -abs(change_pct)
    return change, change_pct


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace("\u00a0", " ")).strip()


def extract_stock_name(text_before_code: str) -> str:
    parts = [
        normalize_text(part)
        for part in re.split(r"[\r\n]+", text_before_code)
        if normalize_text(part)
    ]
    if not parts:
        tokens = normalize_text(text_before_code).split(" ")
        return tokens[-1] if tokens else ""

    ignored = {"股名/股號", "摘要資料", "持股明細"}
    for part in reversed(parts):
        if part not in ignored and not part.startswith("新增股票"):
            return part
    return parts[-1]


def to_float(value: str) -> float | None:
    value = normalize_text(value)
    if value in {"", "--", "—", "-"}:
        return None

    sign = -1 if "▼" in value else 1
    cleaned = re.sub(r"[^\d.]", "", value)
    if not cleaned:
        return None

    number = float(cleaned)
    if value.strip().startswith("-"):
        sign = -1
    return sign * number


def to_int(value: str) -> int | None:
    value = normalize_text(value)
    if value in {"", "--", "—", "-"}:
        return None
    cleaned = re.sub(r"[^\d]", "", value)
    return int(cleaned) if cleaned else None


def write_excel(df: pd.DataFrame) -> tuple[Path, Path]:
    OUTPUT_DIR.mkdir(exist_ok=True)
    today = dt.datetime.now().strftime("%Y-%m-%d")
    dated_path = OUTPUT_DIR / f"watchlist_{today}.xlsx"
    latest_path = OUTPUT_DIR / "latest_watchlist.xlsx"

    for path in (dated_path, latest_path):
        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="自選股")
            worksheet = writer.sheets["自選股"]
            worksheet.freeze_panes = "A2"
            worksheet.auto_filter.ref = worksheet.dimensions
            for column_cells in worksheet.columns:
                width = max(len(str(cell.value or "")) for cell in column_cells) + 2
                worksheet.column_dimensions[column_cells[0].column_letter].width = min(width, 24)

    return dated_path, latest_path


def save_debug_artifacts(driver: webdriver.Remote, reason: str) -> None:
    try:
        DEBUG_DIR.mkdir(exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        screenshot = DEBUG_DIR / f"{stamp}_{reason}.png"
        html = DEBUG_DIR / f"{stamp}_{reason}.html"
        driver.save_screenshot(str(screenshot))
        html.write_text(driver.page_source, encoding="utf-8")
        logging.info("已保存 debug 檔案: %s, %s", screenshot, html)
    except Exception as exc:
        logging.warning("保存 debug 檔案失敗: %s", exc)


def resolve_profile_dir(value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = ROOT / path
    return path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Yahoo 台股自選股 Excel 匯出工具")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--browser", choices=("chrome", "edge"), default=DEFAULT_BROWSER)
    common.add_argument("--url", default=DEFAULT_URL)
    common.add_argument("--timeout", type=int, default=45)
    common.add_argument(
        "--debugger-address",
        help=(
            "連線到已用 --remote-debugging-port 開啟的瀏覽器，例如 "
            f"{DEFAULT_DEBUGGER_ADDRESS}"
        ),
    )
    common.add_argument(
        "--profile-dir",
        type=resolve_profile_dir,
        help="指定瀏覽器 profile 資料夾，可用相對路徑，例如 .manual_browser_profile/chrome",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser(
        "login",
        parents=[common],
        help="開啟瀏覽器讓你手動登入 Yahoo，並保存 session",
    )

    scrape_parser = subparsers.add_parser(
        "scrape",
        parents=[common],
        help="抓取自選股並輸出 Excel",
    )
    scrape_parser.add_argument("--headed", action="store_true", help="顯示瀏覽器視窗，方便除錯")

    view_parser = subparsers.add_parser(
        "view",
        help="在瀏覽器開啟表格，可用滑鼠選取並複製整欄",
    )
    view_parser.add_argument(
        "--file",
        type=Path,
        default=OUTPUT_DIR / "latest_watchlist.xlsx",
        help="要檢視的 Excel 檔，預設為最新一次匯出",
    )
    view_parser.add_argument("--no-open", action="store_true", help="只產生 HTML，不開啟瀏覽器")

    task_parser = subparsers.add_parser(
        "task-command",
        parents=[common],
        help="印出 Windows 工作排程器建立指令",
    )
    task_parser.add_argument("--at", default=DEFAULT_CAPTURE_TIME)
    task_parser.add_argument("--task-name", default="StockInspector Yahoo Watchlist")

    return parser.parse_args()


def main() -> None:
    setup_logging()
    args = parse_args()

    if args.command == "login":
        command_login(args)
    elif args.command == "scrape":
        command_scrape(args)
    elif args.command == "view":
        command_view(args)
    elif args.command == "task-command":
        command_task_command(args)
    else:
        raise ValueError(f"Unknown command: {args.command}")


if __name__ == "__main__":
    main()
