# Installs the LED sign daemon as a Windows service using NSSM (https://nssm.cc).
# Run from an elevated PowerShell:  .\install-windows.ps1
# Requires nssm.exe on PATH (e.g. `winget install nssm` or `choco install nssm`).

param(
    [string]$ServiceName = "ledsignd",
    [string]$Python = (Get-Command python).Source
)

$daemonDir = Split-Path -Parent $PSScriptRoot
$script = Join-Path $daemonDir "ledsignd.py"

nssm install $ServiceName $Python "`"$script`""
nssm set $ServiceName AppDirectory $daemonDir
nssm set $ServiceName DisplayName "LED Sign daemon"
nssm set $ServiceName Start SERVICE_AUTO_START
nssm set $ServiceName AppStdout (Join-Path $daemonDir "ledsignd.log")
nssm set $ServiceName AppStderr (Join-Path $daemonDir "ledsignd.log")
nssm set $ServiceName AppRotateFiles 1
nssm set $ServiceName AppRotateBytes 1048576
nssm start $ServiceName

Write-Host "Installed. Open http://localhost:8080/  (remove with: nssm remove $ServiceName confirm)"
