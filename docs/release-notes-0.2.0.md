# Aura Margin 0.2.0 · 发布说明

构建：`tools/build_release.ps1`
产物：`dist/AuraMargin-0.2.0-win64.zip`
SHA256：`F32164B14DC037D9478D7109F8929B1448B0D8443C381F9F24ACF80D5574129A`

## 本版完成

1. **xlsx 对照导出**：原表不动，新增「工作表名 对照」，原文/译文两列交替；保留样式、列宽、合并单元格。
2. **pptx 对照导出**：同文本框原文段 + 译文段，开启自动缩放；保留 run 格式。
3. **跨任务活动流**：`GET /api/activity` 聚合建单、导入、翻译、导出、交付、收款；产品顶栏「活动」。
4. **交付包**：`POST /api/jobs/{id}/delivery-pack` 生成译文、报价单 PDF、回信草稿、QA 报告、manifest，打包 ZIP；任务菜单「生成交付包」下载。
5. **离线授权**：Ed25519 签名授权文件，设备绑定，3 天临期提醒，自动续购开关（扣款仍由支付服务商完成）。
6. 发布包附带 30 天 demo 授权，可直接验收 Pro。

## 验证

- `pytest -q`：272 项通过（含 license 6、delivery 2、activity 2、export modes 7）。
- 发布包解压后独立启动：首页 200；`/api/license` 初始 missing；导入 `demo-license.json` 后 `active/yearly/30 天`；HTML 含授权与活动面板。
- 发布包不含私钥（`private_key.hex` 已排除），不含 `.venv`、数据库、用户文件。

## 授权说明

- 私钥只在签发机 `tools/license/private_key.hex`；发布包只带公钥。
- 签发：`python tools/license/issue.py --plan yearly --days 365 --machine <设备指纹> --out license.json`。
- 设备指纹由 `MachineGuid + 系统盘序列号 + 应用盐` 生成；不填 `machine` 则不绑定（不推荐正式售卖）。
- 到期只回 Standard，不删数据、不加密用户文件。
- 自动续购只保存意图；扣款、续期、退款由支付服务商处理，桌面端不保存卡号。

## 已知边界

- xlsx 对照表不复制公式（避免引用错位），原表公式保持原样。
- pptx 对照组会触发文本框自动缩放，复杂母版可能仍显拥挤。
- PDF 仍只读，不能保留排版导出。
- 购买/支付尚未接入具体服务商；当前通过导入授权文件完成激活。
