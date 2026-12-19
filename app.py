"""自選股桌面 App：用 pywebview 開啟 ui/index.html，並提供抓取、歷史、排程與設定。"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any, Callable

import webview
from openpyxl import load_workbook

import main

ROOT = Path(__file__).resolve().parent
SETTINGS_FILE = ROOT / "settings.json"
TASK_NAME = "StockInspector Yahoo Watchlist"
DATED_RE = re.compile(r"watchlist_(\d{4}-\d{2}-\d{2})\.xlsx")
TIME_RE = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
TREND_DAYS = 30

# 每個設定允許的值，第一個是預設值。
SETTING_CHOICES: dict[str, tuple[Any, ...]] = {
    "theme": ("water", "note"),
    "browser": ("chrome", "edge"),
    "copyHeaders": (False, True),
    "waterColumns": ("all", "common"),
    "noteColumns": ("common", "all"),
}


class UserError(Exception):
    """訊息可以直接顯示給使用者的錯誤。"""

    def __init__(self, message: str, code: str = "error") -> None:
        super().__init__(message)
        self.code = code


def api(method: Callable[..., Any]) -> Callable[..., dict[str, Any]]:
    """把回傳值包成 {ok, data}，把例外轉成使用者看得懂的訊息。"""

    def wrapper(self: "Api", *args: Any) -> dict[str, Any]:
        try:
            return {"ok": True, "data": method(self, *args)}
        except UserError as exc:
            return {"ok": False, "code": exc.code, "message": str(exc)}
        except Exception:
            logging.exception("%s 失敗", method.__name__)
            return {
                "ok": False,
                "code": "error",
                "message": "發生未預期的錯誤，詳細內容已記錄在 logs 資料夾。",
            }

    wrapper.__name__ = method.__name__
    return wrapper


def load_settings() -> dict[str, Any]:
    try:
        saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    return {
        key: saved[key] if saved.get(key) in choices else choices[0]
        for key, choices in SETTING_CHOICES.items()
    }


def dated_files() -> list[Path]:
    """每日匯出檔，新的在前。"""
    if not main.OUTPUT_DIR.is_dir():
        return []
    return sorted(
        (p for p in main.OUTPUT_DIR.iterdir() if DATED_RE.fullmatch(p.name)),
        key=lambda p: p.name,
        reverse=True,
    )


def file_for(date: str | None) -> Path:
    files = dated_files()
    for path in files:
        if date is None or DATED_RE.fullmatch(path.name).group(1) == date:
            return path
    if date is None:
        raise UserError("還沒有資料。", "empty")
    raise UserError(f"找不到 {date} 的檔案。")


def read_rows(path: Path) -> tuple[list[str], list[list[Any]]]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        rows = [list(row) for row in workbook.worksheets[0].iter_rows(values_only=True)]
    finally:
        workbook.close()
    if not rows:
        raise UserError(f"{path.name} 沒有任何資料。")
    return [str(name) for name in rows[0]], rows[1:]


def browser_executable(browser: str) -> Path:
    relative = (
        r"Microsoft\Edge\Application\msedge.exe"
        if browser == "edge"
        else r"Google\Chrome\Application\chrome.exe"
    )
    for variable in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = os.environ.get(variable)
        if base and (Path(base) / relative).is_file():
            return Path(base) / relative
    name = "Edge" if browser == "edge" else "Chrome"
    raise UserError(f"這台電腦找不到 {name}，請到設定改用另一個瀏覽器。")


def powershell(*args: str) -> str:
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", *args],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        creationflags=subprocess.CREATE_NO_WINDOW,
        timeout=60,
    )
    if result.returncode != 0:
        logging.error("PowerShell 失敗: %s", result.stderr)
        raise UserError("Windows 工作排程器沒有完成這個動作，詳細內容已記錄在 logs 資料夾。")
    return result.stdout


class Api:
    def __init__(self) -> None:
        # 底線開頭的屬性不會公開給網頁。
        self._window: webview.Window | None = None
        self._busy = threading.Lock()
        self._login: subprocess.Popen[bytes] | None = None

    @api
    def get_settings(self) -> dict[str, Any]:
        return load_settings()

    @api
    def set_setting(self, key: str, value: Any) -> dict[str, Any]:
        if value not in SETTING_CHOICES.get(key, ()):
            raise UserError("不支援的設定值。")
        settings = {**load_settings(), key: value}
        SETTINGS_FILE.write_text(
            json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return settings

    @api
    def load(self, date: str | None = None) -> dict[str, Any]:
        path = file_for(date)
        columns, rows = read_rows(path)
        return {
            "date": DATED_RE.fullmatch(path.name).group(1),
            "columns": columns,
            "rows": rows,
        }

    @api
    def history(self) -> list[str]:
        return [DATED_RE.fullmatch(p.name).group(1) for p in dated_files()]

    @api
    def trend(self, code: str, until: str) -> list[list[Any]]:
        """某檔股票截至 until 的近期收盤價，取自每日匯出檔。"""
        points = []
        for path in dated_files():
            date = DATED_RE.fullmatch(path.name).group(1)
            if date > until:
                continue
            columns, rows = read_rows(path)
            if "股號" in columns and "股價" in columns:
                code_at, price_at = columns.index("股號"), columns.index("股價")
                price = next((r[price_at] for r in rows if r[code_at] == code), None)
                if price is not None:
                    points.append([date, price])
            if len(points) == TREND_DAYS:
                break
        return points[::-1]

    @api
    def scrape(self) -> int:
        if self._login is not None and self._login.poll() is None:
            raise UserError("請先關閉登入用的瀏覽器視窗，再重新抓取。", "login_open")
        if not self._busy.acquire(blocking=False):
            raise UserError("正在抓取中，請稍候。")
        try:
            frame = main.scrape_watchlist(
                url=main.DEFAULT_URL,
                browser=load_settings()["browser"],
                headed=False,
                timeout=45,
            )
            main.write_excel(frame)
            return len(frame)
        except main.NotLoggedInError as exc:
            raise UserError("還沒登入 Yahoo，或登入已過期。", "login") from exc
        except PermissionError as exc:
            raise UserError("Excel 檔正被其他程式開啟，請關閉後再試一次。") from exc
        except main.WebDriverException as exc:
            logging.exception("瀏覽器啟動或連線失敗")
            raise UserError("瀏覽器無法啟動或連線中斷，請確認網路後再試一次。") from exc
        except RuntimeError as exc:
            logging.exception("抓取失敗")
            raise UserError(str(exc)) from exc
        finally:
            self._busy.release()

    @api
    def login(self) -> None:
        """開一般瀏覽器讓使用者登入，等視窗關閉後才返回。

        不透過 Selenium 開啟，Google 才不會把它當成自動化瀏覽器擋下來。
        """
        if self._login is not None and self._login.poll() is None:
            raise UserError("登入視窗已經開著，登入完成後請把它關閉。", "login_open")
        browser = load_settings()["browser"]
        executable = browser_executable(browser)
        profile = main.PROFILE_ROOT / browser
        profile.mkdir(parents=True, exist_ok=True)
        self._login = subprocess.Popen(
            [
                str(executable),
                f"--user-data-dir={profile}",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-background-mode",
                "--new-window",
                main.DEFAULT_URL,
            ]
        )
        self._login.wait()

    @api
    def export(self, date: str) -> str | None:
        source = file_for(date)
        chosen = self._window.create_file_dialog(
            webview.FileDialog.SAVE,
            save_filename=f"自選股_{date}.xlsx",
            file_types=("Excel 活頁簿 (*.xlsx)",),
        )
        if not chosen:
            return None
        target = Path(chosen if isinstance(chosen, str) else chosen[0])
        try:
            shutil.copyfile(source, target)
        except PermissionError as exc:
            raise UserError("無法寫入這個位置，檔案可能正在 Excel 中開啟。") from exc
        return target.name

    @api
    def get_schedule(self) -> dict[str, str] | None:
        output = powershell(
            "-Command",
            "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
            f"$t=Get-ScheduledTask -TaskName '{TASK_NAME}' -ErrorAction SilentlyContinue;"
            "if($t){$i=$t|Get-ScheduledTaskInfo;"
            "@{time=([datetime]$t.Triggers[0].StartBoundary).ToString('HH:mm');"
            "next=$(if($i.NextRunTime){$i.NextRunTime.ToString('yyyy-MM-dd HH:mm')}else{''})}"
            "|ConvertTo-Json -Compress};exit 0",
        ).strip()
        return json.loads(output) if output else None

    @api
    def set_schedule(self, at: str) -> None:
        if not TIME_RE.fullmatch(at or ""):
            raise UserError("請輸入正確的時間，例如 13:40。")
        powershell(
            "-File", str(ROOT / "register_daily_task.ps1"),
            "-TaskName", TASK_NAME,
            "-At", at,
            "-Browser", load_settings()["browser"],
        )

    @api
    def remove_schedule(self) -> None:
        powershell(
            "-Command",
            f"Unregister-ScheduledTask -TaskName '{TASK_NAME}' -Confirm:$false -ErrorAction Stop",
        )


def run(debug_port: int | None = None) -> None:
    main.setup_logging()
    bridge = Api()
    bridge._window = webview.create_window(
        "自選股",
        str(ROOT / "ui" / "index.html"),
        js_api=bridge,
        width=1360,
        height=860,
        min_size=(1040, 660),
        text_select=False,
    )
    if debug_port:
        webview.settings["REMOTE_DEBUGGING_PORT"] = debug_port
    webview.start(private_mode=False, storage_path=str(ROOT / ".webview"))


if __name__ == "__main__":
    run()
