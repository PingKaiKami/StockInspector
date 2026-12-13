"""StockInspector 視窗介面（tkinter，Python 內建，不需額外安裝）。"""

from __future__ import annotations

import os
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Callable

from . import config, scheduler
from .excel import LATEST_NAME
from .export import ExportResult, load_last_run, run_export
from .quotes import QuoteError, fetch_quotes, split_codes

FONT = ("Microsoft JhengHei UI", 10)


class App:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.settings = config.load()
        self._jobs: queue.Queue[Callable[[], None]] = queue.Queue()
        self._busy = False

        root.title("StockInspector 台股自選股匯出")
        root.geometry("560x620")
        root.minsize(480, 520)
        root.option_add("*Font", FONT)
        style = ttk.Style(root)
        style.configure(".", font=FONT)
        style.configure("Treeview", rowheight=24)
        style.configure("Primary.TButton", font=(FONT[0], 11, "bold"), padding=(12, 6))

        self._build()
        self._refresh_list()
        self._refresh_schedule_state()
        self._show_last_run()
        self._fill_missing_names()
        root.after(100, self._drain_jobs)

    # ---------- 版面 ----------
    def _build(self) -> None:
        pad = {"padx": 12, "pady": 6}
        main = ttk.Frame(self.root)
        main.pack(fill="both", expand=True, padx=4, pady=4)

        # 自選股清單
        stocks = ttk.LabelFrame(main, text="自選股")
        stocks.pack(fill="both", expand=True, **pad)

        add_row = ttk.Frame(stocks)
        add_row.pack(fill="x", padx=8, pady=(8, 4))
        self.code_entry = ttk.Entry(add_row)
        self.code_entry.pack(side="left", fill="x", expand=True)
        self.code_entry.bind("<Return>", lambda _e: self.add_codes())
        self.add_button = ttk.Button(add_row, text="加入", command=self.add_codes)
        self.add_button.pack(side="left", padx=(6, 0))
        ttk.Label(
            stocks, text="輸入股票代號，可一次貼上多個（例如：2330 0050 6488）", foreground="#666"
        ).pack(anchor="w", padx=8)

        list_frame = ttk.Frame(stocks)
        list_frame.pack(fill="both", expand=True, padx=8, pady=6)
        self.tree = ttk.Treeview(list_frame, columns=("code", "name"), show="headings", height=8)
        self.tree.heading("code", text="股號")
        self.tree.heading("name", text="股名")
        self.tree.column("code", width=100, anchor="center")
        self.tree.column("name", width=300)
        scroll = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="left", fill="y")
        self.tree.bind("<Delete>", lambda _e: self.remove_selected())

        list_buttons = ttk.Frame(stocks)
        list_buttons.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(list_buttons, text="移除選取", command=self.remove_selected).pack(side="left")
        ttk.Button(list_buttons, text="上移", command=lambda: self.move_selected(-1)).pack(side="left", padx=6)
        ttk.Button(list_buttons, text="下移", command=lambda: self.move_selected(1)).pack(side="left")

        # 匯出
        export = ttk.LabelFrame(main, text="匯出 Excel")
        export.pack(fill="x", **pad)
        folder_row = ttk.Frame(export)
        folder_row.pack(fill="x", padx=8, pady=(8, 4))
        ttk.Label(folder_row, text="存到：").pack(side="left")
        self.folder_label = ttk.Label(folder_row, text="", foreground="#333")
        self.folder_label.pack(side="left", fill="x", expand=True)
        ttk.Button(folder_row, text="變更…", command=self.choose_folder).pack(side="left")

        export_row = ttk.Frame(export)
        export_row.pack(fill="x", padx=8, pady=(4, 8))
        self.export_button = ttk.Button(
            export_row, text="立即匯出", style="Primary.TButton", command=self.export_now
        )
        self.export_button.pack(side="left")
        ttk.Button(export_row, text="開啟最新 Excel", command=self.open_latest).pack(side="left", padx=6)
        ttk.Button(export_row, text="開啟資料夾", command=self.open_folder).pack(side="left")

        # 自動匯出
        schedule = ttk.LabelFrame(main, text="自動匯出")
        schedule.pack(fill="x", **pad)
        sched_row = ttk.Frame(schedule)
        sched_row.pack(fill="x", padx=8, pady=8)
        self.schedule_var = tk.BooleanVar(value=False)
        self.schedule_check = ttk.Checkbutton(
            sched_row, text="每週一到五自動匯出，時間", variable=self.schedule_var, command=self.toggle_schedule
        )
        self.schedule_check.pack(side="left")
        self.time_var = tk.StringVar(value=self.settings.schedule_time)
        time_entry = ttk.Entry(sched_row, textvariable=self.time_var, width=7, justify="center")
        time_entry.pack(side="left", padx=6)
        time_entry.bind("<Return>", lambda _e: self.apply_schedule_time())
        time_entry.bind("<FocusOut>", lambda _e: self.apply_schedule_time())
        self.last_run_label = ttk.Label(schedule, text="", foreground="#666")
        self.last_run_label.pack(anchor="w", padx=8, pady=(0, 8))

        # 狀態列
        self.status = ttk.Label(self.root, text="準備就緒", anchor="w", relief="sunken", padding=(8, 3))
        self.status.pack(fill="x", side="bottom")

    # ---------- 背景工作 ----------
    def _run_bg(self, work: Callable[[], Any], done: Callable[[Any, Exception | None], None]) -> None:
        def runner() -> None:
            try:
                result, error = work(), None
            except Exception as exc:  # 交回主執行緒處理
                result, error = None, exc
            self._jobs.put(lambda: done(result, error))

        threading.Thread(target=runner, daemon=True).start()

    def _drain_jobs(self) -> None:
        while not self._jobs.empty():
            self._jobs.get_nowait()()
        self.root.after(100, self._drain_jobs)

    def _set_busy(self, busy: bool, text: str = "") -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"
        self.export_button.configure(state=state)
        self.add_button.configure(state=state)
        self.root.configure(cursor="watch" if busy else "")
        if text:
            self.status.configure(text=text)

    # ---------- 自選股 ----------
    def _refresh_list(self) -> None:
        self.tree.delete(*self.tree.get_children())
        for code in self.settings.codes:
            self.tree.insert("", "end", iid=code, values=(code, self.settings.names.get(code, "")))
        self.folder_label.configure(text=str(self.settings.output_path))

    def _save(self) -> None:
        config.save(self.settings)

    def add_codes(self) -> None:
        if self._busy:
            return
        valid, invalid = split_codes(self.code_entry.get())
        if invalid:
            messagebox.showwarning("代號格式不對", "無法辨識：" + "、".join(invalid))
        new = [c for c in valid if c not in self.settings.codes]
        if not new:
            if valid and not invalid:
                self.status.configure(text="這些股票已經在清單裡了")
            return

        self._set_busy(True, "查詢股票名稱中…")

        def done(result: Any, error: Exception | None) -> None:
            self._set_busy(False)
            if isinstance(error, QuoteError):
                # 連不上網路時仍先加入，之後匯出時再取得名稱
                self.settings.codes.extend(new)
                self.status.configure(text=f"已加入 {len(new)} 檔（暫時查不到名稱：{error}）")
            elif error is not None:
                messagebox.showerror("錯誤", str(error))
                return
            else:
                quotes, missing = result
                for q in quotes:
                    self.settings.codes.append(q.code)
                    self.settings.names[q.code] = q.name
                if missing:
                    messagebox.showwarning("查無此股票", "證交所查不到這些代號：\n" + "、".join(missing))
                self.status.configure(text=f"已加入 {len(quotes)} 檔")
            self.code_entry.delete(0, "end")
            self._save()
            self._refresh_list()

        self._run_bg(lambda: fetch_quotes(new), done)

    def remove_selected(self) -> None:
        selected = set(self.tree.selection())
        if not selected:
            return
        self.settings.codes = [c for c in self.settings.codes if c not in selected]
        self._save()
        self._refresh_list()
        self.status.configure(text=f"已移除 {len(selected)} 檔")

    def move_selected(self, step: int) -> None:
        selected = self.tree.selection()
        if len(selected) != 1:
            return
        codes = self.settings.codes
        index = codes.index(selected[0])
        target = index + step
        if 0 <= target < len(codes):
            codes[index], codes[target] = codes[target], codes[index]
            self._save()
            self._refresh_list()
            self.tree.selection_set(selected[0])

    # ---------- 匯出 ----------
    def choose_folder(self) -> None:
        chosen = filedialog.askdirectory(initialdir=str(self.settings.output_path), title="選擇 Excel 存放位置")
        if chosen:
            self.settings.output_dir = str(Path(chosen))
            self._save()
            self._refresh_list()

    def export_now(self) -> None:
        if self._busy:
            return
        self._set_busy(True, "向證交所查詢報價中…")

        def done(result: ExportResult | None, error: Exception | None) -> None:
            self._set_busy(False)
            if error is not None or result is None:
                messagebox.showerror("匯出失敗", str(error))
                self.status.configure(text="匯出失敗")
                return
            self._fill_missing_names()
            if not result.ok:
                messagebox.showerror("匯出失敗", result.message)
                self.status.configure(text="匯出失敗：" + result.message)
                return
            self.status.configure(text=f"{result.message} → {result.path}")
            if result.warnings:
                messagebox.showwarning("匯出完成，但有提醒", "\n\n".join(result.warnings))

        self._run_bg(lambda: run_export(self.settings, source="manual"), done)

    def _fill_missing_names(self) -> None:
        # 先前離線加入（或手動編輯設定檔）的股票，名稱在之後補上
        if any(c not in self.settings.names for c in self.settings.codes):
            def done(result: Any, error: Exception | None) -> None:
                if error is None and result:
                    for q in result[0]:
                        self.settings.names[q.code] = q.name
                    self._save()
                    self._refresh_list()

            missing = [c for c in self.settings.codes if c not in self.settings.names]
            self._run_bg(lambda: fetch_quotes(missing), done)

    def open_latest(self) -> None:
        latest = self.settings.output_path / LATEST_NAME
        if not latest.exists():
            messagebox.showinfo("還沒有檔案", "還沒有匯出過，請先按「立即匯出」。")
            return
        os.startfile(latest)  # type: ignore[attr-defined]

    def open_folder(self) -> None:
        folder = self.settings.output_path
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(folder)  # type: ignore[attr-defined]

    # ---------- 排程 ----------
    def _refresh_schedule_state(self) -> None:
        self._run_bg(scheduler.is_enabled, lambda enabled, _err: self.schedule_var.set(bool(enabled)))

    def _show_last_run(self) -> None:
        last = load_last_run()
        if last is None:
            text = "自動匯出還沒有執行過"
        elif last.ok:
            text = f"上次自動匯出：{last.at}　成功，{last.message}"
        else:
            text = f"上次自動匯出：{last.at}　失敗：{last.message}"
        self.last_run_label.configure(text=text, foreground="#666" if last is None or last.ok else "#C62828")

    def _register(self, at: str, on_done: Callable[[bool], None]) -> None:
        self.status.configure(text="設定自動匯出中…")

        def done(_result: Any, error: Exception | None) -> None:
            if error is not None:
                messagebox.showerror("自動匯出設定失敗", str(error))
                on_done(False)
                return
            on_done(True)

        self._run_bg(lambda: scheduler.enable(at), done)

    def toggle_schedule(self) -> None:
        if self.schedule_var.get():
            at = scheduler.normalize_time(self.time_var.get())
            if at is None:
                messagebox.showwarning("時間格式不對", "請用 HH:MM 格式，例如 13:40")
                self.schedule_var.set(False)
                return
            if not self.settings.codes:
                messagebox.showinfo("提醒", "自選股清單目前是空的，記得加入股票，自動匯出才會有資料。")

            def finished(ok: bool) -> None:
                self.schedule_var.set(ok)
                if ok:
                    self.settings.schedule_time = at
                    self.time_var.set(at)
                    self._save()
                    self.status.configure(text=f"已開啟自動匯出：每週一到五 {at}")

            self._register(at, finished)
        else:
            def done(_result: Any, error: Exception | None) -> None:
                if error is not None:
                    messagebox.showerror("取消失敗", str(error))
                    self.schedule_var.set(True)
                else:
                    self.status.configure(text="已關閉自動匯出")

            self._run_bg(scheduler.disable, done)

    def apply_schedule_time(self) -> None:
        at = scheduler.normalize_time(self.time_var.get())
        if at is None:
            self.time_var.set(self.settings.schedule_time)
            self.status.configure(text="時間格式請用 HH:MM，已還原")
            return
        if at == self.settings.schedule_time:
            return
        if not self.schedule_var.get():
            self.settings.schedule_time = at
            self._save()
            return

        def finished(ok: bool) -> None:
            if ok:
                self.settings.schedule_time = at
                self._save()
                self.status.configure(text=f"自動匯出時間已改為 {at}")
            else:
                self.time_var.set(self.settings.schedule_time)

        self._register(at, finished)


def run() -> None:
    try:  # 高 DPI 螢幕上字才不會糊
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    App(root)
    root.mainloop()
