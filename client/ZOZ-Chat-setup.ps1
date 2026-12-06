﻿# PVR: установка «ЗОЗ Чат» на компьютер (своя сборка ЗОЗ Чат 1.x)
# Запуск: «ЗОЗ Чат — установка.cmd» (сам скачивает и вызывает этот скрипт) под учёткой сотрудника.
# Права администратора нужны только на шаге доверия к сертификату сервера — Windows спросит подтверждение.
$ErrorActionPreference = 'Stop'
$srv = 'http://172.168.10.251/dist'
$dir = Join-Path $env:APPDATA 'ZOZChat'
New-Item -ItemType Directory -Force -Path $dir | Out-Null

function Get-File($name) {
    $out = Join-Path $dir $name
    Invoke-WebRequest -UseBasicParsing -Uri "$srv/$name" -OutFile $out
    return $out
}

Write-Host '1/3 Сертификат сервера чата...'
$ca = Get-File 'zoz-chat-ca.crt'
$thumb = (New-Object System.Security.Cryptography.X509Certificates.X509Certificate2 $ca).Thumbprint
if (-not (Get-ChildItem Cert:\LocalMachine\Root | Where-Object Thumbprint -eq $thumb)) {
    Start-Process certutil.exe -ArgumentList "-addstore Root `"$ca`"" -Verb RunAs -Wait -WindowStyle Hidden
}

Write-Host '2/3 Вход без пароля (сайт чата — в «Местную интрасеть»)...'
foreach ($d in @(@('zoz.pvrit.ru','chat'), @('zoz.local','chat'))) {
    $k = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings\ZoneMap\Domains\$($d[0])\$($d[1])"
    New-Item -Path $k -Force | Out-Null
    Set-ItemProperty -Path $k -Name 'https' -Value 1 -Type DWord
}

Write-Host '3/3 Установка программы (около минуты)...'
$setup = Get-File 'ZOZChat-Setup.exe'
Start-Process $setup -ArgumentList '--silent' -Wait

# пробная версия на основе Element больше не нужна: убрать её ярлыки и автозапуск
Remove-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'ZOZChat' -ErrorAction SilentlyContinue
foreach ($p in @([Environment]::GetFolderPath('Desktop'), (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'))) {
    $l = Join-Path $p 'ЗОЗ Чат.lnk'
    if ((Test-Path $l) -and ((New-Object -ComObject WScript.Shell).CreateShortcut($l).TargetPath -like '*element-desktop*')) { Remove-Item $l }
}
$old = Join-Path $env:LOCALAPPDATA 'element-desktop\Update.exe'
if (Test-Path $old) { Start-Process $old -ArgumentList '--uninstall' -Wait -ErrorAction SilentlyContinue }

# автозапуск вместе с Windows, свернуто в трей
$upd = Join-Path $env:LOCALAPPDATA 'zoz-chat\Update.exe'
Set-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'ZOZChat' `
    -Value "`"$upd`" --processStart `"ZOZChat.exe`" --process-start-args `"--hidden`""

Write-Host ''
Write-Host 'Готово. В ЗОЗ Чате нажмите «Войти по учётке Windows» — без пароля.'
Write-Host 'Если браузер спросит, открыть ли «ЗОЗ Чат», — отметьте «Всегда разрешать» и нажмите «Открыть».'
