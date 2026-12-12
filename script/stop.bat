@echo off
cd /d "%~dp0.."
chcp 65001 >nul
title AgentOS-Next 停止器

echo =========================================
echo    🛑 正在停止 AgentOS-Next
echo =========================================

:: 检查 Docker 是否运行
docker info >nul 2>nul
if %errorlevel% neq 0 (
    echo ❌ Docker 未运行，无需停止。
    pause
    exit /b
)

:: 停止并删除 UI 容器
docker stop agent-ui >nul 2>nul
docker rm agent-ui >nul 2>nul
echo ✅ UI 容器已关闭。

:: 如果你也跑了 API 容器，把下面两行取消注释
:: docker stop agent-api >nul 2>nul
:: docker rm agent-api >nul 2>nul
:: echo ✅ API 容器已关闭。

echo.
echo 所有容器已清理完毕，Docker 资源已释放。
timeout /t 2 >nul
exit