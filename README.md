# Mr. FixIt 🙂

![Mr. FixIt](hero_graphic.png)

A friendly Windows diagnostic & repair utility. Scans your PC for common
problems — low disk space, bloated temp folders, network/DNS issues,
excessive startup programs, pending reboots — and offers one-click fixes.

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
