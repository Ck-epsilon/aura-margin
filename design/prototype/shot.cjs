// 原型截图脚本：渲染 aura.html / aura-skeuo.html / aura-apple.html
// 用法（需要 puppeteer-core）：
//   $env:NODE_PATH = "$env:TEMP\aura-ui-check\node_modules"
//   node design/prototype/shot.cjs
const puppeteer = require("puppeteer-core");
const path = require("path");

const root = path.resolve(__dirname);
const chrome = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";

const jobs = [
  { file: "aura.html", suffix: "", screens: ["work", "tasks", "settings"] },
  { file: "aura-skeuo.html", suffix: "-skeuo", screens: ["work", "tasks", "settings"] },
  { file: "aura-apple.html", suffix: "-apple", screens: ["work", "tasks", "settings", "done"] },
];

(async () => {
  const browser = await puppeteer.launch({
    executablePath: chrome,
    headless: true,
    args: ["--no-first-run", "--force-device-scale-factor=1.5"],
  });
  const page = await browser.newPage();
  await page.setViewport({ width: 1500, height: 980, deviceScaleFactor: 1.5 });

  for (const job of jobs) {
    await page.goto("file:///" + path.join(root, job.file).replace(/\\/g, "/"), {
      waitUntil: "networkidle0",
    });
    await new Promise((resolve) => setTimeout(resolve, 2200));
    for (const name of job.screens) {
      const el = await page.$("#screen-" + name);
      await el.screenshot({ path: path.join(root, name + job.suffix + ".png") });
    }
    if (job.file === "aura-apple.html") {
      await page.click("#collapse-btn");
      await new Promise((resolve) => setTimeout(resolve, 700));
      const el = await page.$("#screen-work");
      await el.screenshot({ path: path.join(root, "work-apple-collapsed.png") });
      await page.click("#expand-btn");
      await new Promise((resolve) => setTimeout(resolve, 500));
      await page.click("#export-toggle");
      await new Promise((resolve) => setTimeout(resolve, 350));
      await el.screenshot({ path: path.join(root, "work-apple-export.png") });
    }
  }
  console.log("shots ok");
  await browser.close();
})();
