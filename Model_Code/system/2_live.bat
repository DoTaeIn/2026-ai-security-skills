@echo off
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
if not exist "src\live_server.py" goto unzip
for %%v in (3.13 3.12 3.11 3.10) do (
  py -%%v -c "0" >nul 2>nul && (
    py -%%v start_live.py %*
    goto end
  )
)
python -c "0" >nul 2>nul && (
  python start_live.py %*
  goto end
)
echo Python 3.13이 필요합니다. https://www.python.org/downloads/ 에서 설치한 뒤 다시 실행하세요.
goto end
:unzip
echo 압축을 먼저 푼 뒤 실행하세요.
:end
pause
