# 在本机桌面创建 Aura Margin 快捷方式
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$desktop = [Environment]::GetFolderPath("Desktop")
$shortcutPath = Join-Path $desktop "Aura Margin.lnk"
$target = Join-Path $root "start.cmd"
$icon = Join-Path $root "design\icon\aura.ico"

if (-not (Test-Path $target)) { throw "找不到启动脚本：$target" }
if (-not (Test-Path $icon)) { throw "找不到图标：$icon" }

$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $target
$shortcut.WorkingDirectory = $root
$shortcut.IconLocation = "$icon,0"
$shortcut.Description = "Aura Margin · 本地翻译工作台"
$shortcut.WindowStyle = 1
$shortcut.Save()

Write-Output "created $shortcutPath"
