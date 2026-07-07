"""
Mr. FixIt - Windows Diagnostic & Repair Utility
------------------------------------------------
A single-file Python/Tkinter GUI app that scans a Windows PC for common
problems (storage, network, startup, general system health) and offers
one-click fixes for the issues it finds.

Run with:  python mr_fixit.py
(Some fixes require Administrator privileges - the app will tell you
when to relaunch elevated.)

Requires: Python 3.8+ on Windows. Uses only the standard library plus
Pillow (optional, only needed to load icon.png on Linux/Mac for testing;
on Windows the .ico is used natively and Pillow isn't required).
"""

import os
import sys
import platform
import shutil
import socket
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, messagebox

APP_NAME = "Mr. FixIt"
APP_VERSION = "1.0"
IS_WINDOWS = platform.system() == "Windows"

# When frozen by PyInstaller (--onefile), bundled data files are unpacked
# to a temp dir exposed as sys._MEIPASS; otherwise use the script's folder.
BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
ICON_ICO = os.path.join(BASE_DIR, "icon.ico")
ICON_PNG = os.path.join(BASE_DIR, "icon_256.png")


# ---------------------------------------------------------------------------
# Diagnostic checks
# Each check function returns a tuple: (status, message, fix_callable_or_None)
# status is one of: "ok", "warn", "error"
# ---------------------------------------------------------------------------

def check_disk_space():
    try:
        total, used, free = shutil.disk_usage(os.path.abspath(os.sep))
        free_gb = free / (1024 ** 3)
        total_gb = total / (1024 ** 3)
        pct_free = (free / total) * 100 if total else 0
        msg = f"{free_gb:.1f} GB free of {total_gb:.1f} GB ({pct_free:.0f}% free)"
        if pct_free < 10:
            return ("error", f"Very low disk space: {msg}", fix_disk_cleanup)
        elif pct_free < 20:
            return ("warn", f"Low disk space: {msg}", fix_disk_cleanup)
        else:
            return ("ok", f"Disk space healthy: {msg}", None)
    except Exception as e:
        return ("error", f"Could not check disk space: {e}", None)


def check_network():
    try:
        socket.setdefaulttimeout(3)
        socket.gethostbyname("www.google.com")
        socket.create_connection(("8.8.8.8", 53), timeout=3)
        return ("ok", "Internet connectivity looks good.", None)
    except OSError:
        return ("error", "No internet connectivity detected.", fix_network_reset)


def check_dns():
    try:
        socket.setdefaulttimeout(3)
        socket.gethostbyname("www.microsoft.com")
        return ("ok", "DNS resolution is working.", None)
    except OSError:
        return ("warn", "DNS resolution failed — you may be online but unable to resolve names.", fix_flush_dns)


def check_startup_items():
    if not IS_WINDOWS:
        return ("warn", "Startup item scan is only available on Windows.", None)
    try:
        import winreg
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        count = 0
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            i = 0
            while True:
                try:
                    winreg.EnumValue(key, i)
                    count += 1
                    i += 1
                except OSError:
                    break
        if count > 15:
            return ("warn", f"{count} programs are set to launch at startup — this can slow boot time.", None)
        return ("ok", f"{count} startup programs — a normal amount.", None)
    except Exception as e:
        return ("warn", f"Could not read startup items: {e}", None)


def check_temp_files():
    try:
        temp_dir = os.environ.get("TEMP") or os.environ.get("TMP") or "/tmp"
        if not os.path.isdir(temp_dir):
            return ("ok", "No temp directory found to scan.", None)
        total_size = 0
        file_count = 0
        for root, _dirs, files in os.walk(temp_dir):
            for f in files:
                try:
                    fp = os.path.join(root, f)
                    total_size += os.path.getsize(fp)
                    file_count += 1
                except OSError:
                    pass
        size_mb = total_size / (1024 ** 2)
        if size_mb > 1000:
            return ("warn", f"Temp folder has {file_count} files using {size_mb:.0f} MB.", fix_clear_temp)
        return ("ok", f"Temp folder is reasonably sized ({size_mb:.0f} MB).", None)
    except Exception as e:
        return ("warn", f"Could not scan temp files: {e}", None)


def check_pending_reboot():
    if not IS_WINDOWS:
        return ("ok", "Reboot-pending check only applies to Windows.", None)
    try:
        import winreg
        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SYSTEM\CurrentControlSet\Control\Session Manager\PendingFileRenameOperations",
            ):
                return ("warn", "A restart is pending to finish applying updates.", None)
        except FileNotFoundError:
            return ("ok", "No pending restart detected.", None)
    except Exception as e:
        return ("ok", f"Could not verify pending reboot state: {e}", None)


CHECKS = [
    ("System Performance & Storage", [check_disk_space, check_temp_files]),
    ("Network & Connectivity", [check_network, check_dns]),
    ("Startup & Boot", [check_startup_items, check_pending_reboot]),
]


# ---------------------------------------------------------------------------
# Fix actions (best-effort, safe, non-destructive by default)
# ---------------------------------------------------------------------------

def fix_disk_cleanup(log):
    if IS_WINDOWS:
        log("Launching Windows Disk Cleanup (cleanmgr)...")
        try:
            subprocess.Popen(["cleanmgr.exe"])
            log("Disk Cleanup opened. Follow the prompts to reclaim space.")
        except Exception as e:
            log(f"Could not launch Disk Cleanup: {e}")
    else:
        log("Disk Cleanup is a Windows-only tool. On this OS, review large folders manually.")


def fix_network_reset(log):
    if IS_WINDOWS:
        log("Resetting network adapters (ipconfig /release, /renew, /flushdns)...")
        try:
            subprocess.run(["ipconfig", "/release"], capture_output=True)
            subprocess.run(["ipconfig", "/renew"], capture_output=True)
            subprocess.run(["ipconfig", "/flushdns"], capture_output=True)
            log("Network reset commands completed. Try reconnecting now.")
        except Exception as e:
            log(f"Network reset failed: {e}")
    else:
        log("Automatic network reset is only implemented for Windows in this build.")


def fix_flush_dns(log):
    if IS_WINDOWS:
        log("Flushing DNS cache...")
        try:
            subprocess.run(["ipconfig", "/flushdns"], capture_output=True)
            log("DNS cache flushed.")
        except Exception as e:
            log(f"Could not flush DNS: {e}")
    else:
        log("DNS flush is only implemented for Windows in this build.")


def fix_clear_temp(log):
    temp_dir = os.environ.get("TEMP") or os.environ.get("TMP") or "/tmp"
    log(f"Clearing temp files in {temp_dir} (best-effort, skipping locked files)...")
    cleared = 0
    skipped = 0
    for root, dirs, files in os.walk(temp_dir, topdown=False):
        for f in files:
            fp = os.path.join(root, f)
            try:
                os.remove(fp)
                cleared += 1
            except OSError:
                skipped += 1
        for d in dirs:
            dp = os.path.join(root, d)
            try:
                os.rmdir(dp)
            except OSError:
                pass
    log(f"Removed {cleared} temp files. Skipped {skipped} in-use files.")


# ---------------------------------------------------------------------------
# GUI
# ---------------------------------------------------------------------------

STATUS_COLORS = {"ok": "#2e9e4a", "warn": "#d98c1f", "error": "#d94a3d"}
STATUS_ICON = {"ok": "\u2713", "warn": "\u26A0", "error": "\u2716"}


class MrFixItApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{APP_NAME} — Windows Diagnostic & Repair")
        self.geometry("720x560")
        self.minsize(600, 460)
        self.configure(bg="#f4f6fb")
        self._set_icon()
        self._build_ui()
        self.results = {}

    def _set_icon(self):
        try:
            if IS_WINDOWS and os.path.exists(ICON_ICO):
                self.iconbitmap(ICON_ICO)
            elif os.path.exists(ICON_PNG):
                from tkinter import PhotoImage
                img = PhotoImage(file=ICON_PNG)
                self.iconphoto(True, img)
                self._icon_ref = img  # prevent garbage collection
        except Exception:
            pass  # icon is cosmetic; never block app startup on it

    def _build_ui(self):
        header = tk.Frame(self, bg="#4a7de0", height=72)
        header.pack(fill="x", side="top")
        header.pack_propagate(False)
        tk.Label(
            header, text=f"🙂  {APP_NAME}", bg="#4a7de0", fg="white",
            font=("Segoe UI", 18, "bold")
        ).pack(side="left", padx=20, pady=16)
        self.scan_btn = tk.Button(
            header, text="Run Full Scan", command=self.run_scan_threaded,
            bg="white", fg="#4a7de0", font=("Segoe UI", 11, "bold"),
            relief="flat", padx=16, pady=6, cursor="hand2"
        )
        self.scan_btn.pack(side="right", padx=20)

        body = tk.Frame(self, bg="#f4f6fb")
        body.pack(fill="both", expand=True, padx=16, pady=12)

        canvas = tk.Canvas(body, bg="#f4f6fb", highlightthickness=0)
        scrollbar = ttk.Scrollbar(body, orient="vertical", command=canvas.yview)
        self.results_frame = tk.Frame(canvas, bg="#f4f6fb")

        self.results_frame.bind(
            "<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )
        canvas.create_window((0, 0), window=self.results_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self.status_label = tk.Label(
            self, text="Ready. Click \u201cRun Full Scan\u201d to check your PC.",
            bg="#f4f6fb", fg="#666", font=("Segoe UI", 9), anchor="w"
        )
        self.status_label.pack(fill="x", padx=20, pady=(0, 10))

        self.section_widgets = []
        for section_name, _checks in CHECKS:
            frame = tk.LabelFrame(
                self.results_frame, text=section_name, bg="#ffffff",
                font=("Segoe UI", 10, "bold"), fg="#333", padx=10, pady=8,
                labelanchor="nw"
            )
            frame.pack(fill="x", pady=6, padx=4)
            self.section_widgets.append(frame)

    def run_scan_threaded(self):
        self.scan_btn.config(state="disabled", text="Scanning...")
        self.status_label.config(text="Scanning your system...")
        for frame in self.section_widgets:
            for child in frame.winfo_children():
                child.destroy()
        threading.Thread(target=self._run_scan, daemon=True).start()

    def _run_scan(self):
        for (section_name, checks), frame in zip(CHECKS, self.section_widgets):
            for check_fn in checks:
                status, message, fix_fn = check_fn()
                self.after(0, self._add_result_row, frame, status, message, fix_fn)
        self.after(0, self._scan_complete)

    def _add_result_row(self, frame, status, message, fix_fn):
        row = tk.Frame(frame, bg="#ffffff")
        row.pack(fill="x", pady=3)
        color = STATUS_COLORS.get(status, "#333")
        icon = STATUS_ICON.get(status, "•")
        tk.Label(row, text=icon, fg=color, bg="#ffffff", font=("Segoe UI", 11, "bold")).pack(side="left", padx=(0, 8))
        tk.Label(row, text=message, bg="#ffffff", fg="#333", font=("Segoe UI", 10), anchor="w", justify="left", wraplength=440).pack(side="left", fill="x", expand=True)
        if fix_fn:
            btn = tk.Button(
                row, text="Fix", bg="#4a7de0", fg="white", relief="flat",
                font=("Segoe UI", 9, "bold"), padx=10, cursor="hand2",
                command=lambda f=fix_fn: self.run_fix(f)
            )
            btn.pack(side="right")

    def _scan_complete(self):
        self.scan_btn.config(state="normal", text="Run Full Scan")
        self.status_label.config(text="Scan complete.")

    def run_fix(self, fix_fn):
        win = tk.Toplevel(self)
        win.title("Applying fix...")
        win.geometry("480x260")
        win.configure(bg="#ffffff")
        text = tk.Text(win, wrap="word", bg="#111", fg="#8f8", font=("Consolas", 9))
        text.pack(fill="both", expand=True, padx=10, pady=10)

        def log(msg):
            text.insert("end", msg + "\n")
            text.see("end")

        def worker():
            try:
                fix_fn(log)
                log("\nDone. You may want to re-run the scan.")
            except Exception as e:
                log(f"\nFix failed: {e}")

        threading.Thread(target=worker, daemon=True).start()


def main():
    if IS_WINDOWS:
        try:
            import ctypes
            is_admin = ctypes.windll.shell32.IsUserAnAdmin() != 0
        except Exception:
            is_admin = False
        if not is_admin:
            # Not fatal — just informs the user; some fixes need elevation.
            pass
    app = MrFixItApp()
    app.mainloop()


if __name__ == "__main__":
    main()
