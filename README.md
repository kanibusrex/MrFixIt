# Mr. FixIt 🙂

![Mr. FixIt](hero_graphic.png)

A friendly Windows diagnostic & repair utility. Scans your PC for common
problems and offers one-click fixes — or fixes everything at once.

## What it checks (and fixes)

| Area | Detects | Auto-fix |
|------|---------|----------|
| **Storage** | Low disk space, bloated temp folder | Disk Cleanup, clear temp files |
| **Memory** | High RAM pressure | Opens Task Manager to end heavy apps |
| **Audio** | Stopped audio service, broken/missing sound device | Restarts Windows Audio, opens Sound settings + troubleshooter |
| **Video** | Display adapter / GPU driver errors | Opens Device Manager, display settings + troubleshooter |
| **Network** | No internet, DNS resolution failure | Release/renew IP, flush DNS |
| **Devices** | Stuck print queue, stopped time-sync service | Restart spooler & clear queue, restart & resync clock |
| **Startup/Boot** | Too many startup apps, pending reboot | Opens Startup manager |
| **Integrity** | Corrupted Windows system files | Runs `sfc /scannow` |

Click **Fix All Issues** after a scan to automatically apply every available
repair in one pass. Repairs that touch Windows services (audio, spooler,
time, SFC) need Administrator rights — click **Run as Admin** to relaunch
elevated when prompted.

## Download

Grab **MrFixIt.exe** from the latest run on the
[Actions tab](../../actions) (under *Artifacts*). No Python required.

> First run may show a Windows SmartScreen warning because the exe is
> unsigned. Click **More info → Run anyway**.

## Run from source

Requires Python 3.8+ on Windows (standard library only):

```
python mr_fixit.py
```

## Build the exe yourself

On Windows: run `build.bat`, or manually:

```
pip install pyinstaller
pyinstaller --onefile --windowed --name MrFixIt --icon icon.ico --add-data "icon.ico;." --add-data "icon_256.png;." mr_fixit.py
```

The exe is also built automatically by GitHub Actions on every push to
`main` (see `.github/workflows/build.yml`).
