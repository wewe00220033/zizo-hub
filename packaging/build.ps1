# Builds dist\ZizoHub and dist\ZizoHub-<version>-windows-x64.zip
# Needs Python 3.12 or newer. Everything is installed in a private folder (build\venv), not in your Python.
param([string]$Python = 'py')
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$build = Join-Path $root 'build'; $dist = Join-Path $root 'dist'; $app = Join-Path $dist 'ZizoHub'
$venv = Join-Path $build 'venv\Scripts\python.exe'
function Invoke-Step { param([string]$Exe, [string[]]$Arguments) & $Exe @Arguments; if ($LASTEXITCODE) { throw "Failed: $Exe $Arguments" } }

if (-not (Test-Path $venv)) { Invoke-Step $Python @('-m', 'venv', (Join-Path $build 'venv')) }
Invoke-Step $venv @('-m', 'pip', 'install', '--quiet', '--disable-pip-version-check', '-r', (Join-Path $PSScriptRoot 'requirements.txt'))
Invoke-Step $venv @('-m', 'PyInstaller', '--noconfirm', '--log-level', 'WARN', '--distpath', $dist, '--workpath', (Join-Path $build 'work'), (Join-Path $PSScriptRoot 'ZizoHub.spec'))
Invoke-Step $venv @((Join-Path $PSScriptRoot 'licenses.py'), (Join-Path $app 'THIRD_PARTY_LICENSES.txt'))
Copy-Item (Join-Path $PSScriptRoot 'install.ps1'), (Join-Path $PSScriptRoot 'install.cmd'), (Join-Path $root 'LICENSE'), (Join-Path $root 'README.md'), (Join-Path $root 'README.ar.md') $app
$version = (Get-Item (Join-Path $app 'ZizoHub.exe')).VersionInfo.ProductVersion
$zip = Join-Path $dist "ZizoHub-$version-windows-x64.zip"
Compress-Archive -Path $app -DestinationPath $zip -Force
Write-Output "$zip"
