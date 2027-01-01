/* PlumeTV interface for Pi 4/5. It only draws the screens described by
   the core (system/screens.py) and sends actions back: nothing here
   pretends to do something. The native interface of the smaller boards
   (system/native_ui.py) draws the same screens. */
const $ = (id) => document.getElementById(id);
const TABS = [["home", "home"], ["live", "live_tv"], ["search", "search"], ["store", "store"], ["settings", "settings"]];
let boot = {}, view = null, stack = [{ path: "home" }], layers = [], tabFocus = false, focused = null;
let keyboards = null, refreshTimer = 0, eventId = 0, lastInput = Date.now(), typed = "", loadId = 0;

const t = (key) => boot.strings?.[key] || key;
const el = (tag, cls, ...kids) => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  node.append(...kids.filter((k) => k !== null && k !== undefined && k !== ""));
  return node;
};
const icon = (name) => {
  const node = el("i", "ic");
  node.style.setProperty("--i", `url(/icons/${name}.svg)`);
  return node;
};
const src = (url) => /^https?:/.test(url) ? `/img?w=640&h=640&u=${encodeURIComponent(url)}` : url;

async function call(path, body) {
  const answer = await fetch(path, {
    method: body ? "POST" : "GET", body: body && JSON.stringify(body),
    headers: { "X-PlumeTV": "1", "Content-Type": "application/json" } });
  if (!answer.ok) throw new Error(`${path}: ${answer.status}`);
  return answer.json();
}

/* ---- boot and header ---------------------------------------------- */
async function loadBoot() {
  boot = await call("/api/boot");
  const s = boot.settings, root = document.documentElement;
  root.lang = s.language;
  root.dir = boot.rtl ? "rtl" : "ltr";
  root.dataset.theme = s.theme;
  root.toggleAttribute("data-calm", s.reduceMotion);
  root.toggleAttribute("data-contrast", s.highContrast);
  root.style.setProperty("--zoom", s.uiZoom / 100);
  root.style.setProperty("--over", s.overscan / 2);
  const wall = $("wall"), url = s.wallpaperUrl ? `/img?u=${encodeURIComponent(s.wallpaperUrl)}` : `/wallpaper/${s.wallpaper}.jpg`;
  if (!wall.src.endsWith(url)) wall.src = url;
  wall.onload = () => wall.classList.add("on");
  drawHeader();
}

function clock(date = new Date()) {
  return date.toLocaleTimeString(boot.settings?.language, {
    hour: "2-digit", minute: "2-digit", hour12: boot.settings?.timeFormat === "12h" });
}

function drawHeader() {
  $("brand").replaceChildren(icon("feather"), "PlumeTV");
  const here = stack[0].path.split(/[/?]/)[0];
  $("tabs").replaceChildren(...TABS.map(([path, key]) => {
    const tab = el("span", "tab", icon(path), t(key));
    tab.dataset.path = path;
    tab.classList.toggle("here", path === here);
    tab.onmouseenter = () => mouse() && focusTab(tab);
    tab.onclick = () => openTab(path);
    return tab;
  }));
  const s = boot.settings, bits = [];
  if (boot.nowPlaying) bits.push(el("span", "", icon("music")));
  if (boot.weather) bits.push(el("span", "", icon(boot.weather.icon), boot.weather.text));
  if (s.showClock) bits.push(el("span", "time", clock()));
  const who = el("span", "who", [...boot.profile.name][0]?.toUpperCase() || "");
  who.onclick = () => push("profiles");
  $("status").replaceChildren(...bits, who);
  const hour = new Date().getHours();
  $("night").classList.toggle("on", s.nightMode === "on" || (s.nightMode === "auto" && (hour >= 21 || hour < 7)));
}

/* ---- drawing items ------------------------------------------------- */
const BUTTONS = new Set(["wide", "tile", "settings"]);
const FLOW = new Set(["appgrid", "grid", "photo", "tile", "settings", "board"]);

function picture(item, isApp) {
  if (!item.image) return isApp && (!item.icon || item.icon === "live") ? el("span", "word", item.title) : icon(item.icon || "video");
  const img = el("img");
  img.src = src(item.image);
  img.alt = "";
  img.loading = "lazy";
  // No picture available: a clean name card or an icon, never a broken image.
  img.onerror = () => img.replaceWith(isApp ? el("span", "word", item.title) : icon(item.icon || "video"));
  return img;
}

function control(item) {
  const c = item.control;
  if (!c) return item.value ? el("span", "val", item.value) : null;
  if (c.type === "toggle") return el("span", "val", el("i", "switch" + (c.on ? " on" : "")));
  if (c.type === "range") {
    const fill = el("i");
    fill.style.width = `${100 * (c.value - c.min) / (c.max - c.min)}%`;
    return el("span", "val", item.value, el("span", "gauge", fill));
  }
  return el("span", "val", item.value, icon("next"));
}

function drawItem(item, style) {
  const node = el("div", "it"), badge = item.badge ? el("span", "badge", item.badge) : null;
  if (style === "list") {
    const side = control(item);
    node.append(el("div", "line", item.icon ? icon(item.icon) : null,
      el("span", "", el("b", "", item.title), item.subtitle ? el("small", "", item.subtitle) : null), badge, side));
  } else if (BUTTONS.has(style)) {
    node.append(el("div", "pill", item.icon ? icon(item.icon) : null,
      el("span", "", el("b", "", item.title), item.subtitle ? el("small", "", item.subtitle) : null), badge));
  } else {
    const isApp = item.kind === "app";
    const card = el("div", "card", style === "board" && !item.icon ? item.title : picture(item, isApp || item.id.startsWith("tv:")), badge);
    if (item.color) card.style.setProperty("--c", item.color);
    if (item.progress !== undefined) {
      const fill = el("i");
      fill.style.width = `${Math.min(100, item.progress)}%`;
      card.append(el("div", "bar", fill));
    }
    node.append(card);
    if (style === "banner") card.append(el("div", "over", item.subtitle ? el("small", "", item.subtitle) : null, el("b", "", item.title)));
    else if (style !== "board") node.append(el("div", "label", el("b", "", item.title), item.subtitle ? el("small", "", item.subtitle) : null));
  }
  node.item = item;
  node.onmouseenter = () => mouse() && focus(node, true);
  node.onclick = () => { focus(node, true); activate(item); };
  node.oncontextmenu = (e) => { e.preventDefault(); focus(node, true); openMenu(item); };
  return node;
}

function drawRows(rows, columns) {
  return rows.map((row) => {
    const track = el("div", "track" + (FLOW.has(row.style) ? " flow" : ""), ...row.items.map((i) => drawItem(i, row.style)));
    if (row.style === "board") track.style.setProperty("--cols", columns || 4);
    const node = el("section", `row s-${row.style}`, row.title ? el("h2", "", row.title) : null, track);
    node.horizontal = !FLOW.has(row.style) && row.style !== "list";
    return node;
  });
}

function drawHero(h) {
  const pic = el("div", "pic");
  if (h.color) pic.style.setProperty("--c", h.color);
  if (h.image) pic.append(picture({ image: h.image, title: h.title, icon: h.icon }, !h.poster));
  else if (h.icon) pic.append(icon(h.icon));
  return el("div", "hero" + (h.poster ? " poster" : "") + (h.plain ? " plain" : "") + (h.image ? "" : " bare"), pic,
    el("div", "", el("h1", "", h.title), h.subtitle ? el("p", "sub", h.subtitle) : null, h.text ? el("p", "txt", h.text) : null));
}

function greeting() {
  const hour = new Date().getHours();
  const day = new Date().toLocaleDateString(boot.settings.language, { weekday: "long", day: "numeric", month: "long" });
  return [hour >= 18 || hour < 5 ? t("greeting") : day.charAt(0).toUpperCase() + day.slice(1), hour >= 18 || hour < 5 ? day : ""];
}

/* ---- pages ----------------------------------------------------------- */
async function show({ keep = false } = {}) {
  const top = stack[stack.length - 1], id = ++loadId;
  clearTimeout(refreshTimer);
  const old = () => keep && focused ? { id: focused.item?.id, row: rowIndex(focused), y: view?.y || 0 } : top.focus;
  const slow = keep ? 0 : setTimeout(() => id === loadId && $("page").replaceChildren(el("div", "spin")), 350);
  let data;
  try {
    data = await call(`/api/screen?path=${encodeURIComponent(top.path)}`);
  } catch {
    clearTimeout(slow);
    if (id === loadId) refreshTimer = setTimeout(() => show({ keep: true }), 1500);
    return;
  }
  clearTimeout(slow);
  if (id !== loadId) return;
  const spot = old();  // the user may have moved while this was loading
  stopShow();
  view = { data, y: 0 };
  const body = document.body.classList;
  body.toggle("wizard", !!data.wizard);
  body.toggle("plain", !data.home && !data.wizard);
  body.toggle("app", !data.home);
  body.toggle("show-mode", data.layout === "slideshow");
  drawHeader();
  if (data.layout === "slideshow") return startShow(data);
  if (data.layout === "search") return drawSearch(data, spot);
  const scroll = el("div", "scroll");
  if (data.wizard) scroll.append(el("div", "head", el("div", "steps", ...Array.from({ length: data.steps }, (_, i) => el("i", i <= data.step ? "on" : ""))), el("h1", "", data.title)));
  else if (data.home) scroll.append(el("div", "spot", el("h1", ""), el("p", "")));
  else if (data.title && !(data.hero && data.hero.title)) scroll.append(el("div", "head", el("h1", "", data.title), data.subtitle ? el("p", "", data.subtitle) : null));
  if (data.hero) scroll.append(drawHero(data.hero));
  scroll.append(...drawRows(data.rows, data.columns));
  if (data.layout === "text") scroll.append(el("pre", "text", data.text));
  else if (!data.rows.some((r) => r.items.length) && data.empty) scroll.append(el("div", "empty", icon("feather"), data.empty));
  $("page").replaceChildren(scroll);
  view.scroll = scroll;
  $("tip").classList.remove("on");
  restoreFocus(spot, data.focus);
  if (data.refresh) refreshTimer = setTimeout(() => show({ keep: true }), data.refresh * 1000);
}

function rowIndex(node) { return [...(view?.scroll?.querySelectorAll(".row") || [])].indexOf(node.closest(".row")); }

function restoreFocus(old, wanted) {
  const all = items();
  let node = old && all.find((n) => n.item.id === old.id && rowIndex(n) === old.row) || old && all.find((n) => n.item.id === old.id);
  node ||= wanted && all.find((n) => n.item.id === wanted);
  node ||= all.find((n) => n.item.open || n.item.control) || all[0];
  focused = null;
  if (node) focus(node, tabFocus); else { if (!view.data.wizard && view.data.layout !== "text") tabFocus = tabFocus || false; spotlight(null); }
  if (tabFocus) focusTab();
}

const items = () => [...(view?.scroll?.querySelectorAll(".it") || [])];

/* ---- focus and movement ------------------------------------------------
   Positions come from the layout, not from the animated rectangles, so
   a held arrow key never lands on the wrong card. */
function place(node) {
  const row = node.closest(".row"), track = node.parentElement;
  let x = 0, y = 0, n = node;
  while (n && n !== view.scroll) { x += n.offsetLeft; y += n.offsetTop; n = n.offsetParent === view.scroll || !view.scroll.contains(n.offsetParent) ? null : n.offsetParent; }
  return { x: x + (row.horizontal ? track.shift || 0 : 0), y, w: node.offsetWidth, h: node.offsetHeight };
}

function focus(node, still) {
  if (focused && focused !== node) focused.classList.remove("focus");
  document.querySelectorAll(".row.on").forEach((r) => r.classList.remove("on"));
  focused = node;
  if (!tabFocus) node.classList.add("focus");
  const row = node.closest(".row");
  row.classList.add("on");
  row.last = node;
  if (!still) reveal(node, row);
  spotlight(node.item);
  $("tip").textContent = t("hold_ok");
  $("tip").classList.toggle("on", !!node.item.menu && !tabFocus);
}

function reveal(node, row) {
  const track = node.parentElement, room = track.closest(".right") || $("page"), rtl = boot.rtl;
  if (row.horizontal) {
    // Keep one card of context on the side we come from.
    const pad = rem(track.closest(".right") ? 1.4 : 5), width = room.clientWidth;
    const start = rtl ? track.offsetWidth - node.offsetLeft - node.offsetWidth : node.offsetLeft;
    const max = Math.max(0, track.offsetWidth - width);
    const shift = Math.min(max, Math.max(0, start - pad - (width - 2 * pad - node.offsetWidth) * .38));
    track.shift = rtl ? shift : -shift;
    track.style.transform = `translate3d(${track.shift}px,0,0)`;
  }
  const h = room.clientHeight, spot = place(node), first = rowIndex(node) === 0 && spot.y < h * .82 || view.data.home && spot.y + spot.h + rem(4) < h;
  const title = row.querySelector("h2")?.offsetHeight || 0;
  const goal = first ? 0 : Math.max(0, spot.y - title - h * .30);
  const max = Math.max(0, view.scroll.offsetHeight - h);
  view.y = Math.min(goal, max);
  if (spot.y + spot.h + rem(4) - view.y > h) view.y = spot.y + spot.h + rem(4) - h;
  view.scroll.style.transform = `translate3d(0,${-view.y}px,0)`;
  $("top").classList.toggle("away", view.y > rem(3) && !track.closest(".right"));
}

const rem = (n) => n * parseFloat(getComputedStyle(document.documentElement).fontSize);

function neighbour(dir) {
  const row = focused.closest(".row");
  if (dir === "left" || dir === "right") {
    const forward = (dir === "right") !== !!boot.rtl;
    const next = forward ? focused.nextElementSibling : focused.previousElementSibling;
    if (!next || row.classList.contains("s-list")) return null;
    // In a wrapped grid, do not jump to another line.
    return Math.abs(next.offsetTop - focused.offsetTop) < 4 ? next : null;
  }
  const from = place(focused), mid = from.x + from.w / 2;
  let list = items().filter((n) => n !== focused).map((node) => ({ node, ...place(node) }));
  list = dir === "down" ? list.filter((p) => p.y >= from.y + from.h - 4) : list.filter((p) => p.y + p.h <= from.y + 4);
  if (!list.length) return null;
  const edge = dir === "down" ? Math.min(...list.map((p) => p.y)) : Math.max(...list.map((p) => p.y + p.h));
  list = list.filter((p) => Math.abs((dir === "down" ? p.y : p.y + p.h) - edge) < p.h * .6);
  const other = list[0].node.closest(".row");
  // Coming back to a scrolled row: return to the card left there.
  if (other !== row && other.horizontal && other.last) return other.last;
  return list.reduce((a, b) => Math.abs(b.x + b.w / 2 - mid) < Math.abs(a.x + a.w / 2 - mid) ? b : a).node;
}

let spotTimer = 0;
function spotlight(item) {
  if (!view?.data.home) return;
  const [title, text] = view.scroll.querySelector(".spot").children, rich = item && !item.kind;
  const [hello, day] = greeting();
  title.textContent = rich ? item.title : hello;
  text.textContent = rich ? item.note || item.subtitle || "" : day;
  clearTimeout(spotTimer);
  spotTimer = setTimeout(() => {
    const art = $("art");
    $("glow").style.setProperty("--glow", item?.color && item.kind ? item.color : "transparent");
    if (rich && item.image) { art.src = src(item.image); art.onload = () => art.classList.add("on"); } else art.classList.remove("on");
  }, 160);
}

function focusTab(tab) {
  tabFocus = true;
  $("tip").classList.remove("on");
  $("top").classList.remove("away");
  focused?.classList.remove("focus");
  document.querySelectorAll(".key.focus").forEach((k) => k.classList.remove("focus"));
  document.querySelectorAll(".tab").forEach((n) => n.classList.remove("focus"));
  (tab || document.querySelector(".tab.here") || document.querySelector(".tab")).classList.add("focus");
}

function leaveTabs() {
  tabFocus = false;
  document.querySelectorAll(".tab.focus").forEach((n) => n.classList.remove("focus"));
  if (view?.search) return view.search.enter();
  if (focused?.isConnected) focus(focused); else { const first = items()[0]; if (first) focus(first); }
}

/* ---- navigation ----------------------------------------------------------- */
function push(path, replace) {
  const top = stack[stack.length - 1];
  if (focused?.item && !replace) top.focus = { id: focused.item.id, row: rowIndex(focused) };
  if (replace) stack.pop();
  // Going back to a page already open below: return to it.
  const at = stack.findIndex((s) => s.path === path);
  if (at >= 0) stack.length = at + 1; else stack.push({ path });
  tabFocus = false;
  show();
}

function openTab(path) {
  stack = [{ path }];
  tabFocus = false;
  show();
}

function back() {
  if (stack.length > 1) { stack.pop(); tabFocus = false; return show(); }
  if (stack[0].path.startsWith("welcome")) return;
  if (stack[0].path !== "home") return openTab("home");
  if (view?.y > 0 && !tabFocus) { const first = items()[0]; if (first) focus(first); } else if (!tabFocus) focusTab();
}

/* ---- actions ----------------------------------------------------------------- */
async function activate(item) {
  const open = item?.open;
  if (item?.control) return adjust(item, 1, true);
  if (!open) return;
  if (open.menu) return openMenu(item);
  if (open.screen) return push(open.screen);
  if (open.confirm && !await confirmBox(open.confirm)) return;
  const args = { ...open.args };
  if (open.prompt) {
    const value = await typeBox(open.prompt);
    if (value === null) return;
    args.value = value;
  }
  const out = await act(open.action, args);
  // A refused password can be corrected.
  if (out?.retry && !layers.length) return activate({ open: { ...open, confirm: null, prompt: { ...open.prompt, initial: args.value } } });
}

let busy = false;
async function act(action, args = {}) {
  if (busy) return;
  busy = true;
  const wait = setTimeout(() => toast(t("loading"), "clock"), 900);
  let out;
  try {
    out = await call("/api/action", { action, args });
  } catch {
    out = { toast: t("server_error"), error: true };
  }
  clearTimeout(wait);
  busy = false;
  if (out.toast) toast(out.toast, out.error ? "warning" : "check"); else if (!$("toast").hidden) $("toast").hidden = true;
  if (out.boot) await loadBoot();
  if (out.home) { stack = [{ path: "home" }]; tabFocus = false; return show(); }
  if (out.goto) return push(out.goto, out.replace);
  if (out.back) return back();
  if (out.reload) return show({ keep: true });
  return out;
}

async function adjust(item, step, pressed) {
  const c = item.control;
  if (c.type === "toggle") return act("toggle", { key: item.id });
  if (c.type === "range") {
    const value = Math.max(c.min, Math.min(c.max, c.value + c.step * step));
    return value === c.value ? null : act("set", { key: c.key, value });
  }
  if (!pressed) return;
  const picked = await listBox(item.title, c.options.map((o) => ({ title: o.label, mark: String(o.value) === String(c.value), value: o.value })));
  if (picked) act("set", { key: c.key, value: picked.value });
}

function openMenu(item) {
  if (!item?.menu) return;
  listBox(item.title, item.menu, true).then((picked) => picked && activate(picked));
}

/* ---- layers: menus, confirmation, keyboard --------------------------------------- */
function layer(box, onkey) {
  return new Promise((done) => {
    const node = el("div", "", box);
    const me = { node, onkey, close(value) { layers = layers.filter((l) => l !== me); node.remove(); done(value); } };
    node.onclick = (e) => e.target === node && me.close(null);
    layers.push(me);
    $("layer").append(node);
    box.layer = me;
  });
}

function pick(nodes, start, close, columns) {
  let at = start;
  const paint = () => nodes.forEach((n, i) => { n.classList.toggle("focus", i === at); if (i === at) n.scrollIntoView({ block: "nearest" }); });
  nodes.forEach((n, i) => { n.onmouseenter = () => { if (mouse()) { at = i; paint(); } }; n.onclick = () => close(i); });
  paint();
  return (key) => {
    const before = columns ? ["left", "up"] : ["up"], after = columns ? ["right", "down"] : ["down"];
    if (before.includes(key)) at = Math.max(0, at - 1);
    else if (after.includes(key)) at = Math.min(nodes.length - 1, at + 1);
    else if (key === "ok") return close(at);
    else if (key === "back" || key === "menu") return close(-1);
    paint();
  };
}

function listBox(title, options, side) {
  const nodes = options.map((o) => el("div", "opt", o.icon ? icon(o.icon) : null, o.title, o.mark ? Object.assign(icon("check"), { className: "ic mark" }) : null));
  const box = el("div", "box" + (side ? " side" : ""), el("h2", "", title), el("div", "opts", ...nodes));
  const result = layer(box, (k) => keys(k));
  const keys = pick(nodes, Math.max(0, options.findIndex((o) => o.mark)), (i) => box.layer.close(i < 0 ? null : options[i]));
  return result;
}

function confirmBox(text) {
  const nodes = [el("div", "opt", t("cancel")), el("div", "opt", t("done"))];
  const box = el("div", "box", el("h2", "", text), el("div", "yes", ...nodes));
  const result = layer(box, (k) => keys(k));
  const keys = pick(nodes, 0, (i) => box.layer.close(i === 1), true);
  return result;
}

/* On-screen keyboard, shared by dialogs and the search page. `api` has
   get/set (the text), done, and leave(direction). */
function keyboard(api, digits, secret) {
  let shift = false, page = "abc", at = digits ? [0, 1] : [2, 4], rows = [];  // the middle: close to all
  const node = el("div", "kb"), lang = boot.settings.language, address = /^(https?:|\d+\.)/.test(api.get()) && !api.inline;
  const cap = (key) => shift && key.length === 1 ? key.toLocaleUpperCase() : key;
  const press = (key) => {
    if (key === "⇧") shift = shift ? shift !== "lock" && "lock" : true;  // twice: locked
    else if (key === "123" || key === "abc" || key === "éà") page = key;
    else if (key === "⌫") api.set([...api.get()].slice(0, -1).join(""));
    else if (key === "␣") api.set(api.get() + " ");
    else if (key === "✓") return api.done();
    else if (key) { api.set(api.get() + cap(key)); if (shift && shift !== "lock") { shift = false; } else return; }
    draw();
  };
  const special = { "⇧": "shift", "⌫": "backspace", "␣": "space", "✓": "check" };
  const width = (k) => digits ? 1 : { "⇧": 1.5, "⌫": 1.5, "␣": 4, "✓": 2.2 }[k] || 1;
  const middles = (row) => { const all = row.reduce((sum, k) => sum + width(k), 0); let left = 0; return row.map((k) => { left += width(k); return (left - width(k) / 2) / all; }); };
  const under = (row, x, other) => { const here = middles(row)[x], far = middles(other).map((m) => Math.abs(m - here)); return far.indexOf(Math.min(...far)); };
  const layout = () => {
    if (digits) return [..."123456789"].reduce((all, k, n) => { (all[Math.floor(n / 3)] ||= []).push(k); return all; }, []).concat([["⌫", "0", "✓"]]);
    const letters = keyboards.layouts[lang] || keyboards.layouts.en, latin = /[a-z]/.test(letters[0]);
    const accents = latin ? [...letters.slice(3).join("")] : [], wide = Math.min(10, Math.max(5, Math.ceil(accents.length / 3)));
    const middle = page === "123" ? keyboards.symbols.slice(1)
      : page === "éà" ? accents.flatMap((_, n) => n % wide ? [] : [accents.slice(n, n + wide)])
      : latin ? letters.slice(0, 3) : ["qwertyuiop", "asdfghjkl", "zxcvbnm", ...(secret ? [] : letters)];
    const all = ["1234567890", ...middle].map((r) => [...r]);
    all.push(["⇧", ...all.pop(), "⌫"]);
    if (address) all.push([".com", ".fr", "/", ":", "-", "http://"]);
    all.push([...(page !== "abc" ? ["abc"] : accents.length && !secret ? ["123", "éà"] : ["123"]), "@", "␣", ".", ...(api.inline ? [] : ["✓"])]);
    return all;
  };
  const draw = () => {
    rows = layout();
    at = [Math.min(at[0], rows.length - 1), at[1]];
    at[1] = Math.min(at[1], rows[at[0]].length - 1);
    node.replaceChildren(...rows.map((r, y) => el("div", "", ...r.map((k, x) => {
      const key = el("span", "key" + (k === "⇧" && shift ? " on" + (shift === "lock" ? " lock" : "") : ""),
        special[k] ? icon(special[k]) : cap(k));
      key.style.flexGrow = width(k);
      key.classList.toggle("focus", api.active !== false && !tabFocus && y === at[0] && x === at[1]);
      key.onmouseenter = () => { if (mouse()) { at = [y, x]; api.active = true; paint(); } };
      key.onclick = () => press(k);
      return key;
    }))));
  };
  const paint = () => [...node.children].forEach((r, y) => [...r.children].forEach((k, x) => k.classList.toggle("focus", api.active !== false && !tabFocus && y === at[0] && x === at[1])));
  draw();
  return { node, paint, press, key(name) {
    const row = rows[at[0]];
    if (name === "play" && !api.inline) return api.done();
    if (name === "ok") return press(rows[at[0]][at[1]]);
    if (name === "left") { if (at[1] > 0) at[1]--; else if (api.leave) api.leave("left"); else at[1] = row.length - 1; }
    if (name === "right") { if (at[1] < rows[at[0]].length - 1) at[1]++; else if (api.leave) api.leave("right"); else at[1] = 0; }
    if (name === "up" || name === "down") {
      let y = at[0] + (name === "up" ? -1 : 1);
      if ((y < 0 || y >= rows.length) && api.leave) return api.leave(name);
      y = (y + rows.length) % rows.length;
      at = [y, under(row, at[1], rows[y])];
    }
    paint();
  } };
}

function typeBox(prompt) {
  let text = prompt.initial || "";
  const field = el("div", "field"), title = el("h2", "", prompt.title);
  const draw = () => field.replaceChildren(prompt.secret && !prompt.show ? "●".repeat([...text].length) : text, el("i", "caret"));
  const api = { get: () => text, set: (v) => { text = v; draw(); }, done: () => box.layer.close(text) };
  const kb = keyboard(api, prompt.digits, prompt.secret);
  const box = el("div", "box " + (prompt.digits ? "pad" : "typing"), title, field, kb.node);
  draw();
  call("/api/action", { action: "typing", args: { title: prompt.title, secret: Boolean(prompt.secret), digits: Boolean(prompt.digits) } }).then((out) => {
    if (!out.phone || !box.isConnected) return;
    const qr = el("img"); qr.src = out.qr; qr.alt = "";
    box.classList.add("aside"); box.append(el("div", "phone", qr, el("b", "", t("type_phone")), el("span", "", out.phone)));
  }).catch(() => {});
  const result = layer(box, (name, event) => {
    if (event?.key === "Enter" && typed) { typed = ""; return api.done(); }
    if (name === "back") return box.layer.close(null);
    if (name !== "menu") kb.key(name);
  });
  box.layer.text = (chars, whole) => { api.set(whole ? chars : text + chars); if (whole && !prompt.digits) return; typed = "x"; };
  box.layer.erase = () => api.set([...text].slice(0, -1).join(""));
  box.layer.done = api.done;
  result.then(() => call("/api/action", { action: "typing" }).catch(() => {}));
  return result;
}

/* ---- search ------------------------------------------------------------------------ */
function drawSearch(data, old) {
  const field = el("div", "field"), right = el("div", "right"), scroll = el("div", "scroll");
  let text = data.query, timer = 0, wanted = 0;
  right.append(scroll);
  view.scroll = scroll;
  const draw = () => {
    field.classList.toggle("void", !text);
    field.replaceChildren(icon("search"), text || t("search_hint"), text ? el("i", "caret") : "");
  };
  const fill = (d, again) => {
    const id = again && focused?.item?.id;
    focused = null;
    if (!again) { view.y = 0; scroll.style.transform = ""; }
    scroll.replaceChildren(...drawRows(d.rows));
    if (text && !d.rows.some((r) => r.items.length)) scroll.append(el("div", "empty", icon("search"), t(d.more ? "searching" : "no_results")));
    const node = id && !api.active && (items().find((n) => n.item.id === id) || items()[0]);
    if (node) focus(node, tabFocus);
    if (d.more) timer = setTimeout(() => ask(true), 700);  // the slower services
  };
  const ask = async (again) => {
    const id = ++wanted, path = `search?q=${encodeURIComponent(text)}`, mine = view;
    const d = await call(`/api/screen?path=${encodeURIComponent(path)}`).catch(() => null);
    if (d && id === wanted && view === mine) { stack[stack.length - 1].path = path; fill(d, again); }
  };
  const api = { inline: true, active: true, get: () => text, set(value) {
    text = value;
    draw();
    clearTimeout(timer);
    timer = setTimeout(ask, 250, false);
  }, done() {}, leave(dir) {
    if (dir === "up") { api.active = false; kb.paint(); focusTab(); }
    if (dir === (boot.rtl ? "left" : "right")) { const first = items()[0]; if (first) { api.active = false; kb.paint(); focus(first); } }
  } };
  const kb = keyboard(api);
  view.search = { api, kb, enter() { api.active = true; focused?.classList.remove("focus"); focused = null; kb.paint(); } };
  $("page").replaceChildren(el("div", "search", el("div", "left", field, kb.node), right));
  $("top").classList.remove("away");
  draw();
  fill(data);
  const node = old && items().find((n) => n.item.id === old.id);
  if (node) { api.active = false; kb.paint(); focus(node); } else focused = null;
}

/* ---- slideshow ------------------------------------------------------------------------ */
let slide = null;
function startShow(data) {
  let at = data.start, playing = true, timer = 0;
  const a = el("img"), b = el("img"), count = el("span"), imgs = [a, b];
  $("page").replaceChildren(el("div", "show", a, b, count));
  const go = (step) => {
    at = (at + step + data.images.length) % data.images.length;
    const [next, now] = imgs.reverse();
    next.onload = () => { next.classList.add("on"); now.classList.remove("on"); };
    next.onerror = () => { count.textContent = "…"; };
    next.src = data.images[at];
    count.textContent = data.auto ? "" : `${at + 1} / ${data.images.length}`;
    clearTimeout(timer);
    if (playing) timer = setTimeout(() => go(1), 8000);
  };
  slide = { stop: () => clearTimeout(timer), key(name) {
    if (name === "right" || name === "down") go(1);
    else if (name === "left" || name === "up") go(-1);
    else if (name === "ok" || name === "play") { playing = !playing; toast(playing ? "▶" : "❚❚", playing ? "play" : "pause"); go(0); }
    else if (name === "back") back();
  } };
  go(0);
}
function stopShow() { slide?.stop(); slide = null; }

/* ---- feedback ---------------------------------------------------------------------------- */
let toastTimer = 0, volumeTimer = 0;
function toast(text, name = "about") {
  $("toast").replaceChildren(icon(name), text.replace(/^✓ /, ""));
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { $("toast").hidden = true; }, 3800);
}

function volume({ volume: level, muted }) {
  const fill = el("i");
  fill.style.height = `${muted ? 0 : level}%`;
  $("volume").replaceChildren(el("div", "", fill), icon(muted ? "mute" : "sound"));
  $("volume").hidden = false;
  clearTimeout(volumeTimer);
  volumeTimer = setTimeout(() => { $("volume").hidden = true; }, 1600);
}

function saver(black) {
  const node = $("saver"), day = new Date().toLocaleDateString(boot.settings.language, { weekday: "long", day: "numeric", month: "long" });
  if (node.hidden) {
    const names = ["aurora", "midnight", "ocean", "sunset", "forest", "ember", "plum", "mono"];
    const img = el("img");
    img.src = `/wallpaper/${names[Math.floor(Math.random() * names.length)]}.jpg`;
    node.replaceChildren(img, el("div", "big", el("b", ""), el("span", "")));
  }
  node.classList.toggle("black", !!black || node.classList.contains("black"));
  node.hidden = false;
  const big = node.querySelector(".big");
  big.children[0].textContent = clock();
  big.children[1].textContent = day;
  // Move a little every minute: no burnt-in clock on an OLED screen.
  big.style.transform = `translate(${Math.random() * 55}rem, ${-Math.random() * 35}rem)`;
}
function wake() {
  const node = $("saver");
  lastInput = Date.now();
  if (node.hidden) return false;
  node.hidden = true;
  node.classList.remove("black");
  return true;
}

function alarm(text) {
  wake();
  const nodes = [el("div", "opt", t("stop"))], box = el("div", "box", el("h2", "", text), el("div", "yes", ...nodes));
  layer(box, (k) => keys(k)).then(() => { stopped = true; });
  const keys = pick(nodes, 0, () => box.layer.close(null));
  let stopped = false, rounds = 0;
  const audio = new AudioContext();
  const ring = () => {
    if (stopped || rounds++ > 40) return audio.close();
    [0, .18, .36].forEach((at) => {
      const osc = audio.createOscillator(), gain = audio.createGain();
      osc.frequency.value = 880;
      gain.gain.setValueAtTime(.25, audio.currentTime + at);
      gain.gain.exponentialRampToValueAtTime(.001, audio.currentTime + at + .15);
      osc.connect(gain).connect(audio.destination);
      osc.start(audio.currentTime + at);
      osc.stop(audio.currentTime + at + .16);
    });
    setTimeout(ring, 1300);
  };
  ring();
}

/* ---- keys ------------------------------------------------------------------------------------ */
const KEYS = { ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right", Enter: "ok", Escape: "back",
  BrowserBack: "back", GoBack: "back", F10: "menu", ContextMenu: "menu", F3: "search", BrowserSearch: "search",
  MediaPlayPause: "play", PageUp: "pageup", PageDown: "pagedown" };

function press(name, event) {
  const top = layers[layers.length - 1];
  if (top) return top.onkey(name, event);
  if (slide) return slide.key(name);
  if (name === "search" && !view?.data.wizard) return openTab("search");
  if (name === "back") return back();
  if (tabFocus) {
    const tabs = [...document.querySelectorAll(".tab")], at = tabs.findIndex((n) => n.classList.contains("focus"));
    const step = name === "left" ? -1 : name === "right" ? 1 : 0;
    if (step) focusTab(tabs[Math.max(0, Math.min(tabs.length - 1, at + (boot.rtl ? -step : step)))]);
    else if (name === "down") leaveTabs();
    else if (name === "ok") { if (tabs[at].classList.contains("here") && stack.length === 1) leaveTabs(); else openTab(tabs[at].dataset.path); }
    else if (name === "up") { focusTab(tabs[at]); }
    return;
  }
  if (view?.search?.api.active) return name === "menu" || view.search.kb.key(name);
  if (!focused) {
    if (view?.data.layout === "text" && (name === "up" || name === "down")) return scrollText(name);
    if (name === "up" && !view?.data.wizard) focusTab();
    return;
  }
  if (name === "ok") return activate(focused.item);
  if (name === "menu") return openMenu(focused.item);
  if (name === "play") return focused.item.open?.action === "play" ? activate(focused.item) : act("stop");
  if (name === "pageup" || name === "pagedown") {
    for (let i = 0; i < 3; i++) { const n = neighbour(name === "pageup" ? "up" : "down"); if (n) focus(n); }
    return;
  }
  const next = neighbour(name);
  if (next) return focus(next);
  if ((name === "left" || name === "right") && focused.item.control?.type === "range") return adjust(focused.item, (name === "right") !== !!boot.rtl ? 1 : -1);
  if (view.search && name === (boot.rtl ? "right" : "left")) return view.search.enter();
  if (name === "up" && !view.data.wizard) focusTab();
}

function scrollText(name) {
  const max = Math.max(0, view.scroll.offsetHeight - $("page").clientHeight);
  if (name === "up" && view.y === 0) return focusTab();
  view.y = Math.max(0, Math.min(max, view.y + (name === "down" ? 1 : -1) * rem(18)));
  view.scroll.style.transform = `translate3d(0,${-view.y}px,0)`;
  $("top").classList.toggle("away", view.y > 0);
}

function text(chars, whole) {
  const top = layers[layers.length - 1];
  if (top?.text) return top.text(chars, whole);
  if (top || view?.data.wizard || slide) return;
  if (view?.search) return view.search.api.set(whole ? chars : view.search.api.get() + chars);
  stack = [{ path: `search?q=${encodeURIComponent(chars)}` }];
  tabFocus = false;
  show();
}

let waiting = null;
addEventListener("keyup", (e) => {
  if (KEYS[e.key] !== "ok" || !waiting) return;
  const { item, timer } = waiting;
  clearTimeout(timer);
  waiting = null;
  activate(item);
});

addEventListener("keydown", (e) => {
  if (e.ctrlKey || e.altKey || e.metaKey) return;
  const name = KEYS[e.key];
  const typing = layers.at(-1)?.text || view?.search?.api.active;
  if (wake()) return e.preventDefault();
  if (e.key === "Backspace") {
    e.preventDefault();
    if (layers.at(-1)?.erase) return layers.at(-1).erase();
    if (view?.search && view.search.api.get()) return view.search.api.set([...view.search.api.get()].slice(0, -1).join(""));
    return press("back", e);
  }
  // OK held on something that has options opens them: many remotes have no Menu key.
  if (name === "ok" && !layers.length && !slide && !tabFocus && !view?.search?.api.active && focused?.item.menu) {
    e.preventDefault();
    if (e.repeat || waiting) return;
    const item = focused.item;
    waiting = { item, timer: setTimeout(() => { waiting = null; openMenu(item); }, 700) };
    return;
  }
  if (name) { e.preventDefault(); if (name !== "ok") typed = ""; if (e.repeat && (name === "ok" || name === "back")) return; return press(name, e); }
  if (e.key === " " && !typing) { e.preventDefault(); return press("play", e); }
  if ([...e.key].length === 1) { e.preventDefault(); text(e.key); }
});

let mouseAt = 0;
const mouse = () => Date.now() - mouseAt < 400;
addEventListener("mousemove", (e) => {
  if (!e.movementX && !e.movementY) return;
  mouseAt = Date.now();
  document.body.classList.add("mouse");
  wake();
  clearTimeout(mouse.timer);
  mouse.timer = setTimeout(() => document.body.classList.remove("mouse"), 3000);
});
addEventListener("wheel", (e) => { mouseAt = 0; press(e.deltaY > 0 ? "down" : "up"); }, { passive: true });

/* ---- life of the page ---------------------------------------------------------------------------- */
async function listen() {
  for (;;) {
    try {
      const { last, events } = await call(`/api/events?since=${eventId}`);
      if (last < eventId) await loadBoot();
      eventId = last;
      for (const e of events) {
        if (e.type === "toast") toast(e.text, e.icon);
        else if (e.type === "volume") volume(e);
        else if (e.type === "text") { wake(); text(e.text, true); if (e.enter) layers.at(-1)?.done?.(); }
        else if (e.type === "key") { if (!wake()) press({ volup: "", voldown: "" }[e.key] ?? e.key); }
        else if (e.type === "go") { wake(); layers.forEach((l) => l.close(null)); stack = [{ path: "home" }]; push(e.path); }
        else if (e.type === "alarm") alarm(e.text);
        else if (e.type === "sleep") saver(true);
        else if (e.type === "home") { wake(); layers.forEach((l) => l.close(null)); await loadBoot(); if (!view?.data.wizard) openTab("home"); }
      }
      if (events.some((e) => e.type === "refresh")) { lastInput = Date.now(); await loadBoot(); if (!layers.length && !view?.search && !slide) await show({ keep: true }); }
    } catch {
      await new Promise((r) => setTimeout(r, 1500));
    }
  }
}

setInterval(() => {
  const time = document.querySelector("#status .time");
  if (time) time.textContent = clock();
  const minutes = boot.settings?.screensaverMin;
  if (!$("saver").hidden && new Date().getSeconds() < 10) saver();
  if (minutes && $("saver").hidden && !slide && Date.now() - lastInput > minutes * 60000) saver();
}, 10000);
setInterval(() => loadBoot().catch(() => {}), 600000);

(async () => {
  for (;;) {
    try {
      eventId = (await call("/api/health")).ui ? eventId : 0;
      keyboards = await (await fetch("/keyboards.json")).json();
      await loadBoot();
      break;
    } catch { await new Promise((r) => setTimeout(r, 700)); }
  }
  if (location.hash.length > 1) stack = [{ path: decodeURIComponent(location.hash.slice(1)) }];
  if (!boot.onboarded) stack = [{ path: boot.start || "welcome" }];
  await show();
  listen();
})();
