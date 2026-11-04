# Run from the project root in PowerShell AS ADMINISTRATOR:
#   powershell -ExecutionPolicy Bypass -File .\deploy\windows\install.ps1 -Port 8000
# Serves the web app and the API from ONE process. For HTTPS put IIS/Nginx in front (see deploy\HOSTING.md) or pass -CertFile/-KeyFile.
param(
    [int]$Port = 8000,
    [string]$CertFile = "",
    [string]$KeyFile = "",
    [int]$DailyAiCalls = 300,
    [string]$Cors = "*"
)
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
Set-Location "$root\backend"
if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\pip install -r requirements.txt
Set-Location "$root\frontend"; npm install; npm run build
Set-Location "$root\backend"

$ssl = ""
if ($CertFile -and $KeyFile) { $ssl = "--ssl-certfile `"$CertFile`" --ssl-keyfile `"$KeyFile`"" }
$cmd = @"
`$env:DEVTREE_FRONTEND_DIR = '$root\frontend\dist'
`$env:DEVTREE_CORS_ORIGINS = '$Cors'
`$env:LLM_DAILY_CALL_CAP = '$DailyAiCalls'
Set-Location '$root\backend'
.\.venv\Scripts\uvicorn app.main:app --host 0.0.0.0 --port $Port --workers 1 --proxy-headers $ssl
"@
Set-Content -Path "$root\deploy\windows\run-devtree.ps1" -Value $cmd

New-NetFirewallRule -DisplayName "Devtree $Port" -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port -ErrorAction SilentlyContinue | Out-Null
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$root\deploy\windows\run-devtree.ps1`""
$trigger = New-ScheduledTaskTrigger -AtStartup
Register-ScheduledTask -TaskName "Devtree" -Action $action -Trigger $trigger -User "SYSTEM" -RunLevel Highest -Force | Out-Null
Start-ScheduledTask -TaskName "Devtree"
Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } | Select-Object IPAddress
Write-Host "Open http://<server-ip>:$Port/ from another PC. Ask IT for a DNS A record to this IP."
