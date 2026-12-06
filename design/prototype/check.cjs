// 原型验收：收起状态持久化 / 悬浮提示 / 导出方式 / 导出状态机 / AI 状态机
// 用法（需要 puppeteer-core）：
//   $env:NODE_PATH = "$env:TEMP\aura-ui-check\node_modules"
//   node design/prototype/check.cjs
const puppeteer = require("puppeteer-core");
const path = require("path");

const root = path.resolve(__dirname);
const chrome = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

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
  await wait(900);

  const width = () =>
    page.evaluate(() => Math.round(document.querySelector(".sidebar").getBoundingClientRect().width));

  const initial = await width();
  const tips = await page.$$eval("[data-tip]", (nodes) => nodes.length);

  await page.click("#collapse-btn");
  await wait(800);
  const collapsed = await width();
  const stored = await page.evaluate(() => {
    try { return localStorage.getItem("aura.sidebarCollapsed"); } catch (error) { return "unavailable"; }
  });

  await page.reload({ waitUntil: "networkidle0" });
  await wait(900);
  const persisted = await width();
  const expandVisible = await page.evaluate(() => {
    const rail = document.querySelector(".rail-top");
    return Boolean(rail) && getComputedStyle(rail).display !== "none";
  });

  await page.click("#expand-btn");
  await wait(700);
  await page.click("#export-toggle");
  await wait(300);
  const options = await page.$$eval("#export-menu [data-export-mode]", (nodes) => nodes.map((n) => n.dataset.exportMode));
  await page.click('[data-export-mode="bilingual"]');

  const hudAt = async () =>
    page.evaluate(() => {
      const hud = document.getElementById("export-hud");
      return {
        visible: !hud.hidden,
        step: hud.dataset.step || "",
        title: document.getElementById("hud-title").textContent,
        percent: document.getElementById("hud-pct").textContent,
      };
    });

  const exportStates = [];
  for (let index = 0; index < 24; index += 1) {
    const state = await hudAt();
    if (!exportStates.length || exportStates.at(-1).step !== state.step) {
      exportStates.push(state);
    }
    await wait(110);
  }
  await wait(1000);
  await wait(3000);
  const hudHidden = await page.evaluate(() => document.getElementById("export-hud").hidden);

  const exportState = await page.evaluate(() => ({
    stored: localStorage.getItem("aura.exportMode"),
    label: document.getElementById("export-btn").textContent.trim(),
  }));

  const aiState = () =>
    page.evaluate(() => {
      const row = [...document.querySelectorAll(".page .seg")].find((node) => node.dataset.aiState);
      return row ? row.dataset.aiState : "idle";
    });

  await page.click("[data-ai]");
  const aiStates = [await aiState()];
  await wait(430);
  aiStates.push(await aiState());
  await wait(700);
  aiStates.push(await aiState());
  await wait(900);
  aiStates.push(await aiState());
  await wait(1800);
  const inlineFilled = await page.evaluate(() =>
    [...document.querySelectorAll(".tgt")].some((node) => node.textContent.includes("产品手册"))
  );

  const license = await page.evaluate(() => ({
    plans: document.querySelectorAll("#screen-license .plan").length,
    warning: document.querySelector("#screen-license .warn-pill")?.textContent.trim() || "",
    auto: document.getElementById("auto-renew")?.checked,
  }));
  await page.click('#screen-license [data-plan="quarterly"]');
  const licenseNote = await page.evaluate(() => document.getElementById("plan-note").textContent.trim());
  const feedRows = await page.$$eval("#screen-activity .feed-row", (nodes) => nodes.length);
  const deliveryFiles = await page.$$eval("#screen-delivery .deliver-item", (nodes) => nodes.length);
  const deliveryManifest = await page.evaluate(
    () => document.querySelector("#screen-delivery .manifest")?.textContent.includes("manifest") ||
      document.querySelector("#screen-delivery .manifest")?.textContent.includes("job_id")
  );

  const result = {
    initial,
    collapsed,
    persisted,
    expandVisible,
    tips,
    exportOptions: options,
    exportStates,
    hudHidden,
    exportState,
    aiStates,
    inlineFilled,
    license,
    licenseNote,
    feedRows,
    deliveryFiles,
    deliveryManifest,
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
  assert(exportStates[0].step === "collect", `导出起始态不对：${exportStates[0].step}`);
  assert(exportStates.some((state) => state.step === "check"), "导出缺少检查中间态");
  assert(exportStates.some((state) => state.step === "write"), "导出缺少写文件中间态");
  assert(exportStates.at(-1).step === "done" && exportStates.at(-1).percent === "100%", "导出终态不对");
  assert(hudHidden, "导出完成后进度卡没有收起");
  assert(exportState.stored === "bilingual", "导出方式没有记住");
  assert(exportState.label.includes("对照"), "导出按钮没有反映当前方式");
  assert(aiStates[0] === "reading", `AI 起始态不对：${aiStates[0]}`);
  assert(aiStates.includes("translating") && aiStates.includes("writing") && aiStates.includes("done"), `AI 中间态不全：${aiStates}`);
  assert(inlineFilled, "AI 没有填入译文");
  assert(license.plans === 4, `授权方案数量不对：${license.plans}`);
  assert(license.warning.includes("3 天"), `临期提醒不对：${license.warning}`);
  assert(license.auto === true, "自动续购默认状态不对");
  assert(licenseNote.includes("季付"), `方案切换没有更新说明：${licenseNote}`);
  assert(feedRows >= 8, `活动流条目太少：${feedRows}`);
  assert(deliveryFiles >= 4, `交付包文件太少：${deliveryFiles}`);
  assert(deliveryManifest, "交付包缺少 manifest");
  assert(errors.length === 0, `控制台报错：${errors.join(" | ")}`);

  await browser.close();
  console.log("check ok");
})().catch((error) => {
  console.error("check failed:", error.message);
  process.exit(1);
});
