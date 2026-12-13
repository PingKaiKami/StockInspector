"""在 Windows 工作排程器註冊「每個交易日自動匯出」，不需要系統管理員權限。"""

from __future__ import annotations

import base64
import re
import subprocess
import sys
from pathlib import Path

TASK_NAME = "StockInspector Daily Export"
TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


class SchedulerError(Exception):
    pass


def normalize_time(value: str) -> str | None:
    match = TIME_RE.match(value.strip())
    return f"{int(match.group(1)):02d}:{match.group(2)}" if match else None


def export_command() -> tuple[str, str, str]:
    """回傳 (執行檔, 參數, 工作目錄)。打包成 exe 時直接呼叫 exe 本身。"""
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable)
        return str(exe), "--export", str(exe.parent)

    root = Path(__file__).resolve().parent.parent
    python = Path(sys.executable)
    pythonw = python.with_name("pythonw.exe")
    runner = pythonw if pythonw.exists() else python
    return str(runner), f'"{root / "main.py"}" --export', str(root)


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _run_powershell(script: str) -> subprocess.CompletedProcess[bytes]:
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        timeout=60,
    )


def _error_text(proc: subprocess.CompletedProcess[bytes]) -> str:
    for encoding in ("utf-8", "oem", "mbcs"):
        try:
            return proc.stderr.decode(encoding).strip()
        except (UnicodeDecodeError, LookupError):
            continue
    return proc.stderr.decode("utf-8", errors="replace").strip()


def enable(at: str, task_name: str = TASK_NAME) -> None:
    at = normalize_time(at) or ""
    if not at:
        raise SchedulerError("時間格式請用 HH:MM，例如 13:40。")
    exe, args, workdir = export_command()
    script = f"""
$ErrorActionPreference = 'Stop'
$a = New-ScheduledTaskAction -Execute {_ps_quote(exe)} -Argument {_ps_quote(args)} -WorkingDirectory {_ps_quote(workdir)}
$t = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At {_ps_quote(at)}
$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
Register-ScheduledTask -TaskName {_ps_quote(task_name)} -Action $a -Trigger $t -Settings $s -Description 'StockInspector: export Taiwan stock watchlist to Excel' -Force | Out-Null
"""
    proc = _run_powershell(script)
    if proc.returncode != 0:
        raise SchedulerError(f"建立排程失敗：{_error_text(proc)}")


def disable(task_name: str = TASK_NAME) -> None:
    script = f"""
$ErrorActionPreference = 'Stop'
if (Get-ScheduledTask -TaskName {_ps_quote(task_name)} -ErrorAction SilentlyContinue) {{
    Unregister-ScheduledTask -TaskName {_ps_quote(task_name)} -Confirm:$false
}}
"""
    proc = _run_powershell(script)
    if proc.returncode != 0:
        raise SchedulerError(f"取消排程失敗：{_error_text(proc)}")


def is_enabled(task_name: str = TASK_NAME) -> bool:
    proc = subprocess.run(
        ["schtasks.exe", "/Query", "/TN", task_name],
        capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        timeout=30,
    )
    return proc.returncode == 0
