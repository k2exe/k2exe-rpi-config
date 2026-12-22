"""Tkinter wizard: system check, select apps, review, install, done."""
import os
import queue
import signal
import subprocess
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from . import engine
from .catalog import BY_ID
from .elevate import install_command

CHECKED, UNCHECKED = "\u2611", "\u2610"


class Wizard(tk.Tk):
    def __init__(self):
        super().__init__(className="K2exeInstaller")
        self.title("K2EXE Ham Radio Installer")
        self.geometry("860x560")
        self.minsize(720, 460)
        self.rows, self.selected, self.proc = [], set(), None
        self.events = queue.Queue()

        self.heading = ttk.Label(self, font=("TkDefaultFont", 14, "bold"), padding=(12, 10))
        self.heading.pack(fill="x")
        buttons = ttk.Frame(self, padding=10)
        buttons.pack(side="bottom", fill="x")
        self.next_button = ttk.Button(buttons)
        self.next_button.pack(side="right")
        self.back_button = ttk.Button(buttons, text="< Back")
        self.back_button.pack(side="right", padx=6)
        self.cancel_button = ttk.Button(buttons, text="Close", command=self.close)
        self.cancel_button.pack(side="left")
        ttk.Separator(self).pack(side="bottom", fill="x")
        self.body = ttk.Frame(self, padding=(12, 0))
        self.body.pack(fill="both", expand=True)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(100, self.poll)
        self.show_welcome()

    def page(self, title, back=None, forward=None, forward_text="Next >"):
        for child in self.body.winfo_children():
            child.destroy()
        self.heading.config(text=title)
        self.back_button.config(command=back or (lambda: None), state="normal" if back else "disabled")
        self.next_button.config(command=forward or (lambda: None), text=forward_text,
                                state="normal" if forward else "disabled")

    def text(self, content):
        label = ttk.Label(self.body, text=content, wraplength=800, justify="left")
        label.pack(anchor="w", pady=4)
        return label

    # 1. welcome
    def show_welcome(self):
        self.page("Welcome", forward=self.show_select if self.rows else None)
        lines, warnings = engine.system_report()
        self.text("Install or update amateur radio software that is missing or out of date "
                  "in the Raspberry Pi OS repositories.")
        self.text("\n".join(lines))
        for warning in warnings:
            self.text("Warning: " + warning).config(foreground="#b00020")
        self.text("Source builds can take from a few minutes to well over an hour each on a Pi.")
        if not self.rows:
            self.checking = self.text("Checking for the latest releases...")
            self.load()

    def load(self):
        threading.Thread(target=lambda: self.events.put(("rows", engine.all_status())), daemon=True).start()

    # 2. selection
    def show_select(self):
        self.page("Select applications", back=self.show_welcome, forward=self.show_review)
        bar = ttk.Frame(self.body)
        bar.pack(fill="x", pady=(0, 6))
        ttk.Button(bar, text="Select updates",
                   command=lambda: self.select_where(lambda r: r["status"] == "update available")).pack(side="left")
        ttk.Button(bar, text="Select all", command=lambda: self.select_where(lambda r: True)).pack(side="left", padx=6)
        ttk.Button(bar, text="Select none", command=lambda: self.select_where(lambda r: False)).pack(side="left")
        self.reinstall = getattr(self, "reinstall", tk.BooleanVar(value=False))
        ttk.Checkbutton(bar, text="Rebuild even if up to date", variable=self.reinstall).pack(side="right")

        self.summary = ttk.Label(self.body, text="Click a row to select it.", wraplength=800)
        self.summary.pack(side="bottom", anchor="w", pady=4)
        frame = ttk.Frame(self.body)
        frame.pack(fill="both", expand=True)
        columns = ("installed", "latest", "apt", "status")
        self.tree = ttk.Treeview(frame, columns=columns, selectmode="browse")
        self.tree.heading("#0", text="Application")
        self.tree.column("#0", width=200)
        for column, title, width in zip(columns, ("Installed", "Latest", "Apt repo", "Status"),
                                        (100, 90, 170, 170)):
            self.tree.heading(column, text=title)
            self.tree.column(column, width=width)
        scroll = ttk.Scrollbar(frame, command=self.tree.yview)
        self.tree.config(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.tag_configure("unsupported", foreground="gray")
        for row in self.rows:
            if not self.tree.exists(row["category"]):
                self.tree.insert("", "end", row["category"], text=row["category"], open=True)
            self.tree.insert(row["category"], "end", row["id"], tags=() if row["supported"] else ("unsupported",),
                             values=(row["installed"] or "-", row["latest"] or "?", row["apt"] or "-",
                                     row["status"]))
        self.tree.bind("<ButtonRelease-1>", lambda e: self.toggle(self.tree.identify_row(e.y)))
        self.tree.bind("<space>", lambda e: self.toggle(self.tree.focus()))
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.describe(self.tree.focus()))
        self.refresh_marks()

    def describe(self, item):
        for row in self.rows:
            if row["id"] == item:
                error = f"  (version check failed: {row['error']})" if row["error"] else ""
                self.summary.config(text=row["summary"] + error)

    def selectable(self, row):
        return row["supported"] and bool(row["latest"])

    def toggle(self, item):
        if any(r["id"] == item and self.selectable(r) for r in self.rows):
            self.selected ^= {item}
            self.refresh_marks()

    def select_where(self, test):
        self.selected = {r["id"] for r in self.rows if self.selectable(r) and test(r)}
        self.refresh_marks()

    def refresh_marks(self):
        for row in self.rows:
            mark = CHECKED if row["id"] in self.selected else UNCHECKED
            self.tree.item(row["id"], text=f"{mark} {row['name']}")
        self.next_button.config(state="normal" if self.selected else "disabled")

    # 3. review
    def show_review(self):
        self.page("Review", back=self.show_select, forward=self.start_install, forward_text="Install")
        state = engine.load_state()
        ids = [r["id"] for r in self.rows if r["id"] in self.selected]
        rows = {r["id"]: r for r in self.rows}
        how = {"autotools": "build from source", "cmake": "build from source", "deb": "upstream .deb",
               "appimage": "upstream AppImage", "binary": "upstream binary"}
        self.text("The following will happen, in this order:")
        for app_id in engine.plan(ids, state):
            extra = "" if app_id in ids else "  (required by your selection)"
            self.text(f"    {BY_ID[app_id].name} {rows[app_id]['latest']}: {how[BY_ID[app_id].kind]}{extra}")
        self.text("Build dependencies are installed with apt. Source builds go to /usr/local and take "
                  "precedence over apt packages of the same program.")

    # 4. progress
    def start_install(self):
        ids = [r["id"] for r in self.rows if r["id"] in self.selected]
        self.page("Installing")
        self.status = self.text("Starting...")
        self.bar = ttk.Progressbar(self.body, maximum=1)
        self.bar.pack(fill="x", pady=4)
        frame = ttk.Frame(self.body)
        frame.pack(fill="both", expand=True)
        self.log = tk.Text(frame, state="disabled", wrap="none", font="TkFixedFont", height=10)
        scroll = ttk.Scrollbar(frame, command=self.log.yview)
        self.log.config(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.log.pack(fill="both", expand=True)
        self.results = {}
        cmd, env = install_command(ids, self.reinstall.get(), graphical=True)
        try:
            self.proc = subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, text=True, errors="replace",
                                         start_new_session=False)
        except OSError as exc:
            messagebox.showerror("Cannot start", str(exc))
            self.show_select()
            return
        self.cancel_button.config(text="Cancel")
        threading.Thread(target=self.reader, args=(self.proc,), daemon=True).start()

    def reader(self, proc):
        for line in proc.stdout:
            self.events.put(("line", line))
        self.events.put(("exit", proc.wait()))

    def handle_line(self, line):
        if line.startswith(engine.MARK):
            _, kind, app_id, *rest = line.split()
            if kind == "start":
                number, total = int(rest[0]), int(rest[1])
                self.status.config(text=f"{BY_ID[app_id].name}  ({number} of {total})")
                self.bar.config(maximum=total, value=number - 1)
            else:
                self.results[app_id] = rest[0]
                self.bar.step(0.999)
            return
        at_end = self.log.yview()[1] > 0.99
        self.log.config(state="normal")
        self.log.insert("end", line)
        if int(self.log.index("end-1c").split(".")[0]) > 3000:
            self.log.delete("1.0", "1000.0")
        self.log.config(state="disabled")
        if at_end:
            self.log.see("end")

    # 5. done
    def finished(self, code):
        self.proc = None
        self.cancel_button.config(text="Close", state="normal")
        title = {0: "Finished", 130: "Cancelled"}.get(code, "Finished with errors")
        words = {"ok": "installed", "current": "already up to date", "failed": "FAILED"}
        parts = [f"{BY_ID[a].name}: {words[r]}" for a, r in self.results.items()]
        self.heading.config(text=title)
        self.status.config(text="; ".join(parts) or "Nothing was installed. See the log below.")
        self.next_button.config(state="normal", text="Back to list", command=self.restart)

    def restart(self):
        self.selected.clear()
        self.rows = []
        self.show_welcome()

    def close(self):
        if not self.proc:
            self.destroy()
        elif messagebox.askyesno("Cancel installation", "Stop the installation?"):
            self.proc.send_signal(signal.SIGTERM)
            self.cancel_button.config(state="disabled")
            self.status.config(text="Stopping... (a running apt step is allowed to finish)")

    def poll(self):
        for _ in range(500):
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "rows":
                self.rows = value
                if self.heading.cget("text") == "Welcome":
                    self.checking.config(text="Ready.")
                    self.next_button.config(state="normal", command=self.show_select)
            elif kind == "line":
                self.handle_line(value)
            else:
                self.finished(value)
        self.after(100, self.poll)


def main():
    if os.geteuid() == 0 and os.environ.get("SUDO_USER"):
        print("Note: start the GUI as your normal user; it asks for sudo when needed.")
    Wizard().mainloop()
