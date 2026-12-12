@echo off
cd /d "%~dp0.."
chcp 65001 >nul
title AgentOS-Next 启动器
echo =========================================
echo    🤖 AgentOS-Next 微内核版 启动向导
echo =========================================
echo.

:: 1. 检查 Python 环境
python --version >nul 2>nul
if %errorlevel% neq 0 (
    echo ❌ 未检测到 Python 环境，请先前往 python.org 安装 Python 3.12+
    echo 安装时记得勾选 "Add Python to PATH"
    pause
    exit /b
)

:: 2. 创建虚拟环境
if not exist ".venv" (
    echo 📦 [1/3] 首次运行，正在创建独立的虚拟环境...
    python -m venv .venv
)

:: 3. 激活并安装依赖
call .venv\Scripts\activate
echo 📦 [2/3] 正在检查并安装核心依赖（国内镜像加速）...
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

:: 4. 配置环境变量提示
if "%DEEPSEEK_API_KEY%"=="" (
    echo.
    echo ⚠️ 警告: 未检测到 DEEPSEEK_API_KEY 环境变量。
    echo 如果你使用云端模型，请先在系统环境变量中配置该 Key。
    echo.
)

:: 5. 启动应用
echo 🚀 [3/3] 环境准备完毕，正在启动 Streamlit 界面...
echo 请稍候，浏览器将自动打开 http://localhost:8501
echo.
streamlit run app.py
pause