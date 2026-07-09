$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$InnoSetup = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"

if (!(Test-Path "$Root\dist\FileConverter\FileConverter.exe")) {
    & "$PSScriptRoot\build_desktop.ps1"
}

if (!(Test-Path $InnoSetup)) {
    throw "Inno Setup 6 was not found at $InnoSetup. Install it from https://jrsoftware.org/isinfo.php"
}

& $InnoSetup "$Root\installer\FileConverter.iss"

Write-Host "Installer created under: $Root\installer\Output"
