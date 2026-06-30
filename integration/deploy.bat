@echo off
REM ============================================================
REM  医院候诊时间预测系统 - Windows 一键部署脚本
REM  实验十六 进阶部分(1) — 可执行软件包
REM ============================================================
echo.
echo   +===========================================================+
echo   ^|  医院候诊时间预测系统 - 一键部署 (Windows)                  ^|
echo   +===========================================================+
echo.

REM 检查 Python
where python >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python not found! Please install Python 3.9+
    pause
    exit /b 1
)

echo [1/5] Detecting Python...
python --version

REM 创建虚拟环境（可选）
if not exist "venv" (
    echo [2/5] Creating virtual environment...
    python -m venv venv
)
call venv\Scripts\activate.bat

REM 安装依赖
echo [3/5] Installing dependencies...
pip install -r requirements.txt -q

REM 检查数据
echo [4/5] Checking data and model...
if not exist "data\hospital_data.db" (
    echo    Generating data + training model...
    python run.py --train-only
) else (
    echo    Data and model already exist.
)

REM 启动服务
echo [5/5] Starting server...
echo.
echo   +===========================================================+
echo   ^|  Server starting at http://localhost:5000                  ^|
echo   ^|  Dashboard at integration/dashboard.html                   ^|
echo   ^|  Press Ctrl+C to stop                                      ^|
echo   +===========================================================+
echo.
python run.py --serve-only

pause
