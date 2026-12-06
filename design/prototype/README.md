# 原型

三版高保真原型，只做设计，不接产品代码。

- `aura.html`：中性银灰版（无彩色）
- `aura-skeuo.html`：重拟物版（皮革 / 纸张 / 黄铜）
- `aura-apple.html`：Apple 风 + 毛玻璃版（当前主推，带交互和动效）

截图：`work*.png`、`tasks*.png`、`settings*.png`；Apple 版另有 `done-apple.png`（完成态）。

## 打开

直接双击 HTML，或拖进浏览器。

Apple 版可交互：

- 点「AI 翻译」：译文区闪烁后填入，弹 toast，进度 +1
- 右侧「术语 / 老底 / AI」可切换
- 「对照 / 仅译文」滑块会移动
- 左侧可收起，状态记在 `localStorage`；收起后保留展开键、新建键和任务圆点
- 悬停任务圆点/按钮会出提示（17 处）
- 「导出」旁的下拉可选「仅译文 / 原文 + 译文对照」，选择会记住
- 点「AI 译」会走完整状态链：读取上下文 → 译中 → 逐字写入 → 已译
- 选导出方式后会走：收集译文 → 保真检查 → 生成文件 → 完成
- 任务卡 hover 抬起；进度条和环形图有入场动画；按压有回弹
- 完成态是第四屏，含勾选弹入和彩带

状态表见 [STATE-MACHINE.md](STATE-MACHINE.md)。截图：`work-apple-ai-*.png`、`work-apple-exporting.png`、`work-apple-exported.png`。

## 验收

```powershell
$env:NODE_PATH = "$env:TEMP\aura-ui-check\node_modules"
node design/prototype/check.cjs
```

`check.cjs` 会验证：收起后 64px、刷新仍收起、展开键可见、提示数量、导出方式记忆、行内 AI、控制台无报错。

## 重新截图

需要 puppeteer-core（可装在任意临时目录）：

```powershell
$env:NODE_PATH = "$env:TEMP\aura-ui-check\node_modules"
node design/prototype/shot.cjs
```

脚本会把三版各屏共 10 张 PNG 覆盖到本目录。
