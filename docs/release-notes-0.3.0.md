# Aura Margin 0.3.0 · 发布说明

Windows 与 macOS 两个包，共用同一份后端与前端代码。

- Windows: `AuraMargin-0.3.0-win64.zip`
  SHA256: `B4486290D5EF188C21F8D16A2ECB7E79B9E23E0552A5F715A57F3ECF5D193A96`
- macOS: `AuraMargin-0.3.0-macos.zip`
  SHA256: `153FA2C68533F38F34CA56E04697EC9ED07C4857104EEB6CF476DB5B8995E5EF`

## 修复（bug-hunt）

- **BUG-005**：一个任务有多个源文件时，交付包固定读第一份，只有第二份有译文会报「还没有任何译文」。现在遍历全部 source 文档，选第一份有译文的。
- **BUG-006**：同一秒内两次生成交付包会得到同名 ZIP，第二次覆盖第一次。现在微秒级时间戳 + 冲突自增后缀。
- demo 授权重新签发为唯一 license_id（`demo-2026-12`），避免两个示例授权共用 ID。

## 本版功能

1. xlsx 对照导出：原表不动，新增「工作表名 对照」，原文/译文两列交替。
2. pptx 对照导出：同文本框原文段 + 译文段，自动缩放。
3. 跨任务活动流：`GET /api/activity`，顶栏「活动」。
4. 交付包：`POST /api/jobs/{id}/delivery-pack`，打包译文、报价单、回信草稿、QA、manifest。
5. 离线 Ed25519 授权：设备绑定、3 天临期、自动续购开关。
6. 发布包附 30 天 demo 授权。

## 启动

- Windows：解压后双击 `start.cmd`。
- macOS：解压后终端运行 `bash start.sh`；需要 Python 3.11+，首次联网装依赖。
- 数据目录：Windows `%USERPROFILE%\\AuraMargin`，macOS `~/AuraMargin`。

## 验证

- `pytest -q`：274 项通过。
- Windows 包解压独立启动：首页 200；demo 授权 → `active / yearly`。
- macOS 包：内容完整，`bash -n start.sh` / `bash -n stop.sh` 通过；同一份 Python 代码独立启动 200、授权激活成功。
- 两个包都不含私钥、`.venv`、数据库或用户文件。

## 边界

- 没有在真实 Mac 上跑图形/浏览器链路；macOS 首次启动仍建议人工冒烟。
- 自动续购只保存意图；扣款由支付服务商完成。
- xlsx 对照表不复制公式；pptx 复杂母版可能偏挤；PDF 只读。
- 多份文档都已有译文时，交付包选第一份；产品尚未提供文档选择器。
