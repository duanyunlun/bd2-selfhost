@echo off
setlocal
chcp 65001 >nul
title 棕色尘埃2 单机版启动器
set "SRV=D:\BD2SelfHost\server"
set "GAME=D:\Neowiz\Browndust2\BrownDust2_10000002"

echo ============================================
echo   棕色尘埃2 单机版
echo ============================================
echo.

rem ---------- 1) 检查 hosts ----------
findstr /C:"mt.bd2.pmang.cloud" %SystemRoot%\System32\drivers\etc\hosts >nul 2>&1
if errorlevel 1 (
  echo [!] hosts 里缺少 bd2 域名映射。
  echo     需要把这三条加进 %SystemRoot%\System32\drivers\etc\hosts ^(需管理员^):
  echo         127.0.0.1  mt.bd2.pmang.cloud
  echo         127.0.0.1  api.bd2.pmang.cloud
  echo         127.0.0.1  dl.bd2.pmang.cloud
  echo.
  echo     或者右键以管理员运行: pwsh "%SRV%\tools\enable_hosts.ps1"
  echo.
  pause
  exit /b 1
)
echo [OK] hosts 映射存在

rem ---------- 2) 关系统代理 ----------
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings" /v ProxyEnable /t REG_DWORD /d 0 /f >nul
echo [OK] 已关闭系统代理（Hiddify 可开着，但代理开关必须关）

rem ---------- 3) 检查/启动服务器 ----------
powershell -NoProfile -Command "if (Get-NetTCPConnection -State Listen -LocalPort 443 -ErrorAction SilentlyContinue) { exit 0 } else { exit 1 }"
if errorlevel 1 (
  echo [..] 服务器未运行，正在启动...
  start "" /min cmd /c "cd /d "%SRV%" && python -u app.py --tls --port 443 > logs\stdout.log 2>&1"
  timeout /t 6 >nul
  powershell -NoProfile -Command "if (Get-NetTCPConnection -State Listen -LocalPort 443 -ErrorAction SilentlyContinue) { exit 0 } else { exit 1 }"
  if errorlevel 1 (
    echo [!] 服务器启动失败，请手动运行:
    echo     cd /d "%SRV%"
    echo     python -u app.py --tls --port 443
    pause
    exit /b 1
  )
)
echo [OK] 服务器已在 443 监听
echo     调试控制台: http://127.0.0.1:8899/admin
echo.

rem ---------- 4) 拉起游戏（必须用 explorer，避免 job object 让 CEF 崩） ----------
echo [..] 启动游戏...
start "" explorer.exe "%GAME%\BrownDust II.exe"
echo.
echo 已启动。进入游戏后：
echo   - 若弹「设置补丁路径」，点「确认」（存 D 盘）
echo   - 第一次会下载资源包（扇形进度条），之后就不再下载
echo.
echo 关闭游戏后，服务器仍在后台运行；不需要时可在任务管理器结束 python。
echo ============================================
timeout /t 5 >nul
