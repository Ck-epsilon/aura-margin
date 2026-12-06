# 原型功能 ↔ 现有代码对照

原型：`design/prototype/aura-apple.html`
后端基址：`http://127.0.0.1:17860/api`

状态含义：

- **已通**：接口与现有前端都已存在，改样式即可。
- **接口就绪**：后端有接口，前端需要新增按钮或交互。
- **纯前端**：不需要接口，状态在浏览器里。
- **缺口**：没有现成接口，需要新增或组合。

## 工作台

| 原型元素 | 交互 | 现有接口 | 现有前端 | 状态 |
| --- | --- | --- | --- | --- |
| 左侧任务卡 | 点选任务 | `GET /jobs`、`GET /jobs/{id}` | `loadJobs()` | 已通 |
| 新建任务 | 建空任务 | `POST /jobs` | `createJob()` | 已通 |
| 收起侧栏 `⟨` / `⟩` | 268px ↔ 64px，状态记住 | 无 | 无 | 纯前端（`localStorage: aura.sidebarCollapsed`） |
| 悬浮提示 | 任务名/动作说明 | 无 | 无 | 纯前端（`data-tip`，17 处） |
| 搜索框 | 过滤任务/段落 | 无全局搜索 | 仅任务列表本地过滤 | 缺口（或先做前端本地过滤） |
| 已保存 | 状态提示 | `PATCH /segments/{id}` | `saveSegment()` 自动保存 | 已通 |
| 导入 | 选文件上传 | `POST /jobs/{job_id}/documents`（multipart `file`） | 现有导入按钮 | 已通 |
| AI 翻译（整篇） | 批量译 | `POST /documents/{id}/translate`（`limit` 1–50） | 无整篇入口 | 接口就绪 |
| AI 翻译（当前段） | 行内 `✦ AI 译` | `POST /segments/{id}/translate` | `translateSegment()` | 已通 |
| AI 状态链 | 读取→译中→写入→已译 | 同一次请求 | 新增 `data-ai-state` | 纯前端（请求生命周期，不是服务端流） |
| 译文直接编辑 | 点击即改 | `PATCH /segments/{id}` | `saveSegment()` | 已通 |
| 行内「审」 | 标记审校 | `POST /documents/{id}/review`（全部）/ `PATCH /segments/{id}` | `toggleReview()` | 已通 |
| 导出方式记忆 | 下次沿用 | 无 | 无 | 纯前端（`localStorage: aura.exportMode`） |
| 对照 / 仅译文 | 切视图 | 无 | 旧版预览已移除 | 纯前端 |
| 交稿检查 | 检查问题 | `GET /documents/{id}/check` | 现有检查按钮 | 已通 |
| 导出（仅译文） | 导出只有译文的文件 | `POST /documents/{id}/export?mode=translation` | 现有导出按钮 | 已通 |
| 导出（原文 + 译文对照） | 导出双语文件 | `POST /documents/{id}/export?mode=bilingual` | 新增导出菜单 | 已通（docx 段后插入 / xlsx 对照表 / pptx 双段+自动缩放） |
| 导出状态链 | 收集→检查→写文件→完成 | 同一次导出请求 | 新增 `export-hud` | 纯前端（阶段为真实步骤，但没有服务端进度事件） |
| 进度 68% | 段数/字数 | `GET /documents/{id}/count` + 段列表 | 前端计算 | 已通 |
| 术语命中 / LOCKED | 显示锁定词 | `GET /glossary` + 翻译时后端 term lock | 现有术语面板 | 已通 |
| 一致性提示 | 统计出现次数 | 无 | 无 | 缺口（可前端按 glossary 统计） |
| 老底参考 | 相似句对 | `GET /assets/search?q=` | `searchAssets()` | 已通 |
| AI 建议 | 语气建议 | `POST /assist/terms`、`/assist/match`、`/assist/prompt` | `aiMatchSegment()` 部分使用 | 接口就绪 |
| 底部快捷键 | J/K、⌘S | 无 | 已有键盘绑定 | 纯前端 |

## 任务页

| 原型元素 | 交互 | 现有接口 | 现有前端 | 状态 |
| --- | --- | --- | --- | --- |
| 任务卡片列表 | 打开任务 | `GET /jobs` | `loadJobs()` | 已通 |
| 进度环 | 完成度 | 段列表汇总 | 前端计算 | 已通 |
| 状态胶囊 | 翻译中/待收款等 | `GET /jobs`（status/ledger） | 现有状态字段 | 已通 |
| 统计「本月应收」 | 汇总 | `GET /receivables` | `openLedger()` 读取 | 已通 |
| 继续 / 打开 | 回编辑 | `GET /jobs/{id}` | 现有任务点击 | 已通 |
| 账本 | 收支明细 | `GET /jobs/{id}/ledger` | `openLedger()` | 已通 |
| 报价 | 生成报价 | `POST /jobs/{id}/quote/preview`、`POST /jobs/{id}/quotes`、`GET /jobs/{id}/quote-pdf` | 现有报价流程 | 已通 |
| 记一笔 | 收款 | `POST /jobs/{id}/payments` | 现有收款入口 | 已通 |
| 交稿 | 生成应收 | `POST /jobs/{id}/deliver` | 现有交稿 | 已通 |
| 最近活动 | 跨任务动态 | 无全局 feed；单个任务有 `GET /jobs/{id}/events` | 无 | 缺口（聚合或新增） |
| 新建卡「拖入文件」 | 拖拽建单 | `POST /jobs` + `POST /jobs/{id}/documents` | 现有上传 | 接口就绪 |

## 设置

| 原型元素 | 交互 | 现有接口 | 现有前端 | 状态 |
| --- | --- | --- | --- | --- |
| 模型状态行 | 显示/测试 | `GET /settings`、`POST /settings/llm/test` | `loadSettings()` | 已通 |
| 接口地址 / 模型名 / Key | 保存 | `PUT /settings/llm` | 现有设置表单 | 已通 |
| 用量统计 | 调用/成本/延迟 | 无统计接口 | 无 | 缺口（后端加统计或用日志估算） |
| 提示词 | 预设/自定义 | `GET/PUT /settings/prompt` | 现有提示词 | 已通 |
| 邮箱 | 账号/同步 | `GET/PUT /mail/account`、`POST /mail/sync` | 现有邮箱设置 | 已通 |
| 导出字体 | 选字体 | `PUT /settings/export-font` | 现有导出设置 | 已通 |
| 版本 | Standard/Pro | `PUT /settings/edition` | 现有版本切换 | 已通 |
| 快捷键 | 查看 | 无 | 现有快捷键弹窗 | 纯前端 |

## 完成态

| 原型元素 | 交互 | 现有接口 | 状态 |
| --- | --- | --- | --- |
| 100% 进度 / 绿色勾选 | 完成反馈 | 前端根据段状态 | 纯前端 |
| 彩带 / 弹入动画 | 动效 | 无 | 纯前端（`prefers-reduced-motion` 关闭） |
| 保真 / 术语 / 未译 检查 | 交稿前检查 | `GET /documents/{id}/check` | 已通 |
| 「已生成交付包」 | 导出 | `POST /documents/{id}/export` + `GET /jobs/{id}/quote-pdf` | 需组合，无打包接口 |

## 授权（原型已出，后端待接）

| 原型元素 | 交互 | 现有接口 | 状态 |
| --- | --- | --- | --- |
| 当前授权卡 | 显示方案/到期/设备/密钥 | 无 | 缺口（需 `GET /license`） |
| 方案选择 | 月/季/年/买断 | 无 | 缺口（支付服务商） |
| 导入授权文件 | 拖入/选择 | 无 | 缺口（`POST /license/activate`） |
| 激活码 | 输入并激活 | 无 | 缺口（同上） |
| 3 天临期提醒 | 顶栏 + 授权页 + toast | 无 | 缺口（本地算日期即可） |
| 自动续购开关 | 开关 + 扣款前提醒 | 无 | 缺口（支付服务商 + `POST /license/auto-renew`） |
| 设备管理 | 查看/释放席位 | 无 | 缺口（`POST /license/deactivate`） |

授权方案与安全边界见 [LICENSE.md](LICENSE.md)。

## 活动流与交付包（原型已出，后端待接）

| 原型元素 | 交互 | 现有接口 | 状态 |
| --- | --- | --- | --- |
| 活动流页面 | 跨任务时间线、筛选、加载更多 | `GET /activity?limit=&before=`（已实现） | 新增顶栏「活动」sheet | 已通（筛选目前在前端） |
| 交付包弹窗 | 文件清单、步骤、manifest、下载 ZIP | 导出/报价/回信分别调用 | 缺口（建议 `POST /jobs/{id}/delivery-pack`） |
| 最近活动（任务页） | 展示最近 3 条 | `GET /activity` | 顶栏活动 sheet | 已通（原型任务页底栏仍可接） |

## 对齐后的格式目标

- xlsx：新增「对照」工作表，原表不动，源/译两列并排（方案 A）。
- pptx：同文本框原文段 + 译文段，补溢出标记/自动缩放检查（方案 A）。
- 两者都要补 API 端到端测试和导出菜单里的格式说明。



## 需要新增的缺口（按优先级）

1. **全局搜索 / ⌘K**：先做前端本地过滤（任务 + 段落），需要跨文档时再加 `GET /search?q=`。
2. **交付包**：界面已出；建议 `POST /jobs/{id}/delivery-pack` 顺序生成文件、写 manifest、登记交付记录。
3. **授权**：界面已出；先做 `GET /license` + `POST /license/activate`（离线签名文件），续购再接支付服务商。
4. **一致性提示**：前端按 `GET /glossary` 与段文本统计即可，不必后端。
5. **用量统计**：后端目前没记 token/成本；要显示真实数字需加调用日志，否则先隐藏。
6. **活动筛选**：目前前端过滤；需要服务端筛选时给 `GET /activity` 加 `kind` 参数。

## 导出两种模式的行为

- `translation`（默认）：原行为，未译段落留空，文件名 `_译文-时间戳`。
- `bilingual`：docx 在原文段后插入一段译文；xlsx 与 pptx 目前是近似版式（同格换行 / 同框复制段落），目标改为方案 A（xlsx 新增对照工作表、pptx 同框双段并做溢出检查）。未译段落保留原文，文件名 `_对照-时间戳`。
- 两种模式都经过同一套保真检查；对照模式不再因“有未译段落”拦截，但会把未译数写进导出报告。
- 前端在「导出」旁的下拉里选择，选择结果写入 `localStorage`，下次沿用。

## 落地建议

1. 先做「纯前端」项：侧栏收起、对照/仅译文、行内按钮布局、完成态动效。
2. 再做「接口就绪」项：整篇 AI 翻译按钮、AI 建议面板、拖拽建单。
3. 缺口项单独排期，不阻塞主界面改版。
