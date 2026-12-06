// 原型截图：三版六屏 + Apple 版收起/导出/导出中/完成/AI 各状态
// 用法（需要 puppeteer-core）：
//   $env:NODE_PATH = "$env:TEMP\aura-ui-check\node_modules"
//   node design/prototype/shot.cjs
const puppeteer = require("puppeteer-core");
const path = require("path");

const root = path.resolve(__dirname);
const chrome = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

const jobs = [
  { file: "aura.html", suffix: "", screens: ["work", "tasks", "settings"] },
  { file: "aura-skeuo.html", suffix: "-skeuo", screens: ["work", "tasks", "settings"] },
  { file: "aura-apple.html", suffix: "-apple", screens: ["work", "tasks", "settings", "done", "activity", "delivery", "license"] },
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
    await wait(2200);
    for (const name of job.screens) {
      const el = await page.$("#screen-" + name);
      await el.screenshot({ path: path.join(root, name + job.suffix + ".png") });
    }
    if (job.file === "aura-apple.html") {
      const shot = async (name) => {
        const el = await page.$("#screen-work");
        await el.screenshot({ path: path.join(root, name + ".png") });
      };

      await page.click("#collapse-btn");
      await wait(750);
      await shot("work-apple-collapsed");
      await page.click("#expand-btn");
      await wait(650);

      await page.click("#export-toggle");
      await wait(350);
      await shot("work-apple-export");
      await page.click('[data-export-mode="bilingual"]');
      await wait(520);
      await shot("work-apple-exporting");
      await wait(1450);
      await shot("work-apple-exported");
      await wait(3000);

      await page.click("[data-ai]");
      await wait(220);
      await shot("work-apple-ai-reading");
      await wait(720);
      await shot("work-apple-ai-translating");
      await wait(1200);
      await shot("work-apple-ai-done");
    }
  }
  console.log("shots ok");
  await browser.close();
})();
