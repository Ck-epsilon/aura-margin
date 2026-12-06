// UI 验收脚本：分页、文档栏单行、双栏预览、快捷键弹层。
// 用法（需要 puppeteer-core）：
//   NODE_PATH=<有 puppeteer-core 的 node_modules> node tools/verify/paging.cjs http://127.0.0.1:17860
const puppeteer = require("puppeteer-core");

(async () => {
  const url = process.argv[2] || "http://127.0.0.1:17860";
  const browser = await puppeteer.launch({
    executablePath: "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
    headless: true,
    args: ["--no-first-run", "--no-default-browser-check"],
  });
  const page = await browser.newPage();
  await page.setViewport({ width: 1440, height: 900 });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e.message)));
  await page.goto(url, { waitUntil: "networkidle0" });
  await page.waitForSelector("#job-list .job-row", { timeout: 15000 });

  await page.evaluate(async () => { state.jobsLimit = 2; await loadJobs(); });
  const shown = await page.evaluate(() => document.querySelectorAll("#job-list .job-row").length);
  const hasMore = await page.evaluate(() => Boolean(document.querySelector(".load-more")));
  await page.evaluate(() => document.querySelector(".load-more")?.click());
  await new Promise((r) => setTimeout(r, 800));
  const afterMore = await page.evaluate(() => document.querySelectorAll("#job-list .job-row").length);

  await page.evaluate(() => {
    const rows = [...document.querySelectorAll("#job-list .job-row .job")];
    rows.find((row) => row.textContent.includes("测试")).click();
  });
  await page.waitForSelector(".segment", { timeout: 20000 });
  await new Promise((r) => setTimeout(r, 300));

  const docbarRows = await page.evaluate(() => {
    const items = [...document.querySelectorAll(".docbar-actions > button, .docbar-actions > label, .docbar-actions > .menu, .docbar-actions > .counts, .docbar-actions > .density, .docbar-actions > .spacer")]
      .filter((el) => el.getBoundingClientRect().width > 0);
    const centers = items.map((el) => {
      const rect = el.getBoundingClientRect();
      return rect.top + rect.height / 2;
    });
    return Math.round(Math.max(...centers) - Math.min(...centers));
  });

  await page.evaluate(() => document.querySelector('#view-switch button[data-view="preview"]').click());
  await page.waitForSelector(".preview-pair", { timeout: 15000 });
  const preview = await page.evaluate(() => ({
    columns: document.querySelectorAll(".preview-columns > div").length,
    pairs: document.querySelectorAll(".preview-pair").length,
    columnTops: (() => {
      const pair = document.querySelector(".preview-pair");
      if (!pair) return -1;
      const [a, b] = [...pair.children].map((el) => Math.round(el.getBoundingClientRect().top));
      return a === b ? 0 : Math.abs(a - b);
    })(),
  }));

  await page.evaluate(() => document.getElementById("shortcuts-btn").click());
  const shortcutsOpen = await page.evaluate(() => document.getElementById("shortcuts-dialog").open);
  await page.evaluate(() => document.getElementById("shortcuts-close").click());
  await page.screenshot({ path: process.argv[3] || "ui-verify.png" });

  await page.evaluate(() => {
    document.querySelector("details.advanced").open = true;
    document.getElementById("mail-config").open = true;
    const select = document.getElementById("mail-provider");
    select.value = "outlook";
    select.dispatchEvent(new Event("change"));
  });
  await new Promise((r) => setTimeout(r, 300));
  await page.evaluate(() => document.getElementById("mail-register-state").click());
  const mail = await page.evaluate(() => {
    const dialog = document.getElementById("register-dialog");
    const clientId = document.getElementById("mail-client-id");
    return {
      dialogOpen: dialog.open,
      clientIdInsideDialog: dialog.contains(clientId),
      staleOauthButton: Boolean(document.getElementById("oauth-start")),
      folderField: Boolean(document.getElementById("mail-folder")),
      recentBox: Boolean(document.getElementById("mail-recent")),
      termFolderButton: Boolean(document.getElementById("term-import-dir-btn")),
    };
  });
  await page.screenshot({ path: process.argv[4] || "ui-verify-dialog.png" });

  const result = {
    jobs: { shown, hasMore, afterMore },
    docbarRows,
    preview,
    shortcutsOpen,
    mail,
    errors,
    pass:
      shown === 2 && hasMore && afterMore === 4 &&
      docbarRows <= 10 &&
      preview.columns === 2 && preview.pairs > 0 && preview.columnTops === 0 &&
      shortcutsOpen &&
      mail.dialogOpen && mail.clientIdInsideDialog && !mail.staleOauthButton &&
      mail.folderField && mail.recentBox && mail.termFolderButton &&
      errors.length === 0,
  };
  console.log(JSON.stringify(result, null, 2));
  await browser.close();
})();
