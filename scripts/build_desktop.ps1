$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

python -m PyInstaller --clean --noconfirm file-converter.spec

Write-Host "Desktop build created at: $Root\dist\FileConverter\FileConverter.exe"
