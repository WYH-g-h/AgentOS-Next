@echo off
chcp 65001 >nul
title AgentOS-Next 启动器

cd /d "%~dp0.."

echo =========================================
echo    🤖 正在启动 AgentOS-Next
echo =========================================

:: 1. 检查环境变量
if "%DEEPSEEK_API_KEY%"=="" (
    echo ❌ 错误: 未检测到 DEEPSEEK_API_KEY 环境变量。
    pause
    exit /b
)

:: 2. 检查 Docker 是否运行
docker info >nul 2>nul
if %errorlevel% neq 0 (
    echo ❌ 错误: Docker 未运行，请先启动 Docker Desktop。
    pause
    exit /b
)

:: 3. 清理旧容器（防止名字冲突报错）
docker rm -f agent-ui >nul 2>nul

:: 4. 启动新容器
echo 🚀 正在启动容器...
docker run -d -p 8501:8501 -v "%CD%/workspace:/app/workspace" -e DEEPSEEK_API_KEY="%DEEPSEEK_API_KEY%" --name agent-ui agent-os >nul

if %errorlevel% equ 0 (
    echo ✅ 启动成功！正在打开浏览器...
    timeout /t 2 >nul
    start http://localhost:8501
) else (
    echo ❌ 启动失败。
    pause
)