@echo off
REM Windows kompyuterda to'g'ridan-to'g'ri yig'ish (Python 3.11+ kerak):  desktop\build.bat
cd /d %~dp0
python -m pip install -r requirements.txt || goto :error
python -m PyInstaller --noconfirm --clean --onefile --windowed --name GoshtSklad --icon app.ico ^
  --paths ..\backend --add-data "..\frontend;frontend" ^
  --collect-all webview --collect-submodules uvicorn --collect-submodules app ^
  --hidden-import openpyxl --hidden-import sqlalchemy.dialects.sqlite ^
  --exclude-module psycopg --exclude-module tkinter main.py || goto :error
echo Tayyor: desktop\dist\GoshtSklad.exe
goto :eof
:error
echo Xatolik!
exit /b 1
