# 构建发布包（Windows + macOS）
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$config = Get-Content (Join-Path $root "backend\app\config.py") -Raw
$version = [regex]::Match($config, 'APP_VERSION = "([^"]+)"').Groups[1].Value
$dist = Join-Path $root "dist"
New-Item -ItemType Directory -Force -Path $dist | Out-Null

function New-Staging([string]$name) {
    $path = Join-Path $root "release\$name"
    if (Test-Path $path) { Remove-Item -LiteralPath $path -Recurse -Force }
    New-Item -ItemType Directory -Force -Path (Join-Path $path "backend") | Out-Null
    Copy-Item (Join-Path $root "backend\run.py") (Join-Path $path "backend")
    Copy-Item (Join-Path $root "backend\requirements.txt") (Join-Path $path "backend")
    Copy-Item (Join-Path $root "backend\app") (Join-Path $path "backend\app") -Recurse
    Copy-Item (Join-Path $root "tools\license\demo-license.json") (Join-Path $path "demo-license.json")
    Get-ChildItem $path -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
    Set-Content -Path (Join-Path $path "VERSION") -Value $version -Encoding ascii
    return $path
}

$win = New-Staging "AuraMargin-$version-win64"
Copy-Item (Join-Path $root "start.cmd") $win
Copy-Item (Join-Path $root "stop.cmd") $win
Copy-Item (Join-Path $root "release\README-release.md") (Join-Path $win "README.md")
$winZip = Join-Path $dist "AuraMargin-$version-win64.zip"
if (Test-Path $winZip) { Remove-Item -LiteralPath $winZip -Force }
Compress-Archive -Path (Join-Path $win "*") -DestinationPath $winZip -CompressionLevel Optimal

$mac = New-Staging "AuraMargin-$version-macos"
Copy-Item (Join-Path $root "start.sh") $mac
Copy-Item (Join-Path $root "stop.sh") $mac
Copy-Item (Join-Path $root "release\README-macos.md") (Join-Path $mac "README.md")
$macZip = Join-Path $dist "AuraMargin-$version-macos.zip"
if (Test-Path $macZip) { Remove-Item -LiteralPath $macZip -Force }
Compress-Archive -Path (Join-Path $mac "*") -DestinationPath $macZip -CompressionLevel Optimal

foreach ($zip in @($winZip, $macZip)) {
    $hash = (Get-FileHash -Algorithm SHA256 $zip).Hash
    Set-Content -Path "$zip.sha256" -Value "$hash  $(Split-Path -Leaf $zip)" -Encoding ascii
    Write-Output "built $zip"
    Write-Output "sha256 $hash"
}
