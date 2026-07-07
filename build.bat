@echo off
REM ============================================================
REM  Mr. FixIt - one-click Windows build script
REM  Run this on a Windows PC with Python 3.8+ installed.
REM  It produces dist\MrFixIt.exe (single-file, no console window)
REM ============================================================

echo Installing PyInstaller...
pip install --upgrade pyinstaller

echo Building MrFixIt.exe...
pyinstaller --onefile --windowed --name MrFixIt --icon icon.ico ^
  --add-data "icon.ico;." ^
  --add-data "icon_256.png;." ^
  mr_fixit.py

echo.
echo Done! Your executable is at: dist\MrFixIt.exe
pause
