/**
 * Runs the built app in a real browser. Any console message, failed request or sideways
 * scrolling fails the run.
 *
 *   node e2e/run.mjs            needs `npm run web:build`, Playwright with Chromium, and
 *                               PYTHON pointing at an environment with the API's packages
 *   node e2e/run.mjs _site /ibkr-portfolio-analyzer
 *                               checks the online demo made by scripts/build_pages.py
 */
import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { extname, join, normalize } from "node:path";

const { chromium } = createRequire(import.meta.url)("playwright");
const API = join(import.meta.dirname, "../../api");
const PYTHON = process.env.PYTHON ?? "python";
const SHOTS = process.env.SCREENSHOTS;
const PAGES = ["/", "/performance/", "/holdings/", "/security/?symbol=NVDA", "/risk/", "/income/", "/taxes/", "/trades/", "/rebalance/", "/watchlist/", "/assistant/", "/settings/"];
const VIEWS = {
  desktop: { width: 1280, height: 900, colorScheme: "light", lang: "en" },
  "dark-zh": { width: 1440, height: 900, colorScheme: "dark", lang: "zh" },
  phone: { width: 390, height: 844, colorScheme: "light", lang: "en" },
};

async function startApp(port, ...options) {
  const child = spawn(PYTHON, ["-m", "app", "--no-browser", "--port", String(port), ...options], { cwd: API, stdio: ["ignore", "pipe", "inherit"], env: { ...process.env, PYTHONPATH: API } });
  let output = "";
  const url = await new Promise((resolve, reject) => {
    child.stdout.on("data", (chunk) => {
      output += chunk;
      const found = /http:\/\/\S+/.exec(output);
      if (found) resolve(found[0]);
    });
    child.on("exit", (code) => reject(new Error(`The app stopped with code ${code}: ${output}`)));
  });
  for (let attempt = 0; ; attempt += 1) {
    if (await fetch(new URL("/", url)).then(() => true, () => false)) break;
    assert.ok(attempt < 200, "The app did not start");
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  return { url, stop: () => child.kill("SIGINT") };
}

const problems = [];

/** `expected` lists parts of messages that a step causes on purpose. */
async function openPage(context, where, expected = []) {
  const page = await context.newPage();
  const report = (text) => expected.some((part) => text.includes(part)) || problems.push(`${where()}: ${text}`);
  page.on("console", (message) => ["error", "warning"].includes(message.type()) && report(message.text()));
  page.on("pageerror", (error) => report(error.message));
  page.on("requestfailed", (request) => request.failure()?.errorText !== "net::ERR_ABORTED" && report(`${request.url()} failed`));
  page.on("response", (response) => response.status() >= 400 && report(`${response.status()} ${response.url()}`));
  page.on("request", (request) => ["127.0.0.1", "localhost"].includes(new URL(request.url()).hostname) || report(`left this computer: ${request.url()}`));
  return page;
}

async function settled(page) {
  await page.waitForLoadState("networkidle");
  await page.waitForFunction(() => document.querySelector("h1") && !document.querySelector(".skeleton"), null, { timeout: 30_000 });
}

async function crawl(browser, base) {
  await Promise.all(
    Object.entries(VIEWS).map(async ([name, { width, height, colorScheme, lang }]) => {
      const context = await browser.newContext({ viewport: { width, height }, colorScheme, hasTouch: name === "phone", isMobile: name === "phone", deviceScaleFactor: SHOTS ? 2 : 1 });
      await context.addInitScript((value) => localStorage.setItem("portfolio-analyzer", JSON.stringify({ lang: value })), lang);
      let path = "/";
      const page = await openPage(context, () => `${name} ${path}`);
      for (path of PAGES) {
        await page.goto(base + path.slice(1));
        await settled(page);
        const extra = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
        if (extra > 0) problems.push(`${name} ${path}: ${extra}px wider than the screen`);
        if (SHOTS) await page.screenshot({ path: join(SHOTS, `${name}-${path.replace(/\W+/g, "-").replace(/^-|-$/g, "") || "overview"}.png`), fullPage: true });
      }
      await context.close();
    }),
  );
}

async function interact(browser, base) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  let step = "start";
  const page = await openPage(context, () => step);
  await page.goto(base);
  await settled(page);

  step = "links change the page without reloading it";
  await page.evaluate(() => Object.assign(window, { marker: 1 }));
  await page.getByRole("navigation", { name: "Pages" }).getByRole("link", { name: "Performance" }).click();
  await page.getByRole("heading", { level: 1, name: "Performance" }).waitFor();
  assert.equal(await page.evaluate(() => window.marker), 1);
  await settled(page);

  step = "chart tooltip and table";
  await page.getByRole("img", { name: "Cumulative return over time" }).hover();
  await page.locator("section", { hasText: "Cumulative return" }).locator(".shadow-pop").waitFor();
  await page.getByRole("button", { name: "Show as table" }).first().click();
  await page.getByRole("columnheader", { name: "SPY" }).first().waitFor();

  step = "report download";
  await page.getByRole("button", { name: "Report" }).click();
  const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Save report" }).click()]);
  assert.equal(file.suggestedFilename(), "portfolio-report.html");

  step = "command palette";
  await page.keyboard.press("Control+k");
  await page.getByRole("combobox", { name: "" }).last().fill("nvid");
  await page.keyboard.press("Enter");
  await page.getByRole("heading", { level: 1, name: "NVDA" }).waitFor();
  await settled(page);

  step = "note";
  await page.getByRole("textbox", { name: "Why I own it" }).fill("Data centers keep growing.");
  await page.getByRole("button", { name: "Save" }).click();
  await page.waitForFunction(() => [...document.querySelectorAll("button")].some((button) => button.textContent === "Save" && button.disabled));

  step = "hidden amounts";
  await page.goto(base);
  await settled(page);
  await page.getByRole("button", { name: "Hide amounts" }).click();
  assert.doesNotMatch(await page.locator("main").innerText(), /\$\d/);
  await page.getByRole("button", { name: "Hide amounts" }).click();
  assert.match(await page.locator("main").innerText(), /\$\d/);

  step = "account and language";
  await page.getByRole("combobox", { name: "Account" }).selectOption({ label: "Demo Canadian Cash · CAD" });
  await page.getByText(/CA\$\d/).first().waitFor();
  await page.getByRole("button", { name: "切换到中文" }).click();
  await page.getByText("组合价值").waitFor();
  await page.getByRole("button", { name: "Switch to English" }).click();

  step = "rebalance";
  await page.goto(`${base}rebalance/`);
  await settled(page);
  await page.getByText("Nothing to do").waitFor();
  await page.getByRole("spinbutton", { name: "New money to invest" }).fill("5000");
  await page.getByText(/^\d+ trades$/).waitFor();
  await page.getByRole("button", { name: "Equal weights" }).click();
  await page.getByText(/^Sell \d/).first().waitFor();
  await page.getByRole("button", { name: "Save targets" }).click();
  await page.getByRole("button", { name: "Saved" }).waitFor();

  step = "watchlist";
  await page.goto(`${base}watchlist/`);
  await settled(page);
  await page.getByRole("textbox", { name: "Ticker" }).fill("cost");
  await page.getByRole("spinbutton", { name: "Buy below" }).fill("100000");
  await page.getByRole("button", { name: "Add" }).click();
  await page.getByText("reached").waitFor();
  await page.getByRole("button", { name: "Remove COST" }).click();
  await page.getByRole("button", { name: "Remove COST" }).waitFor({ state: "detached" });

  step = "assistant";
  await page.goto(`${base}assistant/`);
  await settled(page);
  await page.getByRole("button", { name: "What are my biggest risks?" }).click();
  await page.getByRole("heading", { name: "Risk", level: 3 }).waitFor();
  await context.close();
}

/** A new user: sign in with the start link, import a Flex report, look around, delete it again. */
async function ownData(browser, folder) {
  const flex = join(folder, "flex.xml");
  const made = spawnSync(PYTHON, ["-c", "import sys; from app.services.demo.flex_export import demo_flex_xml; open(sys.argv[1], 'w', encoding='utf-8').write(demo_flex_xml())", flex], { cwd: API, stdio: "inherit" });
  assert.equal(made.status, 0);
  writeFileSync(join(folder, "wrong.xml"), "<html>not a statement</html>");
  const app = await startApp(Number(process.env.PORT ?? 8461) + 1, "--data-dir", join(folder, "data"));
  try {
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    let step = "without the start link";
    // Without an account these are the right answers, and prices cannot be fetched in a test.
    const page = await openPage(context, () => step, ["status of 401", "401 ", "status of 503", "503 ", "status of 422", "422 "]);
    await page.goto(new URL("/", app.url).href);
    assert.match(await page.locator("body").innerText(), /start link/);

    step = "welcome";
    await page.goto(app.url);
    await page.getByRole("heading", { name: "Connect your Interactive Brokers account" }).waitFor();
    assert.ok(!page.url().includes("token"), "the token stays in the address bar");

    step = "wrong file";
    const input = page.locator("#flex-file");
    await input.setInputFiles(join(folder, "wrong.xml"));
    await page.getByRole("alert").first().waitFor();

    step = "import";
    await input.setInputFiles(flex);
    await page.getByText("Portfolio value").first().waitFor({ timeout: 60_000 });
    await page.getByRole("combobox", { name: "Account" }).waitFor();
    assert.equal(await page.getByText("Demo data").count(), 0);
    for (const path of PAGES) {
      step = `own data ${path}`;
      await page.goto(new URL(path, app.url).href);
      await settled(page);
    }
    step = "checked against IBKR";
    await page.goto(new URL("/performance/", app.url).href);
    await page.getByRole("combobox", { name: "Account" }).selectOption({ index: 1 });
    await page.getByText("Checked against IBKR").waitFor();

    step = "backup and deletion";
    await page.goto(new URL("/settings/", app.url).href);
    await settled(page);
    await page.getByText(/^\w{3} \d+, 20\d\d – \w{3} \d+, 20\d\d$/).first().waitFor();
    await page.getByLabel("Passphrase").fill("correct horse battery");
    await page.getByRole("button", { name: "Create backup" }).click();
    await page.getByText(/\.zip\.paeb1/).waitFor();
    await page.getByRole("button", { name: "Delete", exact: true }).click();
    await page.getByRole("button", { name: "Delete all imported data" }).click();
    await page.getByRole("button", { name: "Open the demo portfolio" }).click();
    await page.getByRole("button", { name: "Leave the demo" }).waitFor();
    await context.close();
  } finally {
    app.stop();
  }
}

/** Serves a folder the way GitHub Pages does. */
async function serve(folder, basePath) {
  const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml", ".txt": "text/plain" };
  const server = createServer((request, response) => {
    const path = decodeURIComponent(new URL(request.url, "http://x").pathname);
    let file = path.startsWith(`${basePath}/`) ? join(folder, normalize(path.slice(basePath.length))) : "";
    if (file && existsSync(file) && statSync(file).isDirectory()) file = join(file, "index.html");
    const found = Boolean(file) && existsSync(file);
    response.writeHead(found ? 200 : 404, { "Content-Type": `${types[extname(file)] ?? "application/octet-stream"}; charset=utf-8` });
    response.end(readFileSync(found ? file : join(folder, "404.html")));
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  return { url: `http://127.0.0.1:${server.address().port}${basePath}/`, stop: () => server.close() };
}

async function onlineDemo(browser, base) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  let step = "start";
  const page = await openPage(context, () => `online demo, ${step}`);
  await page.goto(base);
  await settled(page);
  const menu = page.getByRole("navigation", { name: "Pages" });
  for (const account of ["All accounts", "Demo US Margin · USD", "Demo Canadian Cash · CAD"]) {
    await page.getByRole("combobox", { name: "Account" }).selectOption({ label: account });
    for (const name of ["Performance", "Holdings", "Risk", "Income", "Taxes", "Trades", "Watchlist", "Rebalance", "Settings", "Overview"]) {
      step = `${account}, ${name}`;
      await menu.getByRole("link", { name }).click();
      if (name !== "Overview") await page.getByRole("heading", { level: 1, name }).waitFor();
      await settled(page);
      if (name === "Overview" || name === "Performance") {
        for (const period of await page.getByRole("radiogroup", { name: "Period" }).first().getByRole("radio").all()) {
          await period.click();
          await settled(page);
        }
      }
      if (name === "Holdings" || name === "Trades") {
        const links = page.locator('main a[href*="/security/"]');
        const count = await links.count();
        assert.ok(count > 0);
        for (let index = 0; index < count; index += 1) {
          step = `${account}, ${name}, link ${index}`;
          await links.nth(index).click();
          await page.getByText("Fundamentals", { exact: true }).waitFor();
          await page.goBack();
          await links.first().waitFor();
        }
      }
    }
  }
  step = "report";
  await menu.getByRole("link", { name: "Performance" }).click();
  await page.getByRole("button", { name: "Report" }).click();
  await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Save report" }).click()]);
  for (const language of ["en", "zh"]) {
    step = `assistant, ${language}`;
    await page.evaluate((lang) => localStorage.setItem("portfolio-analyzer", JSON.stringify({ lang })), language);
    for (let index = 0; index < 5; index += 1) {
      await page.goto(`${base}assistant/`);
      await settled(page);
      await page.locator("main li button").nth(index).click();
      await page.locator(".prose-answer h3").first().waitFor();
    }
  }
  await context.close();
}

if (SHOTS) mkdirSync(SHOTS, { recursive: true });
const browser = await chromium.launch(process.env.CHROMIUM ? { executablePath: process.env.CHROMIUM } : {});
const [site, basePath = ""] = process.argv.slice(2);
if (site) {
  const server = await serve(site, basePath);
  try {
    await Promise.all([crawl(browser, server.url), onlineDemo(browser, server.url)]);
  } finally {
    server.stop();
    await browser.close();
  }
} else {
  const folder = mkdtempSync(join(tmpdir(), "portfolio-e2e-"));
  const demo = await startApp(Number(process.env.PORT ?? 8461), "--demo");
  try {
    await crawl(browser, demo.url);
    await Promise.all([interact(browser, demo.url), ownData(browser, folder)]);
  } finally {
    demo.stop();
    await browser.close();
    rmSync(folder, { recursive: true, force: true });
  }
}
assert.deepEqual([...new Set(problems)], []);
console.log(`No problems on ${PAGES.length} pages in ${Object.keys(VIEWS).length} views and in the main actions.`);
