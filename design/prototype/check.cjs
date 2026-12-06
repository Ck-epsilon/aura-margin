// 原型验收：收起状态持久化 / 悬浮提示 / 导出方式 / 行内 AI
// 用法（需要 puppeteer-core）：
//   $env:NODE_PATH = "$env:TEMP\aura-ui-check\node_modules"
//   node design/prototype/check.cjs
const puppeteer = require("puppeteer-core");
const path = require("path");

const root = path.resolve(__dirname);
const chrome = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

(async () => {
  const browser = await puppeteer.launch({
    executablePath: chrome,
    headless: true,
    args: ["--no-first-run"],
  });
  const page = await browser.newPage();
  await page.setViewport({ width: 1500, height: 980 });
  const errors = [];
  page.on("pageerror", (error) => errors.push(String(error.message)));
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });

  const url = "file:///" + path.join(root, "aura-apple.html").replace(/\\/g, "/");
  await page.goto(url, { waitUntil: "networkidle0" });
  await new Promise((resolve) => setTimeout(resolve, 900));

  const width = () =>
    page.evaluate(() => Math.round(document.querySelector(".sidebar").getBoundingClientRect().width));

  const initial = await width();
  const tips = await page.$$eval("[data-tip]", (nodes) => nodes.length);

  await page.click("#collapse-btn");
  await new Promise((resolve) => setTimeout(resolve, 800));
  const collapsed = await width();
  const stored = await page.evaluate(() => {
    try { return localStorage.getItem("aura.sidebarCollapsed"); } catch (error) { return "unavailable"; }
  });

  await page.reload({ waitUntil: "networkidle0" });
  await new Promise((resolve) => setTimeout(resolve, 900));
  const persisted = await width();
  const expandVisible = await page.evaluate(() => {
    const rail = document.querySelector(".rail-top");
    return Boolean(rail) && getComputedStyle(rail).display !== "none";
  });

  await page.click("#expand-btn");
  await new Promise((resolve) => setTimeout(resolve, 700));
  await page.click("#export-toggle");
  await new Promise((resolve) => setTimeout(resolve, 300));
  const options = await page.$$eval("#export-menu [data-export-mode]", (nodes) => nodes.map((n) => n.dataset.exportMode));
  await page.click('[data-export-mode="bilingual"]');
  await new Promise((resolve) => setTimeout(resolve, 500));
  const exportState = await page.evaluate(() => ({
    stored: localStorage.getItem("aura.exportMode"),
    label: document.getElementById("export-btn").textContent.trim(),
    menuHidden: document.getElementById("export-menu").hidden,
  }));

  await page.click("[data-ai]");
  await new Promise((resolve) => setTimeout(resolve, 1400));
  const inlineFilled = await page.evaluate(() =>
    [...document.querySelectorAll(".tgt")].some((node) => node.textContent.includes("产品手册"))
  );

  const result = {
    initial,
    collapsed,
    persisted,
    expandVisible,
    tips,
    exportOptions: options,
    exportState,
    inlineFilled,
    errors,
  };
  console.log(JSON.stringify(result, null, 2));

  assert(initial > 200, "初始侧栏宽度不对");
  assert(collapsed === 64, `收起后应为 64px，实际 ${collapsed}`);
  assert(stored === "1", `收起状态没有写入 localStorage：${stored}`);
  assert(persisted === 64, `刷新后没有保持收起：${persisted}`);
  assert(expandVisible, "收起后展开按钮不可见");
  assert(tips >= 8, `悬浮提示太少：${tips}`);
  assert(options.includes("translation") && options.includes("bilingual"), "导出方式缺项");
  assert(exportState.stored === "bilingual", "导出方式没有记住");
  assert(exportState.label.includes("对照"), "导出按钮没有反映当前方式");
  assert(inlineFilled, "行内 AI 没有填入译文");
  assert(errors.length === 0, `控制台报错：${errors.join(" | ")}`);

  await browser.close();
  console.log("check ok");
})().catch((error) => {
  console.error("check failed:", error.message);
  process.exit(1);
});
