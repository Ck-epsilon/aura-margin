# Aura Margin

面向自由译者的本地精翻工作台。当前是 M0：**docx 导入 → 分段 → 人工译文 → 原排版导出**，外加可自定义的字数口径。

## 现在能做什么

| 能力 | 状态 | 怎么验 |
| --- | --- | --- |
| 导入 .docx，按段落、表格单元格、页眉页脚切段 | 可用 | 导入后能看到原文分段 |
| 双栏手改译文，失焦或 Ctrl+Enter 保存 | 可用 | 改一段，刷新页面后仍在 |
| 导出 docx，只改文本节点，其余部件原样带回 | 可用 | 导出件的表格、页眉、样式与原件一致 |
| 字数口径自定义（公式） | 可用 | 换口径后底部字数立即重算 |
| AI 翻译、老底检索、邮件、账本 | 未开始 | — |

## 跑起来

需要 Python 3.11+（开发用 3.13.2）。

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python run.py
```

打开 `http://127.0.0.1:17860`。数据默认落在 `~/AuraMargin`，可用环境变量 `AURA_MARGIN_ROOT` 指定别处。

服务只监听 `127.0.0.1`；接口要求页面加载时注入的 token，并校验 Host 与 Origin，外部网页无法调用。

## 验收

```powershell
cd backend
.\.venv\Scripts\python -m pytest -q
```

手工三步：

1. 新建任务，导入一个真实 Word 文件，确认分段覆盖正文、表格、页眉。
2. 改两段译文后导出，用 Word 打开导出文件，确认表格与页眉没变、标题样式还在。
3. 在「自定义口径」里填 `han + latin_words` 保存，底部字数立即按新口径重算。

## 已知边界

- 只支持 .docx；xlsx、pptx、pdf 在后续里程碑。
- 段内多种格式（一段里既有加粗又有红字）会被合并为第一种格式，导入时已标注「回写会合并」。
- 含超链接、域代码、内容控件、修订痕迹的段落不回写，导出时保留原文并如实报告。
- 脚注、批注、文本框暂不处理，导入时以标签提示。
- 界面是单页临时壳，下一步换 React + Tailwind，API 不变。

## 目录

```text
backend/app/api/         HTTP 路由，只做校验与编排
backend/app/documents/   docx 解析回写、字数口径
backend/app/store/       SQLite、迁移、文件落盘
backend/app/web/         临时单页界面
backend/tests/           pytest
docs/                    决策记录
```
