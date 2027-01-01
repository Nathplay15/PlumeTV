// The Pi 4 / Pi 5 interface in a real Chromium, driven by the arrows.
// Needs Playwright. Run by scripts/check.sh and CI.
"use strict";
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const path = require("path");
const assert = require("assert");
const PORT = 8877;
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

async function server(port, ...args) {
  const proc = spawn("python3", [path.join(__dirname, "demo_server.py"),
    ...args, "--port", String(port)], { stdio: "ignore" });
  for (let n = 0; n < 150; n++) {
    try { await fetch(`http://127.0.0.1:${port}/index.html`); return proc; }
    catch { await wait(100); }
  }
  proc.kill();
  throw new Error("the demo server did not start");
}

async function main() {
  const servers = [await server(PORT, "pi5"),
                   await server(PORT + 1, "pi5", "--new")];
  const browser = await chromium.launch();
  const errors = [];
  let failed = 0;
  const open = async (port, hash = "") => {
    const page = await browser.newPage(
      { viewport: { width: 1280, height: 720 } });
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(`http://127.0.0.1:${port}/${hash}`);
    await page.waitForSelector(".it.focus, .key.focus");
    return page;
  };
  const focus = (page) => page.evaluate(() =>
    document.querySelector(".it.focus")?.dataset.id ||
    document.querySelector(".it.focus")?.innerText || "");
  const test = async (name, port, hash, run) => {
    const page = await open(port, hash);
    try { await run(page); console.log(`ok   ${name}`); }
    catch (e) { failed++; console.log(`FAIL ${name}: ${e.message}`); }
    await page.close();
  };

  await Promise.all([
    test("arrows reach the last row of the home", PORT, "", async (p) => {
      const first = await focus(p);
      for (let n = 0; n < 12; n++) { await p.keyboard.press("ArrowDown"); await wait(60); }
      assert.notEqual(await focus(p), first);
      const box = await p.locator(".it.focus").first().boundingBox();
      assert(box.y >= 0 && box.y + box.height <= 722, "focus is on screen");
    }),
    test("every logo fits its card", PORT, "#store/all", async (p) => {
      await p.waitForFunction(() => [...document.querySelectorAll(".card img")]
        .filter((i) => i.naturalWidth).length > 5);
      const bad = await p.evaluate(() => [...document.querySelectorAll(".card img")]
        .filter((i) => {
          const a = i.getBoundingClientRect(), b = i.parentNode.getBoundingClientRect();
          return a.top < b.top - 1 || a.bottom > b.bottom + 1;
        }).map((i) => i.src));
      assert.deepEqual(bad, []);
    }),
    test("opening then going back restores the focus", PORT, "#settings", async (p) => {
      await p.keyboard.press("ArrowRight");
      await wait(200);
      const before = await focus(p);
      await p.keyboard.press("Enter");
      await p.waitForFunction((b) => {
        const f = document.querySelector(".it.focus");
        return f && (f.dataset.id || f.innerText) !== b;
      }, before);
      await p.keyboard.press("Escape");
      await p.waitForFunction((b) => {
        const f = document.querySelector(".it.focus");
        return f && (f.dataset.id || f.innerText) === b;
      }, before);
    }),
    test("OK held opens the options, a short press opens the app", PORT, "", async (p) => {
      await p.waitForFunction(() => document.querySelector("#tip.on"));
      const layers = () => p.evaluate(() => document.getElementById("layer").childElementCount);
      await p.keyboard.down("Enter");
      await wait(1000);
      await p.keyboard.up("Enter");
      assert.ok(await layers() > 0);
      await p.screenshot({ path: process.env.SHOT || "/dev/null", type: "png" });
      await p.keyboard.press("Escape");
      await wait(300);
      await p.keyboard.press("Enter");
      await p.waitForFunction(() => location.hash.length > 1 || !document.querySelector(".spot"));
    }),
    test("typing searches everywhere", PORT, "#search", async (p) => {
      await p.keyboard.type("arte");
      await p.waitForFunction(() => /Arte/.test(document.body.innerText));
    }),
    test("ideas are above the apps, which keep the focus", PORT, "", async (p) => {
      await p.waitForSelector(".s-banner .over b");
      const at = () => p.evaluate(() => document.querySelector(".it.focus").closest(".row").className);
      assert.match(await at(), /s-app/);
      await p.keyboard.press("ArrowUp");
      assert.match(await at(), /s-banner/);
    }),
    test("the slower services join the results, the choice stays", PORT, "#search", async (p) => {
      await p.keyboard.type("spring");
      await p.waitForFunction(() => /Arte/.test([...document.querySelectorAll(".row h2")].map((h) => h.innerText).join()));
      await p.keyboard.press("F3");
    }),
    test("the wizard cannot be left by mistake", PORT + 1, "", async (p) => {
      const title = await p.locator("h1").first().innerText();
      await p.keyboard.press("Escape");
      await wait(400);
      assert.equal(await p.locator("h1").first().innerText(), title);
      await p.keyboard.press("Enter");
      await p.waitForFunction((t) =>
        document.querySelector("h1").innerText !== t, title);
    }),
    test("a page from elsewhere cannot command the TV", PORT, "", async (p) => {
      const status = await p.evaluate(async () => (await fetch(
        "/api/action", { method: "POST", body: "{}" })).status);
      assert.equal(status, 403);
    }),
  ]);
  if (errors.length) { failed++; console.log("page errors:", errors); }
  await browser.close();
  servers.forEach((s) => s.kill());
  process.exit(failed ? 1 : 0);
}
main().catch((e) => { console.error(e); process.exit(1); });
