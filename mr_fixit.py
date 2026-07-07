"""
Mr. FixIt - Windows Diagnostic & Repair Utility
------------------------------------------------
A single-file Python/Tkinter GUI app that scans a Windows PC for common
problems and offers one-click (or one-click-for-everything) fixes.

Checks include:
  * Storage       - low disk space, bloated temp folders
  * Memory        - high RAM pressure
  * Audio         - Windows Audio service + broken/missing sound devices
  * Video         - display adapter / GPU driver problems
  * Network       - internet connectivity + DNS resolution
  * Devices       - print spooler queue, Windows time-sync service
  * Startup/Boot  - too many startup apps, pending reboots
  * Integrity     - System File Checker (SFC) repair

Run with:  python mr_fixit.py

Many fixes (restarting Windows services, SFC, spooler repair) need
Administrator rights. If you aren't elevated, click "Run as Admin" in the
app to relaunch with the privileges those repairs require.

Requires: Python 3.8+ on Windows. Uses only the standard library.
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
APP_VERSION = "1.1"
IS_WINDOWS = platform.system() == "Windows"

# Hide the console windows that child processes would otherwise flash on a
# --windowed (no-console) PyInstaller build.
CREATE_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0

# When frozen by PyInstaller (--onefile), bundled data files are unpacked
# to a temp dir exposed as sys._MEIPASS; otherwise use the script's folder.
BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
ICON_ICO = os.path.join(BASE_DIR, "icon.ico")
ICON_PNG = os.path.join(BASE_DIR, "icon_256.png")


# ---------------------------------------------------------------------------
# Low-level helpers for talking to Windows safely and quietly
# ---------------------------------------------------------------------------

def _run(cmd, timeout=30):
    """Run a command with no visible console window.

    Returns the CompletedProcess, or None if the command couldn't run.
    """
    try:
        kwargs = dict(capture_output=True, text=True, timeout=timeout)
        if IS_WINDOWS:
            kwargs["creationflags"] = CREATE_NO_WINDOW
        return subprocess.run(cmd, **kwargs)
    except Exception:
        return None


def _launch(cmd):
    """Fire-and-forget launch of a GUI tool. Returns True on success."""
    try:
        kwargs = {}
        if IS_WINDOWS:
            kwargs["creationflags"] = CREATE_NO_WINDOW
        subprocess.Popen(cmd, **kwargs)
        return True
    except Exception:
        return False


def _start(target):
    """Open a document/URI/console tool via the shell (e.g. ms-settings:,
    .msc consoles, taskmgr). Returns True on success."""
    return _launch(["cmd", "/c", "start", "", target])


def _ps(script, timeout=20):
    """Run a PowerShell one-liner and return its stdout (or None)."""
    r = _run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        timeout=timeout,
    )
    return r.stdout if r is not None else None


def _service_state(name):
    """Return 'running', 'stopped', 'missing', or 'unknown' for a service."""
    r = _run(["sc", "query", name], timeout=10)
    if r is None:
        return "unknown"
    out = (r.stdout or "").upper()
    if "RUNNING" in out:
        return "running"
    if "STOPPED" in out:
        return "stopped"
    if r.returncode != 0 or "DOES NOT EXIST" in out or "FAILED" in out:
        return "missing"
    return "unknown"


def _restart_service(name, log):
    log(f"Restarting the {name} service...")
    _run(["net", "stop", name], timeout=40)
    _run(["net", "start", name], timeout=40)
    if _service_state(name) == "running":
        log(f"  {name} is running.")
    else:
        log(f"  Could not restart {name} (Administrator rights may be required).")


def _start_service(name, log):
    _run(["net", "start", name], timeout=40)
    if _service_state(name) == "running":
        log(f"  {name} service is running.")
    else:
        log(f"  Could not start {name} (Administrator rights may be required).")


def _launch_troubleshooter(tsid, log):
    # The classic MSDT troubleshooters were removed in recent Windows builds,
    # so treat their absence as non-fatal.
    if _launch(["msdt.exe", "-id", tsid]):
        log(f"  Opened the {tsid} troubleshooter.")
    else:
        log("  (Built-in troubleshooter isn't available on this Windows version.)")


def _bad_devices(ps_output):
    """Parse 'Name|ConfigManagerErrorCode' lines; return [(name, code), ...]
    for any device with a non-zero error code (0/blank == healthy)."""
    bad = []
    for line in (ps_output or "").splitlines():
        line = line.strip()
        if not line or "|" not in line:
            continue
        name, _, code = line.rpartition("|")
        code = code.strip()
        if code and code != "0":
            bad.append((name.strip(), code))
    return bad


def is_admin():
    if not IS_WINDOWS:
        return True
    try:
        import ctypes
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


def relaunch_as_admin():
    """Relaunch this app elevated via the UAC 'runas' verb. Returns True if
    the elevated process was started (this instance should then exit)."""
    if not IS_WINDOWS:
        return False
    try:
        import ctypes
        if getattr(sys, "frozen", False):
            exe = sys.executable
            args = " ".join(f'"{a}"' for a in sys.argv[1:])
        else:
            exe = sys.executable
            script = os.path.abspath(sys.argv[0])
            args = " ".join([f'"{script}"'] + [f'"{a}"' for a in sys.argv[1:]])
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, args, None, 1)
        return rc > 32
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Diagnostic checks
# Each check returns a tuple: (status, message, fix_callable_or_None)
# status is one of: "ok", "info", "warn", "error"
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


def check_memory():
    if not IS_WINDOWS:
        return ("ok", "Memory check is only available on Windows.", None)
    try:
        import ctypes

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
        load = stat.dwMemoryLoad
        total_gb = stat.ullTotalPhys / (1024 ** 3)
        avail_gb = stat.ullAvailPhys / (1024 ** 3)
        msg = f"{avail_gb:.1f} GB free of {total_gb:.1f} GB RAM ({load}% in use)"
        if load >= 90:
            return ("warn", f"High memory usage: {msg}", fix_open_task_manager)
        return ("ok", f"Memory healthy: {msg}", None)
    except Exception as e:
        return ("ok", f"Could not check memory: {e}", None)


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


def check_audio():
    if not IS_WINDOWS:
        return ("ok", "Audio device check is only available on Windows.", None)
    if _service_state("Audiosrv") == "stopped":
        return ("error", "Windows Audio service is stopped — you have no sound.", fix_audio)
    out = _ps(
        "Get-CimInstance Win32_SoundDevice | "
        "ForEach-Object { \"$($_.Name)|$($_.ConfigManagerErrorCode)\" }"
    )
    if out is None:
        return ("ok", "Windows Audio service is running.", None)
    devices = [l for l in out.splitlines() if l.strip()]
    if not devices:
        return ("warn", "No audio output devices detected.", fix_audio)
    bad = _bad_devices(out)
    if bad:
        names = ", ".join(n for n, _ in bad)
        return ("warn", f"Audio device problem: {names} isn't working properly.", fix_audio)
    return ("ok", f"Audio is working ({len(devices)} device(s) OK).", None)


def check_display():
    if not IS_WINDOWS:
        return ("ok", "Display/graphics check is only available on Windows.", None)
    out = _ps(
        "Get-CimInstance Win32_VideoController | "
        "ForEach-Object { \"$($_.Name)|$($_.ConfigManagerErrorCode)\" }"
    )
    if out is None:
        return ("ok", "Could not query display adapters (skipped).", None)
    devices = [l for l in out.splitlines() if l.strip()]
    if not devices:
        return ("warn", "No display adapter detected.", fix_display)
    bad = _bad_devices(out)
    if bad:
        names = ", ".join(f"{n} (code {c})" for n, c in bad)
        return ("warn", f"Graphics adapter problem: {names}. Driver may need attention.", fix_display)
    return ("ok", f"Display adapter(s) healthy ({len(devices)} found).", None)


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


def check_print_spooler():
    if not IS_WINDOWS:
        return ("ok", "Print spooler check is only available on Windows.", None)
    state = _service_state("Spooler")
    if state == "stopped":
        return ("warn", "Print Spooler service is stopped — printing won't work.", fix_print_spooler)
    jobs = 0
    spool = r"C:\Windows\System32\spool\PRINTERS"
    try:
        if os.path.isdir(spool):
            jobs = len([f for f in os.listdir(spool)
                        if f.lower().endswith((".spl", ".shd"))])
    except Exception:
        pass  # usually a permissions issue; treat as no visible jobs
    if jobs > 4:
        return ("warn", f"{jobs} print jobs appear stuck in the queue.", fix_print_spooler)
    return ("ok", "Print spooler is running normally.", None)


def check_time_sync():
    if not IS_WINDOWS:
        return ("ok", "Time-sync check is only available on Windows.", None)
    if _service_state("W32Time") == "stopped":
        return ("warn",
                "Windows Time service is stopped — your clock may drift, "
                "causing login or certificate errors.", fix_time_sync)
    return ("ok", "Windows Time service is running.", None)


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
            return ("warn", f"{count} programs are set to launch at startup — this can slow boot time.", fix_startup_apps)
        return ("ok", f"{count} startup programs — a normal amount.", None)
    except Exception as e:
        return ("warn", f"Could not read startup items: {e}", None)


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


def check_system_integrity():
    if not IS_WINDOWS:
        return ("ok", "System file check is only available on Windows.", None)
    return ("info",
            "System File Checker (SFC) can scan for and repair corrupted "
            "Windows files. Click Fix to run it (takes several minutes).",
            fix_sfc)


CHECKS = [
    ("System Performance & Storage", [check_disk_space, check_memory, check_temp_files]),
    ("Audio & Video", [check_audio, check_display]),
    ("Network & Connectivity", [check_network, check_dns]),
    ("Devices & Services", [check_print_spooler, check_time_sync]),
    ("Startup & Boot", [check_startup_items, check_pending_reboot]),
    ("System File Integrity", [check_system_integrity]),
]


# ---------------------------------------------------------------------------
# Fix actions (best-effort, safe, non-destructive by default)
# Each takes a `log(msg)` callback used to stream progress to the UI.
# ---------------------------------------------------------------------------

def fix_disk_cleanup(log):
    if IS_WINDOWS:
        log("Launching Windows Disk Cleanup (cleanmgr)...")
        if _start("cleanmgr"):
            log("Disk Cleanup opened. Follow the prompts to reclaim space.")
        else:
            log("Could not launch Disk Cleanup.")
    else:
        log("Disk Cleanup is a Windows-only tool. On this OS, review large folders manually.")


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


def fix_open_task_manager(log):
    if not IS_WINDOWS:
        log("Task Manager is Windows-only.")
        return
    log("Opening Task Manager — sort by Memory to see what's using the most RAM, "
        "then End Task on anything you don't need.")
    _start("taskmgr")


def fix_audio(log):
    if not IS_WINDOWS:
        log("Audio fixes are Windows-only.")
        return
    if not is_admin():
        log("Note: restarting the audio service needs Administrator rights — "
            "use 'Run as Admin' if this step fails.")
    _restart_service("Audiosrv", log)
    _restart_service("AudioEndpointBuilder", log)
    log("Opening Sound settings so you can confirm the correct output device...")
    _launch(["explorer.exe", "ms-settings:sound"])
    _launch_troubleshooter("AudioPlaybackDiagnostic", log)
    log("If sound is still missing, check the volume mixer and your speaker/HDMI cable.")


def fix_display(log):
    if not IS_WINDOWS:
        log("Display fixes are Windows-only.")
        return
    log("Tip: press Win+Ctrl+Shift+B to instantly restart the graphics driver.")
    log("Opening Device Manager — expand 'Display adapters' to update or "
        "re-enable your GPU driver...")
    _start("devmgmt.msc")
    _launch(["explorer.exe", "ms-settings:display"])
    _launch_troubleshooter("VideoPlaybackTroubleshooter", log)
    log("For persistent issues, install the latest driver from your GPU maker "
        "(Intel, NVIDIA, or AMD).")


def fix_network_reset(log):
    if IS_WINDOWS:
        log("Resetting network adapters (ipconfig /release, /renew, /flushdns)...")
        _run(["ipconfig", "/release"], timeout=30)
        _run(["ipconfig", "/renew"], timeout=60)
        _run(["ipconfig", "/flushdns"], timeout=30)
        log("Network reset commands completed. Try reconnecting now.")
    else:
        log("Automatic network reset is only implemented for Windows in this build.")


def fix_flush_dns(log):
    if IS_WINDOWS:
        log("Flushing DNS cache...")
        _run(["ipconfig", "/flushdns"], timeout=30)
        log("DNS cache flushed.")
    else:
        log("DNS flush is only implemented for Windows in this build.")


def fix_print_spooler(log):
    if not IS_WINDOWS:
        log("Print spooler fixes are Windows-only.")
        return
    log("Stopping the Print Spooler and clearing the stuck print queue...")
    _run(["net", "stop", "Spooler"], timeout=40)
    spool = r"C:\Windows\System32\spool\PRINTERS"
    removed = 0
    try:
        for f in os.listdir(spool):
            try:
                os.remove(os.path.join(spool, f))
                removed += 1
            except OSError:
                pass
    except Exception as e:
        log(f"  Could not access the spool folder: {e} (Administrator rights needed).")
    _run(["net", "start", "Spooler"], timeout=40)
    if _service_state("Spooler") == "running":
        log(f"Cleared {removed} queued job file(s). Print Spooler restarted.")
    else:
        log("Could not restart the spooler (try 'Run as Admin').")


def fix_time_sync(log):
    if not IS_WINDOWS:
        log("Time-sync fixes are Windows-only.")
        return
    _start_service("W32Time", log)
    log("Resyncing the system clock with internet time...")
    r = _run(["w32tm", "/resync"], timeout=30)
    if r is not None and r.returncode == 0:
        log("Clock resynced successfully.")
    else:
        log("Resync finished (may need Administrator rights or an internet connection).")


def fix_startup_apps(log):
    if not IS_WINDOWS:
        log("Startup management is Windows-only.")
        return
    log("Opening the Startup apps manager — toggle off anything you don't need "
        "at boot to speed up start-up.")
    if not _launch(["taskmgr", "/0", "/startup"]):
        _launch(["explorer.exe", "ms-settings:startupapps"])


def fix_sfc(log):
    if not IS_WINDOWS:
        log("System File Checker is Windows-only.")
        return
    if not is_admin():
        log("System File Checker needs Administrator rights. Click 'Run as Admin' "
            "in Mr. FixIt, then run this fix again.")
        return
    log("Running 'sfc /scannow'. This scans and repairs Windows system files and "
        "can take 5-15 minutes. Please wait...")
    r = _run(["sfc", "/scannow"], timeout=1800)
    if r is None:
        log("Could not start System File Checker.")
        return
    # SFC emits UTF-16; stray NUL bytes survive the locale decode, so strip them.
    out = ((r.stdout or "") + (r.stderr or "")).replace("\x00", "").lower()
    if "did not find any integrity violations" in out:
        log("No problems found — your system files are healthy.")
    elif "successfully repaired" in out:
        log("Corrupted files were found and repaired. A restart is recommended.")
    elif "unable to fix" in out or "could not perform" in out:
        log("Some issues couldn't be repaired automatically. Try "
            "'DISM /Online /Cleanup-Image /RestoreHealth' from an admin prompt.")
    else:
        log("System File Checker finished.")


# ---------------------------------------------------------------------------
# GUI
# ---------------------------------------------------------------------------

STATUS_COLORS = {"ok": "#2e9e4a", "info": "#4a7de0", "warn": "#d98c1f", "error": "#d94a3d"}
STATUS_ICON = {"ok": "✓", "info": "ℹ", "warn": "⚠", "error": "✖"}
# Statuses that "Fix All Issues" will act on automatically.
AUTOFIX_STATUSES = ("warn", "error")


class MrFixItApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{APP_NAME} — Windows Diagnostic & Repair")
        self.geometry("760x600")
        self.minsize(620, 480)
        self.configure(bg="#f4f6fb")
        self.pending_fixes = []
        self._set_icon()
        self._build_ui()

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

        btns = tk.Frame(header, bg="#4a7de0")
        btns.pack(side="right", padx=16)

        def hbtn(text, cmd, primary=True, state="normal"):
            return tk.Button(
                btns, text=text, command=cmd,
                bg=("white" if primary else "#3a63b3"),
                fg=("#4a7de0" if primary else "white"),
                font=("Segoe UI", 10, "bold"), relief="flat",
                padx=14, pady=6, cursor="hand2", state=state,
            )

        self.scan_btn = hbtn("Run Full Scan", self.run_scan_threaded)
        self.scan_btn.pack(side="left", padx=4)
        self.fixall_btn = hbtn("Fix All Issues", self.run_fix_all, primary=False, state="disabled")
        self.fixall_btn.pack(side="left", padx=4)
        if IS_WINDOWS and not is_admin():
            self.admin_btn = hbtn("Run as Admin", self._elevate, primary=False)
            self.admin_btn.pack(side="left", padx=4)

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
            self, text="Ready. Click “Run Full Scan” to check your PC.",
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
        self.fixall_btn.config(state="disabled")
        self.status_label.config(text="Scanning your system...")
        self.pending_fixes = []
        for frame in self.section_widgets:
            for child in frame.winfo_children():
                child.destroy()
        threading.Thread(target=self._run_scan, daemon=True).start()

    def _run_scan(self):
        issues = 0
        for (section_name, checks), frame in zip(CHECKS, self.section_widgets):
            for check_fn in checks:
                try:
                    status, message, fix_fn = check_fn()
                except Exception as e:
                    status, message, fix_fn = ("warn", f"{check_fn.__name__} failed: {e}", None)
                if status in AUTOFIX_STATUSES:
                    issues += 1
                    if fix_fn:
                        self.pending_fixes.append((message, fix_fn))
                self.after(0, self._add_result_row, frame, status, message, fix_fn)
        self.after(0, self._scan_complete, issues, len(self.pending_fixes))

    def _add_result_row(self, frame, status, message, fix_fn):
        row = tk.Frame(frame, bg="#ffffff")
        row.pack(fill="x", pady=3)
        color = STATUS_COLORS.get(status, "#333")
        icon = STATUS_ICON.get(status, "•")
        tk.Label(row, text=icon, fg=color, bg="#ffffff", font=("Segoe UI", 11, "bold")).pack(side="left", padx=(0, 8))
        tk.Label(row, text=message, bg="#ffffff", fg="#333", font=("Segoe UI", 10), anchor="w", justify="left", wraplength=470).pack(side="left", fill="x", expand=True)
        if fix_fn:
            btn = tk.Button(
                row, text="Fix", bg="#4a7de0", fg="white", relief="flat",
                font=("Segoe UI", 9, "bold"), padx=10, cursor="hand2",
                command=lambda f=fix_fn: self.run_fix(f)
            )
            btn.pack(side="right")

    def _scan_complete(self, issues=0, fixable=0):
        self.scan_btn.config(state="normal", text="Run Full Scan")
        if issues == 0:
            self.status_label.config(text="Scan complete — no problems found. 🎉")
        else:
            auto = f", {fixable} auto-fixable" if fixable else ""
            self.status_label.config(text=f"Scan complete — {issues} issue(s) found{auto}.")
        self.fixall_btn.config(state=("normal" if fixable else "disabled"))

    # ---- fix execution ----------------------------------------------------

    def _open_log_window(self, title):
        win = tk.Toplevel(self)
        win.title(title)
        win.geometry("580x360")
        win.configure(bg="#ffffff")
        text = tk.Text(win, wrap="word", bg="#111", fg="#8f8",
                       font=("Consolas", 9), insertbackground="#8f8")
        text.pack(fill="both", expand=True, padx=10, pady=10)

        def log(msg):
            # Marshal back onto the Tk main thread; fixes run on a worker.
            def append():
                text.insert("end", str(msg) + "\n")
                text.see("end")
            self.after(0, append)

        return win, log

    def run_fix(self, fix_fn):
        _win, log = self._open_log_window("Applying fix...")

        def worker():
            try:
                fix_fn(log)
                log("\nDone. You may want to re-run the scan.")
            except Exception as e:
                log(f"\nFix failed: {e}")

        threading.Thread(target=worker, daemon=True).start()

    def run_fix_all(self):
        fixes = list(self.pending_fixes)
        if not fixes:
            return
        if not messagebox.askyesno(
            "Fix All Issues",
            f"Mr. FixIt will attempt to automatically fix {len(fixes)} issue(s).\n\n"
            "Some fixes may open a Windows tool or require Administrator rights. "
            "Continue?",
        ):
            return
        _win, log = self._open_log_window("Fixing all issues...")

        def worker():
            for i, (message, fix_fn) in enumerate(fixes, 1):
                log(f"\n[{i}/{len(fixes)}] {message}")
                log("-" * 52)
                try:
                    fix_fn(log)
                except Exception as e:
                    log(f"  Fix failed: {e}")
            log("\nAll fixes attempted. Re-run the scan to confirm they worked.")

        threading.Thread(target=worker, daemon=True).start()

    def _elevate(self):
        if relaunch_as_admin():
            self.destroy()
        else:
            messagebox.showinfo(
                "Run as Administrator",
                "Couldn't relaunch with Administrator rights. Right-click Mr. FixIt "
                "and choose 'Run as administrator' instead.",
            )


def main():
    app = MrFixItApp()
    app.mainloop()


if __name__ == "__main__":
    main()
