// Web sites with a TV remote. Arrows go from button to button, OK clicks,
// a keyboard appears for text, Back goes back. While a video fills the
// screen: OK pauses, left/right seek, up/down bring the controls.
// PLUME (config.js, written by the core) has the keyboard and the texts.
"use strict";
(() => {
  const TOP = window === window.top;
  const WAYS = { ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right" };
  const CLICKABLE = "a[href],button,input:not([type=hidden]),select,textarea,summary,video[controls],[contenteditable=''],[contenteditable=true],[onclick],[tabindex]:not([tabindex='-1'])," +
    ["button", "link", "tab", "menuitem", "option", "checkbox", "radio", "switch", "slider", "textbox", "combobox", "searchbox"].map((r) => `[role=${r}]`).join();
  const TYPED = /^(text|search|email|password|tel|url|number|date|)$/;
  let pointer = false, current = null, ringEnd = 0, board = null, leaving = 0, retry = 0;

  // -- drawing: a closed shadow tree the page can neither style nor read ----
  let host, root, ring, hint;
  function stage() {
    const home = document.fullscreenElement && !/^(VIDEO|IFRAME)$/.test(document.fullscreenElement.tagName) ? document.fullscreenElement : document.documentElement;
    if (host) { if (host.parentNode !== home) home.append(host); return; }
    host = document.createElement("plume-tv");
    host.style.cssText = "all:initial!important;position:fixed!important;inset:0!important;z-index:2147483647!important;pointer-events:none!important;display:block!important";
    root = host.attachShadow({ mode: "closed" });
    const css = new CSSStyleSheet();
    css.replaceSync(`
      * { box-sizing: border-box; font-family: Outfit, "Noto Sans", sans-serif; }
      .ring { position: absolute; border: 4px solid #fff; border-radius: 12px; box-shadow: 0 0 0 3px #0a0c16, 0 0 26px 6px #8ea2ffcc; transition: all .12s ease-out; display: none; }
      .hint { position: absolute; left: 50%; bottom: 5vh; transform: translateX(-50%); background: #f4f6ff; color: #0a0c16; border-radius: 99px; padding: 14px 28px; font-size: 22px; font-weight: 500; max-width: 90vw; text-align: center; box-shadow: 0 8px 40px #000a; display: none; }
      .board { position: absolute; left: 50%; bottom: 3vh; transform: translateX(-50%); width: min(900px, 94vw); background: #171a2bf7; color: #f4f6ff; border-radius: 24px; padding: 18px; box-shadow: 0 10px 60px #000c; }
      .board.high { bottom: auto; top: 3vh; }
      .text { font-size: 26px; min-height: 48px; padding: 6px 14px; margin-bottom: 10px; border-radius: 12px; background: #ffffff1e; white-space: pre; overflow: hidden; }
      .line { display: flex; gap: 8px; margin-top: 8px; }
      .key { flex: 1; height: 50px; display: grid; place-items: center; font-size: 23px; border-radius: 12px; background: #ffffff1a; }
      .key.w { flex: 2.4; } .key.held { background: #ffffff48; }
      .key.on { background: #fff; color: #0a0c16; }`);
    root.adoptedStyleSheets = [css];
    ring = root.appendChild(document.createElement("div")); ring.className = "ring";
    hint = root.appendChild(document.createElement("div")); hint.className = "hint";
    home.append(host);
  }
  function say(text, ms = 3500) {
    if (!text) return;
    stage();
    hint.textContent = text;
    hint.style.display = "block";
    clearTimeout(say.timer);
    say.timer = setTimeout(() => { hint.style.display = "none"; }, ms);
  }
  function drawRing() {
    if (!host) return;
    const box = current && current.isConnected && !pointer && !board && Date.now() < ringEnd ? rect(current) : null;
    ring.style.display = box ? "block" : "none";
    if (!box) return;
    Object.assign(ring.style, { left: `${box.left - 7}px`, top: `${box.top - 7}px`, width: `${box.width + 14}px`, height: `${box.height + 14}px` });
  }
  setInterval(drawRing, 120);

  // -- what can be selected --------------------------------------------------
  const rect = (el) => {
    const box = el.getBoundingClientRect();
    if (box.width > 5 && box.height > 5) return box;
    const inner = el.firstElementChild?.getBoundingClientRect();  // <a> around a floating picture
    return inner && inner.width > 5 && inner.height > 5 ? inner : box;
  };
  const shadow = (el) => el.shadowRoot || (el.localName.includes("-") && chrome.dom?.openOrClosedShadowRoot(el)) || null;
  function* walk(node) {
    for (const el of node.querySelectorAll("*")) {
      if (el === host) continue;
      yield el;
      const deep = shadow(el);
      if (deep) yield* walk(deep);
    }
  }
  function topmost(x, y) {
    let el = document.elementFromPoint(x, y);
    for (let deep; el && (deep = shadow(el));) {
      const next = deep.elementFromPoint(x, y);
      if (!next || next === el) break;
      el = next;
    }
    return el;
  }
  const parent = (el) => el.parentElement || el.getRootNode().host || null;
  function inside(el, outer) {
    for (; el; el = parent(el)) if (el === outer) return true;
    return false;
  }
  function reachable(el, box) {  // not hidden under a dialog or a banner
    for (const [px, py] of [[.5, .5], [.2, .3], [.8, .7]]) {
      const x = box.left + box.width * px, y = box.top + box.height * py;
      if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) continue;
      const hit = topmost(x, y);
      if (hit && (inside(hit, el) || (inside(el, hit) && hit !== document.body && hit !== document.documentElement) || (hit.localName === "label" && hit.control === el))) return true;
    }
    return false;
  }
  function targets() {
    const found = [];
    let budget = 5000;
    for (const el of walk(document)) {
      const frame = el.localName === "iframe";
      let ok = frame || el.matches(CLICKABLE);
      if (!ok && --budget < 0) continue;
      const box = rect(el);
      if (box.width < 8 || box.height < 8 || box.right <= 2 || box.left >= innerWidth - 2 || box.bottom <= 2 || box.top >= innerHeight - 2) continue;
      if (frame && (box.width < 60 || box.height < 30)) continue;
      const area = box.width * box.height;
      if (!frame && area > innerWidth * innerHeight * .8) continue;  // whole-page wrapper
      const style = getComputedStyle(el);
      if (!ok) {  // sites with clickable <div>s only show it by the cursor
        if (style.cursor !== "pointer") continue;
        const up = parent(el);
        if (up && getComputedStyle(up).cursor === "pointer") continue;
      }
      if (style.visibility !== "visible" || style.pointerEvents === "none" || el.disabled) continue;
      if (!reachable(el, box)) continue;
      found.push({ el, box, area });
    }
    // A link around a button of the same size is one target.
    return found.filter((a) => !found.some((b) => b !== a && inside(a.el, b.el) && b.area < a.area * 1.35 && b.el.localName !== "iframe"));
  }
  function best(list, from, way) {
    const across = way === "up" || way === "down";
    const [a1, a2, c1, c2] = across ? ["top", "bottom", "left", "right"] : ["left", "right", "top", "bottom"];
    const forward = way === "down" || way === "right";
    let top = null, low = Infinity;
    for (const it of list) {
      const b = it.box;
      const middle = (b[a1] + b[a2]) / 2, mine = (from[a1] + from[a2]) / 2;
      if (forward ? middle <= mine + 3 || b[a1] < from[a1] + 2 : middle >= mine - 3 || b[a2] > from[a2] - 2) continue;
      const gap = Math.max(0, forward ? b[a1] - from[a2] : from[a1] - b[a2]);
      const overlap = Math.min(b[c2], from[c2]) - Math.max(b[c1], from[c1]);
      const side = overlap > 0 ? 0 : -overlap;
      if (!across && overlap <= 0 && side > from.height) continue;  // stay on the line
      const shift = Math.abs((b[c1] + b[c2]) / 2 - (from[c1] + from[c2]) / 2);
      const cost = gap + side * 2.5 + shift * .15;
      if (cost < low) { low = cost; top = it; }
    }
    return top;
  }

  // -- moving ----------------------------------------------------------------
  function select(el, way) {
    current = el;
    ringEnd = Date.now() + (bigVideo() ? 5000 : 3600000);
    stage();
    if (el.localName === "iframe") {
      const from = way || "down";
      el.focus();
      el.contentWindow.postMessage({ plume: "enter", way: from }, "*");
      ring.style.display = "none";
      return;
    }
    const box = rect(el);
    if (box.top < 60 || box.bottom > innerHeight - 60 || box.left < 0 || box.right > innerWidth)
      el.scrollIntoView({ block: "center", inline: "center", behavior: "instant" });
    el.focus({ preventScroll: true });
    hover(el);
    drawRing();
  }
  function hover(el) {  // menus and players open on hover
    const box = rect(el);
    const at = { bubbles: true, composed: true, clientX: box.left + box.width / 2, clientY: box.top + box.height / 2, view: window };
    for (const type of ["pointerover", "pointermove"]) el.dispatchEvent(new PointerEvent(type, { ...at, pointerType: "mouse" }));
    for (const type of ["mouseover", "mousemove"]) el.dispatchEvent(new MouseEvent(type, at));
    el.dispatchEvent(new MouseEvent("mouseenter", { ...at, bubbles: false }));
  }
  function scroller(way) {
    const dy = way === "down" ? 1 : -1;
    for (let el = current && current.isConnected ? current : topmost(innerWidth / 2, innerHeight / 2); el; el = parent(el)) {
      const style = getComputedStyle(el);
      if (el !== document.body && el !== document.documentElement && /auto|scroll/.test(style.overflowY) && el.scrollHeight > el.clientHeight + 4 &&
          (dy > 0 ? el.scrollTop + el.clientHeight < el.scrollHeight - 2 : el.scrollTop > 0)) return el;
    }
    const page = document.scrollingElement;
    return page && (dy > 0 ? page.scrollTop + innerHeight < page.scrollHeight - 2 : page.scrollTop > 0) ? page : null;
  }
  function move(way, again = false) {
    const list = targets();
    const alive = current && current.isConnected && list.some((t) => t.el === current);
    if (!alive && !again) {
      if (!list.length) { const box = scroller(way); return box ? scroll(box, way) : leave(way); }
      // Start near the top left; on a small form, in its first field.
      const far = (t) => Math.hypot(t.box.left - innerWidth * .2, t.box.top - innerHeight * .15);
      const field = list.length < 12 && list.find((t) => typed(t.el));
      if (!field) list.sort((a, b) => far(a) - far(b));
      return select((field || list[0]).el, way);
    }
    const from = rect(current);
    const next = best(list.filter((t) => t.el !== current), from, way);
    if (next) return select(next.el, way);
    if (way === "up" || way === "down") {
      const box = scroller(way);
      if (box && !again) return scroll(box, way);
    } else if (!again) {  // the rest of a carousel is outside of the window
      const line = nextInLine(way);
      if (line) return select(line, way);
    }
    return leave(way);
  }
  function scroll(box, way) {
    box.scrollBy({ top: (way === "down" ? .6 : -.6) * (box === document.scrollingElement ? innerHeight : box.clientHeight), behavior: "instant" });
    ringEnd = Date.now() + 3600000;
    clearTimeout(retry);
    if (current) retry = setTimeout(() => {  // lazy pages draw after the scroll
      const list = targets();
      const box2 = rect(current);
      const seen = box2.bottom > 0 && box2.top < innerHeight;
      const edge = seen ? box2 : { left: box2.left, right: box2.right, top: way === "down" ? -2 : innerHeight + 1, bottom: way === "down" ? -1 : innerHeight + 2 };
      const next = best(list.filter((t) => t.el !== current), edge, way);
      if (next) select(next.el, way);
    }, 90);
  }
  function nextInLine(way) {
    const from = rect(current);
    for (let el = parent(current), n = 0; el && n < 8; el = parent(el), n++) {
      const style = getComputedStyle(el);
      if (!/auto|scroll|hidden/.test(style.overflowX) || el.scrollWidth <= el.clientWidth + 4) continue;
      const line = [...el.querySelectorAll(CLICKABLE)].filter((x) => { const b = rect(x); return b.width > 7 && Math.abs(b.top - from.top) < from.height && (way === "right" ? b.left > from.left + 3 : b.right < from.right - 3); });
      line.sort((a, b) => (rect(a).left - rect(b).left) * (way === "right" ? 1 : -1));
      if (line.length) return line[0];
    }
    return null;
  }
  function leave(way) { if (!TOP) window.parent.postMessage({ plume: "leave", way }, "*"); }

  // -- acting ----------------------------------------------------------------
  const typed = (el) => el && ((el.localName === "input" && TYPED.test(el.type)) || el.localName === "textarea" || el.isContentEditable);
  function press() {
    if (!current || !current.isConnected || !targets().some((t) => t.el === current)) return move("down");
    const el = current;
    if (typed(el)) return openBoard(el);
    if (el.localName === "select") { try { el.showPicker(); } catch { el.focus(); } return; }
    const box = rect(el);
    const x = Math.min(innerWidth - 1, Math.max(0, box.left + box.width / 2)), y = Math.min(innerHeight - 1, Math.max(0, box.top + box.height / 2));
    const hit = topmost(x, y);
    const to = hit && inside(hit, el) ? hit : el;
    const at = { bubbles: true, cancelable: true, composed: true, clientX: x, clientY: y, view: window, button: 0, detail: 1 };
    to.dispatchEvent(new PointerEvent("pointerdown", { ...at, buttons: 1, pointerType: "mouse", isPrimary: true }));
    to.dispatchEvent(new MouseEvent("mousedown", { ...at, buttons: 1 }));
    to.dispatchEvent(new PointerEvent("pointerup", { ...at, pointerType: "mouse", isPrimary: true }));
    to.dispatchEvent(new MouseEvent("mouseup", at));
    to.click ? to.click() : to.dispatchEvent(new MouseEvent("click", at));
    setTimeout(() => { const a = document.activeElement; if (typed(a) && a !== el) { current = a; openBoard(a); } }, 150);
  }
  function back() {
    if (document.fullscreenElement) return document.exitFullscreen();
    const dialog = [...document.querySelectorAll("dialog[open],[role=dialog],[aria-modal=true]")].some((d) => { const b = d.getBoundingClientRect(); return b.width > 50 && b.height > 50; });
    if (dialog && Date.now() - leaving > 3000) { leaving = Date.now(); return "page"; }  // most dialogs close on Escape
    if (!TOP) return void window.parent.postMessage({ plume: "back" }, "*");
    if (window.navigation ? navigation.canGoBack : history.length > 1) return void history.back();
    const sure = Date.now() - back.at < 3000;
    back.at = Date.now();
    chrome.runtime.sendMessage({ do: "close", sure }).then((r) => { if (r.last && !sure) say(PLUME.again, 3000); });
  }
  back.at = 0;

  // -- video -------------------------------------------------------------------
  function bigVideo() {
    let found = null, size = 0;
    for (const v of allVideos()) {
      const b = v.getBoundingClientRect();
      const area = Math.max(0, Math.min(b.right, innerWidth) - Math.max(b.left, 0)) * Math.max(0, Math.min(b.bottom, innerHeight) - Math.max(b.top, 0));
      if (v.readyState > 0 && area > size) { size = area; found = v; }
    }
    return size > innerWidth * innerHeight * .6 ? found : null;
  }
  function allVideos() {
    const plain = [...document.querySelectorAll("video")];
    return plain.length ? plain : [...walk(document)].filter((e) => e.localName === "video");
  }
  function toggle(v) { if (v.paused) v.play().catch(() => {}); else v.pause(); }
  function seek(v, way) {  // the site first: several services forbid the direct way
    const was = v.currentTime;
    setTimeout(() => {
      if (Math.abs(v.currentTime - was) < 2.5 && !v.seeking && Number.isFinite(v.duration) && !/(^|\.)netflix\.com$/.test(location.hostname))
        v.currentTime = Math.min(v.duration - 1, Math.max(0, was + (way === "right" ? 10 : -10)));
    }, 250);
  }

  // -- keyboard ------------------------------------------------------------------
  function openBoard(field) {
    stage();
    field.focus();
    const node = document.createElement("div");
    board = { field, node, at: [1, 0], shift: false, symbols: field.type === "number" || field.type === "tel" };
    root.append(node);
    hint.style.display = "none";
    drawBoard();
  }
  function closeBoard() { board.node.remove(); board = null; ringEnd = Date.now() + 3600000; }
  function drawBoard() {
    const b = board, letters = b.symbols ? PLUME.symbols.slice(1) : PLUME.layout;
    const rows = [[..."1234567890"], ...letters.map((r) => [...r])];
    if (!b.symbols && !/[a-z]/.test(letters.join(""))) rows.splice(1, 0, [..."abcdefghijklm"], [..."nopqrstuvwxyz"]);
    rows.push(["⇧", b.symbols ? "abc" : "123", ...(b.symbols ? [] : ["@", "."]), "␣", "⌫", "✓"]);
    b.rows = rows;
    b.at[0] = Math.min(b.at[0], rows.length - 1);
    b.at[1] = Math.min(b.at[1], rows[b.at[0]].length - 1);
    const make = (cls, text) => { const n = document.createElement("div"); n.className = cls; if (text !== undefined) n.textContent = text; return n; };
    const value = b.field.isContentEditable ? b.field.innerText : b.field.value;
    b.node.className = "board" + (rect(b.field).top > innerHeight * .45 ? " high" : "");
    const text = make("text", (b.field.type === "password" ? "●".repeat(value.length) : value).slice(-55) + "|");
    b.node.replaceChildren(text, ...rows.map((row, r) => {
      const line = make("line");
      line.append(...row.map((k, c) => make("key" + ("␣✓".includes(k) ? " w" : "") + (k === "⇧" && b.shift ? " held" : "") + (r === b.at[0] && c === b.at[1] ? " on" : ""), b.shift && k.length === 1 ? k.toUpperCase() : k)));
      return line;
    }));
  }
  function boardKey(name) {
    const b = board;
    if (!b.field.isConnected) return closeBoard();
    const row = b.rows[b.at[0]];
    if (name === "back") return closeBoard();
    if (name === "left" || name === "right") b.at[1] = (b.at[1] + (name === "right" ? 1 : -1) + row.length) % row.length;
    else if (name === "up" || name === "down") {
      const r = Math.min(b.rows.length - 1, Math.max(0, b.at[0] + (name === "down" ? 1 : -1)));
      b.at = [r, Math.min(b.rows[r].length - 1, Math.floor((b.at[1] + .5) / row.length * b.rows[r].length))];
    } else if (name === "ok") {
      const k = row[b.at[1]];
      b.field.focus();
      if (k === "⇧") b.shift = !b.shift;
      else if (k === "123" || k === "abc") b.symbols = !b.symbols;
      else if (k === "⌫") document.execCommand("delete");
      else if (k === "✓") { const f = b.field; closeBoard(); return submit(f); }
      else { document.execCommand("insertText", false, k === "␣" ? " " : b.shift ? k.toUpperCase() : k); b.shift = false; }
    }
    drawBoard();
  }
  function submit(field) {  // what Enter does on a keyboard
    if (field.localName === "textarea" || field.isContentEditable) return;
    const init = { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true, cancelable: true, composed: true };
    const go = field.dispatchEvent(new KeyboardEvent("keydown", init));
    field.dispatchEvent(new KeyboardEvent("keyup", init));
    // Forms with a second field (name, then password) wait for the user.
    if (go && field.form && [...field.form.elements].filter((e) => typed(e) && !e.value).length === 0) field.form.requestSubmit();
  }

  // -- events ----------------------------------------------------------------------
  function setMode(on) {
    if (pointer === on) return;
    pointer = on;
    if (board) closeBoard();
    if (TOP) say(on ? PLUME.pointer : PLUME.buttons);
    drawRing();
  }
  const eat = (e) => { e.preventDefault(); e.stopImmediatePropagation(); };
  const eaten = new Set();
  addEventListener("keydown", (e) => {
    if (!e.isTrusted) return;
    const done = handle(e);
    if (done) { eaten.add(e.code); eat(e); }
  }, true);
  for (const type of ["keyup", "keypress"]) addEventListener(type, (e) => {
    if (!e.isTrusted) return;
    if (eaten.has(e.code)) eat(e);
    if (type === "keyup") eaten.delete(e.code);
  }, true);

  // true: the page must not see this key.
  function handle(e) {
    if (e.code === "F13" || e.code === "F14") { chrome.runtime.sendMessage({ do: "mode", pointer: e.code === "F13" }); return true; }
    if (e.code === "F10" || e.code === "ContextMenu") return true;  // the core answers with F13/F14
    if (e.ctrlKey || e.altKey || e.metaKey) return false;
    const way = WAYS[e.key];
    if (e.key === "Escape" || e.key === "BrowserBack") {
      if (board) { boardKey("back"); return true; }
      if (e.repeat) return true;
      return back() !== "page";
    }
    if (e.key === "MediaPlayPause" || e.key === "MediaPlay" || e.key === "MediaPause") {
      const v = bigVideo() || allVideos()[0];
      if (v) toggle(v);
      return !!v;
    }
    if (pointer) return false;
    if (board) {
      if (way) boardKey(way);
      else if (e.key === "Enter") boardKey("ok");
      else { setTimeout(() => board && drawBoard(), 0); return false; }  // typed on a phone or a keyboard
      return true;
    }
    if (e.key === "F3") {
      const field = targets().map((t) => t.el).filter(typed).sort((a, b) => /search/i.test(b.type + b.role + b.name) - /search/i.test(a.type + a.role + a.name))[0];
      if (field) { select(field); openBoard(field); }
      return true;
    }
    const video = Date.now() > ringEnd && bigVideo();
    if (video) {
      if (e.key === "Enter") { if (!e.repeat) toggle(video); hover(video); return true; }
      if (way === "left" || way === "right") { seek(video, way); hover(video); return false; }
      if (way) { hover(video); current = null; setTimeout(() => move(way), 120); return true; }
      return false;
    }
    if (way) { move(way); return true; }
    if (e.key === "Enter") { if (!e.repeat) press(); return true; }
    return false;
  }
  addEventListener("message", (e) => {
    const msg = e.data;
    if (!msg || typeof msg !== "object" || !msg.plume) return;
    if (msg.plume === "enter" && e.source === window.parent && !TOP) {
      const list = targets();
      if (!list.length) return leave(msg.way);
      const edge = { up: [0, innerHeight], down: [0, 0], left: [innerWidth, 0], right: [0, 0] }[msg.way] || [0, 0];
      list.sort((a, b) => Math.hypot(a.box.left - edge[0], a.box.top - edge[1]) - Math.hypot(b.box.left - edge[0], b.box.top - edge[1]));
      select(list[0].el, msg.way);
      return;
    }
    const frame = [...walk(document)].find((f) => f.localName === "iframe" && f.contentWindow === e.source);
    if (!frame) return;
    if (msg.plume === "back") back();
    else if (msg.plume === "leave" && WAYS[`Arrow${msg.way[0].toUpperCase()}${msg.way.slice(1)}`]) {
      window.focus();
      current = frame;
      const next = best(targets().filter((t) => t.el !== frame), rect(frame), msg.way);
      if (next) select(next.el, msg.way);
      else { const box = scroller(msg.way); if (box && /up|down/.test(msg.way)) scroll(box, msg.way); else leave(msg.way); }
    }
  }, true);
  chrome.runtime.onMessage.addListener((msg) => { if (msg.do === "mode") setMode(msg.pointer); });
  chrome.runtime.sendMessage({ do: "mode?" }).then((r) => { pointer = r.pointer; }).catch(() => {});
  if (TOP && !document.referrer) addEventListener("load", () => { if (!window.navigation || !navigation.canGoBack) say(PLUME.hello, 6000); }, { once: true });
})();
