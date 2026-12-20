@echo off
cd /d "%~dp0"
python -m pip install --upgrade pyside6 pyinstaller
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name "WuWa Patcher" ^
  --icon "assets\wuwa_patcher.ico" ^
  --add-data "assets;assets" ^
  wuwa_patcher.py
echo.
echo Done: dist\WuWa Patcher.exe
pause
