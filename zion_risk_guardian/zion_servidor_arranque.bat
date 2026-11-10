@echo off
title ZION Servidor
cd /d "G:\SAION\ZION-TRADING-INTELLIGENCE\zion_risk_guardian"
netstat -ano | findstr ":8080 .*LISTENING" >nul
if %errorlevel%==0 (
  echo [INFO] Ya hay un servidor ZION activo en el puerto 8080.
  exit /b 0
)
start "ZION Servidor" /min "C:\Python315\python.exe" "G:\SAION\ZION-TRADING-INTELLIGENCE\zion_risk_guardian\zion_servidor.py"
