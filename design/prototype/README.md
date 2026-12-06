# 原型

两版高保真原型，只做设计，不接产品代码。

- `aura.html`：中性银灰版（科技感已去掉）
- `aura-skeuo.html`：拟物版（皮革 / 纸张 / 黄铜 / 索引卡）

三屏截图：`work*.png`、`tasks*.png`、`settings*.png`。

## 打开

直接双击 HTML，或拖进浏览器。

## 重新截图

需要 puppeteer-core（可装在任意临时目录）：

```powershell
$env:NODE_PATH = "$env:TEMP\aura-ui-check\node_modules"
node design/prototype/shot.cjs
```

脚本会把两版各三屏共 6 张 PNG 覆盖到本目录。
