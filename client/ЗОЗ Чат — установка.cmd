@echo off
chcp 65001 >nul
title ЗОЗ Чат — установка
echo Установка ЗОЗ Чат...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$f=Join-Path $env:TEMP 'zozchat-setup.ps1'; Invoke-WebRequest -UseBasicParsing http://172.168.10.251/dist/ZOZ-Chat-setup.ps1 -OutFile $f; & $f"
pause
