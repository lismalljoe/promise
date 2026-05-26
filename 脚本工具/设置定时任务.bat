@echo off
chcp 65001 >nul
echo ========================================
echo   Promise 机构 · 定时任务安装
echo ========================================
echo.
echo 此脚本将创建两个 Windows 定时任务：
echo   1. 每个交易日 9:00  — 发送盘前投资建议
echo   2. 每个交易日 15:30 — 发送收盘日报
echo.
echo 需要以管理员身份运行！
echo.
echo ⚠️ 重要：请先在环境变量中设置 163 邮箱授权码
echo    set MAIL_AUTH_CODE=你的授权码
echo    获取: mail.163.com → 设置 → SMTP → 开启→ 获取授权码
echo.

setlocal

:: 检查管理员权限
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo [错误] 请以管理员身份运行此脚本！
    echo 右键 → 以管理员身份运行
    pause
    exit /b 1
)

:: 创建盘前建议任务 (Mon-Fri 9:00)
schtasks /Create /SC WEEKLY /D MON,TUE,WED,THU,FRI ^
    /TN "Promise_PreMarket" ^
    /TR "python C:\Users\Administrator\Desktop\A股投资\邮件推送.py morning" ^
    /ST 09:00 /F

if %errorlevel% equ 0 (
    echo ✅ 盘前建议任务已创建 (周一至周五 9:00)
) else (
    echo ❌ 盘前任务创建失败
)

:: 创建收盘日报任务 (Mon-Fri 15:30)
schtasks /Create /SC WEEKLY /D MON,TUE,WED,THU,FRI ^
    /TN "Promise_ClosingReport" ^
    /TR "python C:\Users\Administrator\Desktop\A股投资\邮件推送.py afternoon" ^
    /ST 15:30 /F

if %errorlevel% equ 0 (
    echo ✅ 收盘日报任务已创建 (周一至周五 15:30)
) else (
    echo ❌ 收盘日报任务创建失败
)

echo.
echo ========================================
echo   安装完成！使用以下命令查看任务:
echo   schtasks /QUERY /TN Promise_PreMarket
echo   schtasks /QUERY /TN Promise_ClosingReport
echo ========================================
pause
