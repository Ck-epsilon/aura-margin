# 在桌面创建 Aura Margin 的快捷方式，指向项目根目录的 start.cmd。
# 用法：pwsh -File scripts\create-shortcut.ps1
param(
    [string]$Name = "Aura Margin"
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$target = Join-Path $root "start.cmd"
if (-not (Test-Path $target)) {
    throw "找不到 $target，确认这个脚本在项目的 scripts 目录里"
}

$desktop = [Environment]::GetFolderPath("Desktop")
$linkPath = Join-Path $desktop "$Name.lnk"

$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($linkPath)
$shortcut.TargetPath = $target
$shortcut.WorkingDirectory = $root
$shortcut.Description = "Aura Margin 精翻工作台（本地服务 + 浏览器界面）"
$shortcut.WindowStyle = 1

$icon = Join-Path $root "assets\aura-margin.ico"
if (Test-Path $icon) {
    $shortcut.IconLocation = "$icon,0"
}

$shortcut.Save()
Write-Host "已创建快捷方式：$linkPath"
Write-Host "双击后会启动本地服务并自动打开浏览器。"
