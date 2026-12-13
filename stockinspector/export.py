"""匯出流程：抓報價 → 寫 Excel → 記錄結果。視窗按鈕與排程共用。"""

from __future__ import annotations

import datetime as dt
import json
import logging
from dataclasses import asdict, dataclass, field
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import config
from .excel import ExcelError, write_excel
from .quotes import QuoteError, fetch_quotes

log = logging.getLogger("stockinspector")


@dataclass
class ExportResult:
    ok: bool
    message: str
    path: str = ""
    warnings: list[str] = field(default_factory=list)
    at: str = ""


def setup_logging() -> None:
    if log.handlers:
        return
    handler = RotatingFileHandler(
        config.data_dir() / "stockinspector.log", maxBytes=512_000, backupCount=2, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)


def run_export(settings: config.Settings, source: str = "manual") -> ExportResult:
    setup_logging()
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")

    if not settings.codes:
        result = ExportResult(False, "自選股清單是空的，請先加入股票代號。", at=now)
    else:
        try:
            quotes, missing = fetch_quotes(settings.codes)
            if not quotes:
                raise QuoteError("查不到任何一檔股票的報價。")
            path, warnings = write_excel(quotes, settings.output_path)
            if missing:
                warnings.append("查不到這些代號：" + "、".join(missing))
            result = ExportResult(
                True, f"已匯出 {len(quotes)} 檔（資料日期 {quotes[0].date}）", str(path), warnings, now
            )
        except (QuoteError, ExcelError) as exc:
            result = ExportResult(False, str(exc), at=now)
        except Exception as exc:  # 不預期的錯誤也要留下紀錄
            log.exception("匯出時發生未預期的錯誤")
            result = ExportResult(False, f"發生未預期的錯誤：{exc}", at=now)

    level = logging.INFO if result.ok else logging.ERROR
    log.log(level, "[%s] %s %s %s", source, result.message, result.path, "; ".join(result.warnings))
    if source == "schedule":
        _save_last_run(result)
    return result


def last_run_file() -> Path:
    return config.data_dir() / "last_scheduled_run.json"


def _save_last_run(result: ExportResult) -> None:
    try:
        last_run_file().write_text(json.dumps(asdict(result), ensure_ascii=False), encoding="utf-8")
    except OSError:
        log.exception("無法寫入排程結果")


def load_last_run() -> ExportResult | None:
    try:
        return ExportResult(**json.loads(last_run_file().read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return None
