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
- 任务卡 hover 抬起；进度条和环形图有入场动画
- 完成态是第四屏，含勾选弹入和彩带

## 重新截图

需要 puppeteer-core（可装在任意临时目录）：

```powershell
$env:NODE_PATH = "$env:TEMP\aura-ui-check\node_modules"
node design/prototype/shot.cjs
```

脚本会把三版各屏共 10 张 PNG 覆盖到本目录。
