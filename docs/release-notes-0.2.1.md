# Aura Margin 0.2.1 · 发布说明

Windows 与 macOS 两个包，共用同一份后端与前端代码。

- Windows: `AuraMargin-0.2.1-win64.zip`
  SHA256: `7FD050F2F47A4EAD01CF1978593ED8FDC0C5D517D518858BF009F2C9E22B01D7`
- macOS: `AuraMargin-0.2.1-macos.zip`
  SHA256: `F9B221EF6CFFA57BDEA467670DA779B4DB203C878D17D3EF158170387CAA4987`

## 本版内容

1. xlsx 对照导出：原表不动，新增「工作表名 对照」，原文/译文两列交替。
2. pptx 对照导出：同文本框原文段 + 译文段，自动缩放。
3. 跨任务活动流：`GET /api/activity`，顶栏「活动」。
4. 交付包：`POST /api/jobs/{id}/delivery-pack`，打包译文、报价单、回信草稿、QA、manifest。
5. 离线 Ed25519 授权：设备绑定、3 天临期、自动续购开关。
6. 发布包附 30 天 demo 授权。
7. 修复：交付包多源文件读错文件、同秒重复命名覆盖（bug-hunt）。

## 启动

- Windows：解压后双击 `start.cmd`。
- macOS：解压后在终端运行 `bash start.sh`（不要双击 .sh）。需要 Python 3.11+；首次联网装依赖。
- 数据目录：Windows `%USERPROFILE%\AuraMargin`，macOS `~/AuraMargin`。

## 验证

- `pytest -q`：272 项通过。
- Windows 包解压后独立启动：首页 200；导入 demo 授权后 `active / yearly / 30 天`。
- macOS 包：内容完整，`bash -n start.sh` / `bash -n stop.sh` 通过；用同一份 Python 代码在独立目录启动，首页 200、授权激活成功。
- 两个包都不含 `private_key.hex`、`.venv`、数据库或用户文件。

## macOS 说明与边界

- 没有在真实 macOS 机器上跑过图形/浏览器链路；shell 语法与 Python 应用本体已验证，macOS 首次启动仍建议做一次人工冒烟。
- 若提示“无法验证开发者”，先 `xattr -dr com.apple.quarantine .`，再 `bash start.sh`。
- 自动续购只保存意图；扣款由支付服务商完成，桌面端不保存卡号。
- xlsx 对照表不复制公式；pptx 复杂母版可能偏挤；PDF 仍只读。

