# Aura Margin 0.3.4 · macOS 发布包

本地优先的翻译工作台。解压后，在终端进入目录运行：

```bash
bash start.sh
```

不要双击 `.sh`（macOS 可能用文本编辑器打开）。第一次启动会创建 `backend/.venv` 并安装依赖，需要 Python 3.11+ 和一次联网。

## 第一次启动前

确认 Python：

```bash
python3 --version
```

低于 3.11 时，先装新版：<https://www.python.org/downloads/macos/> 或 `brew install python`。

如果系统提示“无法验证开发者”，在终端执行：

```bash
xattr -dr com.apple.quarantine .
```

然后再 `bash start.sh`。

## 数据在哪

默认 `~/AuraMargin`：数据库、任务文件、导出、备份。升级/删除发布目录不会动它。

## 授权

- 首次是 Standard；顶栏「授权」可激活 Pro。
- 包内 `demo-license.json` 是 30 天验收授权：授权页粘贴内容或选择文件。
- 正式授权绑定设备；到期前 3 天提醒，到期回 Standard，数据和译文不动。
- 自动续购只保存意图；扣款由支付服务商完成，桌面端不保存卡号。

## 这版包含

- docx / xlsx / pptx 的仅译文与原文+译文对照导出。
- 跨任务活动流。
- 交付包：译文、报价单、回信草稿、QA、manifest 打包下载。
- 离线 Ed25519 授权（月/季/年/买断）。

## 停止

启动窗口按 `Ctrl+C`，或另开终端运行 `bash stop.sh`。

## 说明

这是纯 Python + 浏览器的应用，不依赖 Windows。macOS 包与 Windows 包共用同一份后端代码和前端页面。
