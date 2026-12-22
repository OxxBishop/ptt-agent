#Requires -Version 5.1
$ErrorActionPreference = "Stop"

$RepoDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$VenvDir = Join-Path $RepoDir ".venv"
$PythonExe = Join-Path $VenvDir "Scripts\python.exe"
$PipExe = Join-Path $VenvDir "Scripts\pip.exe"
$PttExe = Join-Path $VenvDir "Scripts\ptt-agent.exe"

Write-Host "==> Setting up ptt-agent in $RepoDir"

if (-not (Test-Path $VenvDir)) {
    python -m venv $VenvDir
}

& $PythonExe -m pip install --upgrade pip | Out-Null
& $PipExe install -e $RepoDir
& $PttExe --init-config

Write-Host ""
Write-Host "==> Done! Start ptt-agent with:"
Write-Host "    $PttExe"
Write-Host ""
Write-Host "Config file: $env:APPDATA\ptt-agent\config.toml"
Write-Host "Tip: To auto-start on Windows login, press Win+R -> shell:startup and drop a shortcut to $PttExe"
