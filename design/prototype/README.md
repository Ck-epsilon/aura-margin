# 原型

三版高保真原型，只做设计，不接产品代码。

- `aura.html`：中性银灰版（无彩色）
- `aura-skeuo.html`：重拟物版（皮革 / 纸张 / 黄铜）
- `aura-apple.html`：Apple 风 + 毛玻璃版（当前主推，带交互和动效）

## Apple 版屏幕

`work`、`work-collapsed`、`tasks`、`settings`、`done`、`activity`、`delivery`、`license`

截图：`work-apple*.png`、`tasks-apple.png`、`settings-apple.png`、`done-apple.png`、`activity-apple.png`、`delivery-apple.png`、`license-apple.png`。

## 打开

直接双击 HTML，或拖进浏览器。

Apple 版可交互：

- 点「AI 翻译」：读取上下文 → 译中 → 逐字写入 → 已译
- 左侧可收起，状态记在 `localStorage`；收起后保留展开键、新建键、任务圆点
- 悬停任务圆点/按钮会出提示（17 处）
- 「导出」旁的下拉可选「仅译文 / 原文 + 译文对照」，选择会记住
- 导出后走：收集译文 → 保真检查 → 生成文件 → 完成
- 授权页可选月/季/年/买断，开关自动续购，导入授权文件
- 活动流有筛选与加载更多；交付包有文件清单、步骤、manifest

状态表见 [STATE-MACHINE.md](STATE-MACHINE.md)，授权方案见 [LICENSE.md](LICENSE.md)，接口对照见 [FEATURE-MAP.md](FEATURE-MAP.md)。

## 验收

```powershell
$env:NODE_PATH = "$env:TEMP\aura-ui-check\node_modules"
node design/prototype/check.cjs
```

`check.cjs` 会验证：收起后 64px、刷新仍收起、展开键可见、提示数量、导出方式记忆、导出/AI 状态链、控制台无报错。

## 重新截图

```powershell
$env:NODE_PATH = "$env:TEMP\aura-ui-check\node_modules"
node design/prototype/shot.cjs
```

脚本会把三版各屏 PNG 覆盖到本目录。
