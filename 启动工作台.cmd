@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "PY="
where python >nul 2>nul && set "PY=python"
if not defined PY where python3 >nul 2>nul && set "PY=python3"
if not defined PY where py >nul 2>nul && set "PY=py -3"
if not defined PY if exist "G:\python3128\python.exe" set "PY=G:\python3128\python.exe"
if not defined PY if exist "%USERPROFILE%\.local\bin\python3.10.exe" set "PY=%USERPROFILE%\.local\bin\python3.10.exe"
if not defined PY if exist "%USERPROFILE%\.local\bin\python3.9.exe" set "PY=%USERPROFILE%\.local\bin\python3.9.exe"

if not defined PY (
  echo [错误] 未找到 Python 3.10+。请先安装 Python 并勾选 Add Python to PATH。
  pause
  exit /b 1
)

echo 正在启动交通求职工作台（Transpo Job Desk）...
echo 如需体验示例数据，可先运行： %PY% -m transpo_desk demo
%PY% -m transpo_desk serve --port 5188 --open-browser
pause
