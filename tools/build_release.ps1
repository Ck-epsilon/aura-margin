# 构建 Windows 发布包
$ErrorActionPreference = "Stop"
$version = "0.2.0"
$root = Split-Path -Parent $PSScriptRoot
$staging = Join-Path $root "release\AuraMargin-$version"
$dist = Join-Path $root "dist"
$zip = Join-Path $dist "AuraMargin-$version-win64.zip"

if (Test-Path $staging) { Remove-Item -LiteralPath $staging -Recurse -Force }
New-Item -ItemType Directory -Force -Path (Join-Path $staging "backend") | Out-Null
New-Item -ItemType Directory -Force -Path $dist | Out-Null

Copy-Item (Join-Path $root "start.cmd") $staging
Copy-Item (Join-Path $root "stop.cmd") $staging
Copy-Item (Join-Path $root "release\README-release.md") (Join-Path $staging "README.md")
Copy-Item (Join-Path $root "tools\license\demo-license.json") (Join-Path $staging "demo-license.json")
Copy-Item (Join-Path $root "backend\run.py") (Join-Path $staging "backend")
Copy-Item (Join-Path $root "backend\requirements.txt") (Join-Path $staging "backend")
Copy-Item (Join-Path $root "backend\app") (Join-Path $staging "backend\app") -Recurse

Get-ChildItem $staging -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
Set-Content -Path (Join-Path $staging "VERSION") -Value $version -Encoding ascii

if (Test-Path $zip) { Remove-Item -LiteralPath $zip -Force }
Compress-Archive -Path (Join-Path $staging "*") -DestinationPath $zip -CompressionLevel Optimal
$hash = (Get-FileHash -Algorithm SHA256 $zip).Hash
Set-Content -Path "$zip.sha256" -Value "$hash  AuraMargin-$version-win64.zip" -Encoding ascii
Write-Output "built $zip"
Write-Output "sha256 $hash"
