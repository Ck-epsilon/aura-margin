# UI 验收脚本

`paging.cjs` 用无头 Chrome 跑一遍关键交互，输出 JSON 与 `pass` 布尔值：

- 任务列表分页：限 2 个 → 出现「加载更多」→ 点开变 4 个；
- 文档栏动作区单行：所有按钮/菜单的 `top` 只有一个值；
- 预览双栏：两列表头、成对出现、原文与译文的 `top` 对齐；
- 快捷键弹层能打开。

运行（puppeteer-core 可装在任意临时目录，用 NODE_PATH 指过去）：

```powershell
$env:NODE_PATH = "$env:TEMP\aura-ui-check\node_modules"
node tools/verify/paging.cjs http://127.0.0.1:17860 ui-verify.png
```

`pass: true` 才算通过。脚本不修改数据，只读页面与调用现有只读动作。
