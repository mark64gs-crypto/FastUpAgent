# Установка FaceUpHarness на Windows (PowerShell)
param([string]$InstallDir = "$env:LOCALAPPDATA\FaceUpHarness")

$ErrorActionPreference = "Stop"
if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    throw "Нужен Python 3.11+: winget install Python.Python.3.12"
}
New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
Copy-Item -Recurse -Force (Join-Path $PSScriptRoot "faceup") (Join-Path $InstallDir "faceup")
Copy-Item -Force (Join-Path $PsscriptRoot "..\..\pyproject.toml") (Join-Path $InstallDir "pyproject.toml")
Copy-Item -Force (Join-Path $PsscriptRoot "..\..\README.md") (Join-Path $InstallDir "README.md")
Copy-Item -Force (Join-Path $PsscriptRoot "faceup.cmd") (Join-Path $env:LOCALAPPDATA\Microsoft\WindowsApps "faceup.cmd") -ErrorAction SilentlyContinue

py -3 -m pip install -e $InstallDir
Write-Host "FaceUpHarness установлен. Запуск: faceup"
