# FaceUpHarness 0.1.1-beta — автоустановка на Windows.
param([string]$Repo = "mark64gs-crypto/FastUpAgent",
      [string]$Tag = "v0.1.1-beta",
      [string]$InstallDir = "$env:LOCALAPPDATA\FaceUpHarness")

$ErrorActionPreference = "Stop"
$Version = "0.1.1"

function Test-Py {
    return [bool](Get-Command py -ErrorAction SilentlyContinue)
}
if (-not (Test-Py)) { throw "Нужен Python 3.11+: winget install Python.Python.3.12" }

$arch = $env:PROCESSOR_ARCHITECTURE
$winArch = switch ($arch) {
    "AMD64" { "amd64" }
    "x86" { "i386" }
    "ARM64" { "arm64" }
    default { throw "Неподдерживаемая архитектура: $arch" }
}

$asset = "faceup-$Version-windows-$winArch.zip"
$url = "https://github.com/$Repo/releases/download/$Tag/$asset"
$tmp = Join-Path $env:TEMP "faceup-install-$([guid]::NewGuid())"
New-Item -ItemType Directory -Force -Path $tmp | Out-Null
$zip = Join-Path $tmp "faceup.zip"
Write-Host "FaceUpHarness $Tag: windows/$winArch"

try {
    Invoke-WebRequest -Uri $url -OutFile $zip -ErrorAction Stop
} catch {
    Write-Host "Релиз не найден — собираем из исходников"
    $src = Join-Path $tmp "src"
    git clone --depth 1 --branch $Tag "https://github.com/$Repo.git" $src
    (cd "$src\go\faceup-tools"; go build -o faceup-tools.exe .)
    $content = $src
} 

if (Test-Path $zip) {
    Expand-Archive -Path $zip -DestinationPath $tmp -Force
    $content = (Get-ChildItem -Directory $tmp | Where-Object { $_.Name -like "faceup-*" } | Select-Object -First 1).FullName
}

New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
Copy-Item -Recurse -Force (Join-Path $content "faceup") (Join-Path $InstallDir "faceup")
Copy-Item -Force (Join-Path $content "pyproject.toml") (Join-Path $InstallDir "pyproject.toml")
if (Test-Path (Join-Path $content "README.md")) {
    Copy-Item -Force (Join-Path $content "README.md") (Join-Path $InstallDir "README.md")
}
if (Test-Path (Join-Path $content "go")) {
    Copy-Item -Recurse -Force (Join-Path $content "go") (Join-Path $InstallDir "go")
}
py -3 -m pip install -e $InstallDir

$cmd = @"
@echo off
setlocal
set "PY=$InstallDir"
set "PYTHONPATH=%PY%;%PYTHONPATH%"
py -3 -m faceup %*
endlocal
"@
$cmdPath = Join-Path $env:LOCALAPPDATA "Microsoft\WindowsApps\faceup.cmd"
try { Set-Content -Path $cmdPath -Value $cmd -Force } catch { }

Write-Host "Готово: faceup (PATH может требовать перезапуск терминала)"
Write-Host "Настройте: faceup -> /connect, /model"
