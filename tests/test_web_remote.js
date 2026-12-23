// Web apps with a TV remote: the browser extension, on awkward pages.
"use strict";
const { chromium } = require("playwright");
const assert = require("assert");
const fs = require("fs"), os = require("os"), path = require("path"), http = require("http");
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

const cell = (n) => `<div class=card onclick="log('card${n}')">Film ${n}</div>`;
const PAGES = {
  "/": `<style>.card{display:inline-block;width:200px;height:120px;margin:10px;background:#357;cursor:pointer}</style>
    <h1>Films</h1><nav><a id=a1 href="/two">Deux</a> <button id=b1 onclick="log('b1')">Un</button></nav>
    <div>${[1, 2, 3, 4].map(cell).join("")}</div><div>${[5, 6, 7, 8].map(cell).join("")}</div>
    <div style="height:900px"></div><button id=far onclick="log('far')">Loin</button>`,
  "/two": `<button id=x>Page deux</button>`,
  "/dialog": `<button id=under onclick="log('under')" style="margin:300px 600px">Dessous</button>
    <div style="position:fixed;inset:0;background:#0009"><div style="margin:200px auto;width:400px;background:#fff">
    <button id=no onclick="log('no')">Refuser</button> <button id=yes onclick="log('yes')">Accepter</button></div></div>`,
  "/frame": `<button id=top onclick="log('top')">Haut</button><br><iframe src="/inner" width=600 height=200></iframe><br><button id=low onclick="log('low')">Bas</button>`,
  "/inner": `<button onclick="parent.log('consent')">J'accepte</button>`,
  "/shadow": `<my-banner></my-banner><script>customElements.define("my-banner",class extends HTMLElement{constructor(){super();
    const r=this.attachShadow({mode:"closed"});r.innerHTML="<button>OK</button>";r.firstChild.onclick=()=>log("shadow")}})</script>`,
  "/login": `<form onsubmit="log('sent:'+u.value+':'+p.value);return false"><input id=u name=u placeholder=Email><br><br><input id=p type=password><button>Entrer</button></form>`,
  "/video": `<style>body{margin:0}</style><video id=v style="width:100vw;height:100vh" muted loop></video><button id=cc style="position:fixed;bottom:20px;left:20px" onclick="log('cc')">CC</button>`,
};
const LOG = "<script>window.logged=[];function log(x){logged.push(x)}</script>";

async function main() {
  const root = path.join(__dirname, "..");
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "plumetv-webnav-"));
  const ext = path.join(dir, "ext");
  fs.cpSync(path.join(root, "system/webnav"), ext, { recursive: true });
  const boards = JSON.parse(fs.readFileSync(path.join(root, "shell/keyboards.json")));
  fs.writeFileSync(path.join(ext, "config.js"), `const PLUME=${JSON.stringify({ layout: boards.layouts.fr, symbols: boards.symbols, again: "Encore", pointer: "Pointeur", buttons: "Boutons", hello: "Bonjour" })};`);
  const site = http.createServer((q, r) => {
    r.setHeader("content-type", "text/html; charset=utf-8");
    // A strict policy, as large services have.
    r.setHeader("content-security-policy", "style-src 'unsafe-inline'; script-src 'unsafe-inline'; default-src 'self' blob:");
    r.end("<!doctype html>" + LOG + (PAGES[q.url] || ""));
  }).listen(0);
  const base = `http://127.0.0.1:${site.address().port}`;
  const browser = await chromium.launchPersistentContext(path.join(dir, "profile"), {
    channel: "chromium", viewport: { width: 1280, height: 720 },
    args: [`--disable-extensions-except=${ext}`, `--load-extension=${ext}`, "--autoplay-policy=no-user-gesture-required"],
  });
  let failed = 0;
  const test = async (name, url, run) => {
    const page = await browser.newPage();
    const keys = async (...all) => { for (const k of all) {
      if (/^F1[34]$/.test(k)) {  // not in Playwright's list
        const cdp = await browser.newCDPSession(page);
        for (const type of ["rawKeyDown", "keyUp"]) await cdp.send("Input.dispatchKeyEvent", { type, key: k, code: k, windowsVirtualKeyCode: 111 + +k.slice(1) });
      } else await page.keyboard.press(k);
      await wait(130);
    } };
    const logged = () => page.evaluate(() => window.logged.join());
    try { await page.goto(base + url); await wait(200); await run(page, keys, logged); console.log(`ok   ${name}`); }
    catch (e) { failed++; console.log(`FAIL ${name}: ${e.message}`); await page.screenshot({ path: path.join(dir, "fail.png") }); }
    await page.close();
  };

  await test("arrows reach clickable <div>s and OK opens them", "/", async (p, keys, logged) => {
    await keys("ArrowDown", "Enter", "ArrowRight", "Enter", "ArrowDown", "Enter");
    assert.match(await logged(), /^card\d,card\d,card\d$/);
    const [a, b, c] = (await logged()).split(",").map((x) => +x.slice(4));
    assert.equal(b, a + 1); assert.equal(c, b + 4);
    if (process.env.SHOT) await p.screenshot({ path: process.env.SHOT });
  });
  await test("the page scrolls to what is further down", "/", async (p, keys, logged) => {
    await keys(...Array(8).fill("ArrowDown"), "Enter");
    assert.match(await logged(), /far/);
  });
  await test("Back returns to the previous page", "/", async (p, keys) => {
    await p.click("#a1"); await p.waitForSelector("#x"); await wait(150);
    await keys("Escape"); await p.waitForSelector("#a1");
  });
  await test("a dialog keeps the selection", "/dialog", async (p, keys, logged) => {
    await keys("ArrowDown", "ArrowDown", "ArrowRight", "ArrowDown", "Enter");
    assert.equal(await logged(), "yes");
  });
  await test("consent frames can be entered and left", "/frame", async (p, keys, logged) => {
    await keys("ArrowDown", "Enter", "ArrowDown", "Enter");
    assert.equal(await logged(), "consent,low");
  });
  await test("closed components are seen", "/shadow", async (p, keys, logged) => {
    await keys("ArrowDown", "Enter");
    assert.equal(await logged(), "shadow");
  });
  await test("the keyboard fills a form", "/login", async (p, keys, logged) => {
    await keys("ArrowDown", "Enter", "Enter", "ArrowRight", "Enter");   // a, z
    if (process.env.SHOT) await p.screenshot({ path: process.env.SHOT + ".board.png" });
    await p.keyboard.type("@b.c");                                       // from the phone
    await keys("Escape", "ArrowDown", "Enter");
    await p.keyboard.type("secret");
    await keys(...Array(4).fill("ArrowDown"), "ArrowLeft", "Enter");   // the check mark
    assert.match(await logged(), /^sent:az@b\.c:secret/);
  });
  await test("OK pauses a full page video, arrows show the controls", "/video", async (p, keys, logged) => {
    await p.evaluate(async () => {
      const c = document.createElement("canvas"); c.width = c.height = 64;
      const x = c.getContext("2d"); setInterval(() => { x.fillStyle = `hsl(${Date.now() % 360},50%,50%)`; x.fillRect(0, 0, 64, 64); }, 40);
      v.srcObject = c.captureStream(25); await v.play();
    });
    await wait(300);
    await keys("Enter"); assert.equal(await p.evaluate(() => v.paused), true);
    await keys("Enter"); assert.equal(await p.evaluate(() => v.paused), false);
    await keys("ArrowDown"); await wait(200); await keys("Enter");
    assert.equal(await logged(), "cc");
  });
  await test("Menu gives the arrows back to the pointer", "/", async (p, keys, logged) => {
    await keys("ArrowDown", "F13", "ArrowDown", "Enter");
    await wait(150);
    assert.equal(await logged(), "", "the extension left the keys alone");
    const before = await logged();
    await keys("F14", "ArrowDown", "Enter");
    assert.notEqual(await logged(), before);
  });
  await browser.close();
  site.close();
  fs.rmSync(dir, { recursive: true, force: true });
  process.exit(failed ? 1 : 0);
}
main().catch((e) => { console.error(e); process.exit(1); });
