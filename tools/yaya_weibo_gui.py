"""Windows window for exporting 朱怡欣 Weibo posts by date range."""

from datetime import date
import json
import os
from pathlib import Path
from queue import Empty, Queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from tools.export_yaya_weibo import ACCOUNT_IDS, run_range_export, validate_request


def default_output_directory(frozen=False, home=None):
    if frozen:
        return Path(home or Path.home()) / "Documents" / "牙牙微博导出"
    return Path(__file__).resolve().parents[1] / "exports" / "yaya-weibo"


DEFAULT_OUTPUT = default_output_directory(frozen=getattr(sys, "frozen", False))
CONFIG_PATH = Path(os.environ.get("APPDATA", str(Path.home() / "AppData/Roaming"))) / "牙牙微博导出" / "settings.json"
ROAMING_DIRECTORY = Path(os.environ.get("APPDATA", str(Path.home() / "AppData/Roaming")))


def _load_config(config_path):
    try:
        config = json.loads(Path(config_path).read_text(encoding="utf-8"))
        return config if isinstance(config, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_config(config, config_path):
    config_path = Path(config_path)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")


def load_output_directory(config_path=CONFIG_PATH):
    saved = _load_config(config_path).get("output_directory")
    if isinstance(saved, str) and saved.strip():
        return Path(saved).expanduser()
    return DEFAULT_OUTPUT


def save_output_directory(directory, config_path=CONFIG_PATH):
    config = _load_config(config_path)
    config["output_directory"] = str(directory)
    _save_config(config, config_path)


def load_yaya_directory(config_path=CONFIG_PATH):
    saved = _load_config(config_path).get("yaya_directory")
    return Path(saved).expanduser() if isinstance(saved, str) and saved.strip() else None


def save_yaya_directory(directory, config_path=CONFIG_PATH):
    config = _load_config(config_path)
    config["yaya_directory"] = str(directory)
    _save_config(config, config_path)


def _valid_settings_file(folder):
    candidate = Path(folder) / "settings.json"
    try:
        settings = json.loads(candidate.read_text(encoding="utf-8"))
        return candidate if isinstance(settings, dict) and settings.get("p48Token") else None
    except (OSError, ValueError):
        return None


def resolve_yaya_settings(saved_directory, roaming_directory):
    for folder in (saved_directory, Path(roaming_directory) / "牙牙消息"):
        if folder is not None:
            candidate = _valid_settings_file(folder)
            if candidate is not None:
                return candidate
    return None


def format_date_range(account_name, start_parts, end_parts):
    try:
        start = date(*(int(part) for part in start_parts)).isoformat()
        end = date(*(int(part) for part in end_parts)).isoformat()
    except (TypeError, ValueError):
        return "当前日期无效，请重新选择年、月、日。"
    return f"当前选择：{account_name} · {start} 至 {end}（含起止日期）"


def build_request(start_parts, end_parts, save_text, save_images, output_text, account_name="朱怡欣"):
    try:
        start = date(*(int(part) for part in start_parts)).isoformat()
        end = date(*(int(part) for part in end_parts)).isoformat()
    except (TypeError, ValueError) as error:
        raise ValueError("日期无效，请检查年、月、日") from error
    validate_request(start, end, save_text, save_images)
    if not str(output_text).strip():
        raise ValueError("请选择保存位置")
    if account_name not in ACCOUNT_IDS:
        raise ValueError("请选择有效的抓取账号")
    return start, end, save_text, save_images, Path(output_text).expanduser(), account_name, ACCOUNT_IDS[account_name]


def format_summary(result):
    total = len(result["posts"])
    failed_ids = {item["id"] for item in result["errors"] if item.get("id")}
    message = f"已处理 {total} 条微博，{len(failed_ids)} 条有失败项。"
    if all(key in result for key in ("account", "start", "end")):
        message += f"\n实际抓取范围：{result['account']} · {result['start']} 至 {result['end']}"
    if result["incomplete"]:
        message += "\n有页面读取失败，本次结果不完整。"
    message += f"\n保存位置：{result['output']}"
    return message


class ExportWindow:
    def __init__(self, root):
        self.root = root
        self.root.title("牙牙微博导出")
        self.root.geometry("800x850")
        self.root.minsize(760, 720)
        self.root.configure(bg="#faf5f3")
        self.events = Queue()
        self.running = False
        self.last_output = None
        self._build()
        self.root.after(100, self._poll)
        self.root.protocol("WM_DELETE_WINDOW", self._close)

    def _build(self):
        style = ttk.Style(self.root)
        style.configure("Card.TFrame", background="#fffaf8")
        style.configure("Title.TLabel", background="#faf5f3", foreground="#3d2d30", font=("Microsoft YaHei UI", 19, "bold"))
        style.configure("Hint.TLabel", background="#faf5f3", foreground="#8a7377", font=("Microsoft YaHei UI", 9))
        style.configure("Card.TLabel", background="#fffaf8", foreground="#47373a", font=("Microsoft YaHei UI", 10))
        style.configure("Accent.TButton", font=("Microsoft YaHei UI", 10, "bold"), padding=(16, 8))
        style.configure("Treeview", rowheight=27, font=("Microsoft YaHei UI", 9))

        outer = ttk.Frame(self.root, padding=20)
        outer.pack(fill="both", expand=True)
        outer.configure(style="Card.TFrame")
        ttk.Label(outer, text="牙牙微博导出", style="Title.TLabel").pack(anchor="w")
        ttk.Label(outer, text="选择抓取账号和日期  ·  只导出勾选的内容  ·  视频不抓取", style="Hint.TLabel").pack(anchor="w", pady=(2, 18))

        card = ttk.Frame(outer, style="Card.TFrame", padding=16)
        card.pack(fill="x")
        ttk.Label(card, text="抓取账号", style="Card.TLabel").grid(row=0, column=0, sticky="w", pady=5)
        self.account_var = tk.StringVar(value="朱怡欣")
        ttk.Combobox(card, textvariable=self.account_var, values=list(ACCOUNT_IDS), width=17, state="readonly").grid(row=0, column=1, columnspan=3, sticky="w", pady=5)
        self.start_vars = self._date_row(card, "开始日期", 1, (2023, 11, 1))
        self.end_vars = self._date_row(card, "结束日期", 2, (2023, 11, 30))
        self.range_var = tk.StringVar()
        for variable in (*self.start_vars, *self.end_vars, self.account_var):
            variable.trace_add("write", self._update_range_preview)
        self._update_range_preview()
        ttk.Label(card, textvariable=self.range_var, style="Card.TLabel").grid(row=3, column=0, columnspan=5, sticky="w", pady=(8, 2))
        ttk.Label(card, text="抓取内容", style="Card.TLabel").grid(row=4, column=0, sticky="w", pady=10)
        self.save_text = tk.BooleanVar(value=True)
        self.save_images = tk.BooleanVar(value=True)
        ttk.Checkbutton(card, text="微博文案", variable=self.save_text).grid(row=4, column=1, sticky="w")
        ttk.Checkbutton(card, text="图片", variable=self.save_images).grid(row=4, column=2, sticky="w")

        ttk.Label(card, text="保存位置", style="Card.TLabel").grid(row=5, column=0, sticky="w", pady=(8, 0))
        self.output_var = tk.StringVar(value=str(load_output_directory()))
        ttk.Entry(card, textvariable=self.output_var).grid(row=5, column=1, columnspan=3, sticky="ew", padx=(0, 8), pady=(8, 0))
        ttk.Button(card, text="选择…", command=self._choose_folder).grid(row=5, column=4, pady=(8, 0))
        card.columnconfigure(3, weight=1)
        ttk.Label(card, text="牙牙消息目录", style="Card.TLabel").grid(row=6, column=0, sticky="w", pady=(8, 0))
        detected = resolve_yaya_settings(load_yaya_directory(), ROAMING_DIRECTORY)
        self.yaya_dir_var = tk.StringVar(value=str(detected.parent) if detected else "")
        ttk.Entry(card, textvariable=self.yaya_dir_var, state="readonly").grid(row=6, column=1, columnspan=3, sticky="ew", padx=(0, 8), pady=(8, 0))
        ttk.Button(card, text="选择…", command=self._choose_yaya_folder).grid(row=6, column=4, pady=(8, 0))
        ttk.Label(card, text="请选择包含 settings.json 的牙牙消息数据文件夹；不会复制登录信息。", style="Card.TLabel").grid(row=7, column=0, columnspan=5, sticky="w", pady=(10, 0))
        ttk.Label(card, text="查较早的微博时，需要先从最新微博逐页往前翻。", style="Card.TLabel").grid(row=8, column=0, columnspan=5, sticky="w", pady=(4, 0))

        actions = ttk.Frame(outer, style="Card.TFrame")
        actions.pack(fill="x", pady=(18, 8))
        self.start_button = ttk.Button(actions, text="开始抓取", command=self._start, style="Accent.TButton")
        self.start_button.pack(side="left")
        self.open_button = ttk.Button(actions, text="打开结果文件夹", command=self._open_output, state="disabled")
        self.open_button.pack(side="left", padx=10)

        self.status = tk.StringVar(value="准备就绪，选择日期后点击“开始抓取”。")
        ttk.Label(outer, textvariable=self.status, style="Card.TLabel", wraplength=680).pack(anchor="w", pady=(4, 5))
        self.progress = ttk.Progressbar(outer, mode="determinate")
        self.progress.pack(fill="x", pady=(0, 17))

        ttk.Label(outer, text="失败项目（若有）", style="Card.TLabel").pack(anchor="w", pady=(0, 5))
        tree_frame = ttk.Frame(outer)
        tree_frame.pack(fill="both", expand=True)
        self.failures = ttk.Treeview(tree_frame, columns=("date", "id", "reason"), show="headings", selectmode="browse")
        for key, label, width in (("date", "日期", 110), ("id", "微博 ID", 175), ("reason", "失败原因", 410)):
            self.failures.heading(key, text=label)
            self.failures.column(key, width=width, anchor="w")
        scrollbar = ttk.Scrollbar(tree_frame, orient="vertical", command=self.failures.yview)
        self.failures.configure(yscrollcommand=scrollbar.set)
        self.failures.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

    def _date_row(self, parent, label, row, defaults):
        ttk.Label(parent, text=label, style="Card.TLabel").grid(row=row, column=0, sticky="w", pady=5)
        choices = [range(2015, max(date.today().year, 2026) + 1), range(1, 13), range(1, 32)]
        controls = ttk.Frame(parent, style="Card.TFrame")
        controls.grid(row=row, column=1, columnspan=3, sticky="w", pady=5)
        vars_ = []
        for column, (values, default, suffix) in enumerate(zip(choices, defaults, ("年", "月", "日")), 1):
            var = tk.StringVar(value=str(default))
            box = ttk.Combobox(controls, textvariable=var, values=list(values), width=7 if column == 1 else 4, state="readonly")
            box.pack(side="left", padx=(0, 3))
            ttk.Label(controls, text=suffix, style="Card.TLabel").pack(side="left", padx=(0, 14))
            vars_.append(var)
        return vars_

    def _choose_folder(self):
        path = filedialog.askdirectory(parent=self.root, initialdir=self.output_var.get() or str(DEFAULT_OUTPUT))
        if path:
            self.output_var.set(path)
            self._remember_output(path)

    def _choose_yaya_folder(self):
        folder = filedialog.askdirectory(parent=self.root, initialdir=self.yaya_dir_var.get() or str(ROAMING_DIRECTORY))
        if not folder:
            return None
        settings_path = _valid_settings_file(folder)
        if settings_path is None:
            messagebox.showwarning("未找到登录文件", "请选择包含已登录 settings.json 的牙牙消息数据文件夹，不是程序安装目录。", parent=self.root)
            return None
        self.yaya_dir_var.set(folder)
        try:
            save_yaya_directory(folder)
        except OSError as error:
            messagebox.showwarning("无法记住牙牙消息目录", f"本次仍可使用，但下次可能需要重新选择。\n{error}", parent=self.root)
        return settings_path

    def _update_range_preview(self, *_):
        self.range_var.set(format_date_range(
            self.account_var.get(),
            [value.get() for value in self.start_vars],
            [value.get() for value in self.end_vars],
        ))

    def _remember_output(self, path):
        try:
            save_output_directory(path)
        except OSError as error:
            messagebox.showwarning("无法记住保存位置", f"本次仍可保存到所选目录，但下次打开可能需要重新选择。\n{error}", parent=self.root)

    def _start(self):
        try:
            request = build_request(
                [value.get() for value in self.start_vars],
                [value.get() for value in self.end_vars],
                self.save_text.get(), self.save_images.get(), self.output_var.get(), self.account_var.get(),
            )
        except ValueError as error:
            messagebox.showwarning("请检查设置", str(error), parent=self.root)
            return
        settings_path = resolve_yaya_settings(self.yaya_dir_var.get() or None, ROAMING_DIRECTORY)
        if settings_path is None:
            settings_path = self._choose_yaya_folder()
            if settings_path is None:
                return
        self._remember_output(request[4])
        self.running = True
        self.last_output = None
        self.start_button.configure(state="disabled")
        self.open_button.configure(state="disabled")
        for item in self.failures.get_children():
            self.failures.delete(item)
        self.status.set(f"正在查找 {request[5]} 的微博：{request[0]} 至 {request[1]}…")
        self.progress.configure(mode="indeterminate")
        self.progress.start(10)
        threading.Thread(target=self._worker, args=(*request, settings_path), daemon=True).start()

    def _worker(self, start, end, save_text, save_images, output, owner_name, owner_id, settings_path):
        try:
            settings = json.loads(settings_path.read_text(encoding="utf-8"))
            if not settings.get("p48Token"):
                raise ValueError("牙牙消息尚未登录口袋48，请先在牙牙消息内登录")
            result = run_range_export(settings, start, end, save_text, save_images, output,
                                      lambda event: self.events.put(("progress", event)), owner_name, owner_id)
            result.update(account=owner_name, start=start, end=end)
            self.events.put(("done", result))
        except Exception as error:
            self.events.put(("error", f"{type(error).__name__}: {error}"))

    def _poll(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "progress":
                    self._show_progress(value)
                elif kind == "done":
                    self._show_done(value)
                else:
                    self._show_error(value)
        except Empty:
            pass
        self.root.after(100, self._poll)

    def _show_progress(self, event):
        if event["type"] == "scan":
            self.status.set(f"正在查找 {event['date']} 附近的微博 · 已扫描 {event['page']} 页 · 已找到 {event['found']} 条")
        elif event["type"] == "download":
            self.progress.stop()
            self.progress.configure(mode="determinate", maximum=max(1, event["total"]), value=event["completed"])
            self.status.set(f"正在抓取 {event['date']} 的微博 · 已完成 {event['completed']}/{event['total']} 条")

    def _show_done(self, result):
        self.running = False
        self.progress.stop()
        self.progress.configure(mode="determinate", maximum=1, value=1)
        self.start_button.configure(state="normal")
        self.open_button.configure(state="normal")
        self.last_output = result["output"]
        for error in result["errors"]:
            self.failures.insert("", "end", values=(error.get("date", "未知"), error.get("id", ""), error["reason"]))
        self.status.set(f"抓取结束：已处理 {len(result['posts'])} 条，失败项目 {len(result['errors'])} 个。")
        title = "抓取完成（结果不完整）" if result["incomplete"] else "抓取完成"
        messagebox.showwarning(title, format_summary(result), parent=self.root) if result["errors"] else messagebox.showinfo(title, format_summary(result), parent=self.root)

    def _show_error(self, message):
        self.running = False
        self.progress.stop()
        self.progress.configure(mode="determinate", value=0)
        self.start_button.configure(state="normal")
        self.status.set("抓取未完成，请查看错误提示。")
        messagebox.showerror("抓取失败", message, parent=self.root)

    def _open_output(self):
        if self.last_output:
            os.startfile(self.last_output)

    def _close(self):
        if self.running and not messagebox.askyesno("任务进行中", "现在关闭会中断抓取，已经保存的文件仍会保留。确定关闭吗？", parent=self.root):
            return
        self.root.destroy()


def main():
    root = tk.Tk()
    ExportWindow(root)
    root.mainloop()


if __name__ == "__main__":
    main()
