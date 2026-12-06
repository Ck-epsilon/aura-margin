// 原型截图脚本：渲染 aura.html 与 aura-skeuo.html 的三屏
// 用法（需要 puppeteer-core）：
//   $env:NODE_PATH = "$env:TEMP\aura-ui-check\node_modules"
//   node design/prototype/shot.cjs
const puppeteer = require("puppeteer-core");
const path = require("path");

const root = path.resolve(__dirname);
const chrome = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";

(async () => {
  const browser = await puppeteer.launch({
    executablePath: chrome,
    headless: true,
    args: ["--no-first-run", "--force-device-scale-factor=1.5"],
  });
  const page = await browser.newPage();
  await page.setViewport({ width: 1500, height: 980, deviceScaleFactor: 1.5 });

  const jobs = [
    { file: "aura.html", suffix: "" },
    { file: "aura-skeuo.html", suffix: "-skeuo" },
  ];
  for (const job of jobs) {
    await page.goto("file:///" + path.join(root, job.file).replace(/\\/g, "/"), {
      waitUntil: "networkidle0",
    });
    for (const id of ["screen-work", "screen-tasks", "screen-settings"]) {
      const el = await page.$("#" + id);
      await el.screenshot({
        path: path.join(root, id.replace("screen-", "") + job.suffix + ".png"),
      });
    }
  }
  console.log("shots ok");
  await browser.close();
})();
