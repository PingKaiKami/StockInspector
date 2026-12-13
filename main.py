"""StockInspector 進入點。

    StockInspector.exe            開啟視窗
    StockInspector.exe --export   不開視窗，直接匯出（給工作排程器用）
"""

from __future__ import annotations

import sys


def main() -> int:
    if "--export" in sys.argv[1:]:
        from stockinspector import config
        from stockinspector.export import run_export

        result = run_export(config.load(), source="schedule")
        if sys.stdout is not None:
            print(result.message, result.path, *result.warnings, sep="\n")
        return 0 if result.ok else 1

    from stockinspector.gui import run

    run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
