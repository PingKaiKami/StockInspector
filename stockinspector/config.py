"""使用者設定：自選股清單、輸出資料夾、排程時間。存在 %LOCALAPPDATA%\\StockInspector。"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

APP_NAME = "StockInspector"
DEFAULT_SCHEDULE_TIME = "13:40"


def data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def documents_dir() -> Path:
    """取得「文件」資料夾（支援被 OneDrive 重新導向的情況）。"""
    try:
        import ctypes
        from ctypes import wintypes

        buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
        # CSIDL_PERSONAL = 5
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:
            return Path(buf.value)
    except Exception:
        pass
    docs = Path.home() / "Documents"
    return docs if docs.exists() else Path.home()


def default_output_dir() -> Path:
    return documents_dir() / APP_NAME


@dataclass
class Settings:
    codes: list[str] = field(default_factory=list)
    names: dict[str, str] = field(default_factory=dict)
    output_dir: str = ""
    schedule_time: str = DEFAULT_SCHEDULE_TIME

    @property
    def output_path(self) -> Path:
        return Path(self.output_dir) if self.output_dir else default_output_dir()


def settings_file() -> Path:
    return data_dir() / "settings.json"


def load() -> Settings:
    path = settings_file()
    if not path.exists():
        return Settings()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return Settings()
    known = {k: raw[k] for k in Settings.__dataclass_fields__ if k in raw}
    return Settings(**known)


def save(settings: Settings) -> None:
    path = settings_file()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(settings), ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
