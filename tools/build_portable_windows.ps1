# 构建 Windows 免安装便携包：内置 Python 3.13 embeddable + 全部依赖。
# 目标机器不需要装 Python、不需要联网 pip install；解压双击 start.cmd 即可。
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$config = Get-Content (Join-Path $root "backend\app\config.py") -Raw
$version = [regex]::Match($config, 'APP_VERSION = "([^"]+)"').Groups[1].Value
$stage = Join-Path $root "release\AuraMargin-$version-win64-portable"
$source = Join-Path $root "release\AuraMargin-$version-win64"
$dist = Join-Path $root "dist"
$pythonEmbed = "3.13.5"
$embedName = "python-$pythonEmbed-embed-amd64.zip"
$embedUrl = "https://www.python.org/ftp/python/$pythonEmbed/$embedName"
$temp = Join-Path $env:TEMP "aura-portable-$version"

if (-not (Test-Path $source)) { throw "先运行 build_release.ps1 生成 $source" }
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
if (Test-Path $temp) { Remove-Item $temp -Recurse -Force }
New-Item -ItemType Directory -Force $temp | Out-Null
Copy-Item $source $stage -Recurse

$embedZip = Join-Path $temp $embedName
if (-not (Test-Path $embedZip)) {
    Write-Output "downloading $embedUrl"
    Invoke-WebRequest -Uri $embedUrl -OutFile $embedZip -UseBasicParsing
}
$pythonDir = Join-Path $stage "python"
Expand-Archive -Path $embedZip -DestinationPath $pythonDir -Force

$pth = Get-ChildItem $pythonDir -Filter "*._pth" | Select-Object -First 1
if (-not $pth) { throw "Python embeddable 缺少 ._pth" }
@"
python313.zip
.
Lib\site-packages
..\backend
import site
"@ | Set-Content $pth.FullName -Encoding ascii

$sitePackages = Join-Path $pythonDir "Lib\site-packages"
New-Item -ItemType Directory -Force $sitePackages | Out-Null
& (Join-Path $root "backend\.venv\Scripts\python.exe") -m pip install `
    --target $sitePackages --no-compile --disable-pip-version-check `
    -r (Join-Path $root "backend\requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "依赖安装失败" }

@"
@echo off
title Aura Margin
setlocal
cd /d "%~dp0backend"
"%~dp0python\python.exe" run.py
if errorlevel 1 pause
exit /b 0
"@ | Set-Content (Join-Path $stage "start.cmd") -Encoding ascii

@"
# Aura Margin $version · Windows 免安装便携版

解压后双击 `start.cmd`，不需要安装 Python，也不需要联网 pip。
首次启动会在 `%USERPROFILE%\AuraMargin` 建数据目录，并自动打开浏览器。
停止：关闭控制台，或双击 `stop.cmd`。
内置 Python $pythonEmbed 与全部依赖；仅支持 64 位 Windows。
"@ | Set-Content (Join-Path $stage "README-PORTABLE.md") -Encoding utf8

New-Item -ItemType Directory -Force $dist | Out-Null
$zip = Join-Path $dist "AuraMargin-$version-win64-portable.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path (Join-Path $stage "*") -DestinationPath $zip -CompressionLevel Optimal
$hash = (Get-FileHash $zip -Algorithm SHA256).Hash
"built $zip"
"sha256 $hash"
"size MB: {0:N1}" -f ((Get-Item $zip).Length / 1MB)
