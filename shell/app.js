"use strict";
/* PlumeTV — TV interface.
   Remote-first navigation: arrows + Enter (OK) + Esc (back).
   Strings in i18n/<code>.json (25 languages, RTL aware); pure logic in
   lib.js (settings, profiles/PIN, EPG parsing, search, equalizer,
   personalization, display modes). State persists in localStorage in
   this prototype; on the image it lives in ~/.config/plumetv/. */

const L = window.PlumeLib;
const MODELS = {
  zero:  { label: "Raspberry Pi Zero",     profile: "light" },
  zero2: { label: "Raspberry Pi Zero 2 W", profile: "light" },
  pi3:   { label: "Raspberry Pi 3",        profile: "light" },
  pi4:   { label: "Raspberry Pi 4",        profile: "full" },
  pi5:   { label: "Raspberry Pi 5",        profile: "full" },
};
const params = new URLSearchParams(location.search);
const model = MODELS[params.get("model")] ? params.get("model") : "zero";
const profile = MODELS[model].profile;
let lang = params.get("lang") || localStorage.getItem("plumetv-lang") || "en";
let strings = {};
let languages = [];

/* Fallback core catalog; the full catalog loads from
   catalog/index.json so the launcher code stays lean while the
   store grows (see docs/downloadable-apps.md). */
let CATALOG = [
  { id: "iptv", name: "IPTV", icon: "📡", type: "native", models: ["zero", "zero2", "pi3", "pi4", "pi5"], description: "TV channels from M3U playlists with EPG guide, recording and catch-up." },
  { id: "jellyfin", name: "Jellyfin", icon: "🎬", type: "native", models: ["zero", "zero2", "pi3", "pi4", "pi5"], description: "Your Jellyfin media library on the TV." },
  { id: "plex", name: "Plex", icon: "🍿", type: "native", models: ["zero", "zero2", "pi3", "pi4", "pi5"], description: "Your Plex media library on the TV." },
  { id: "youtube-lite", name: "YouTube (lite)", icon: "▶️", type: "native", models: ["zero", "zero2", "pi3", "pi4", "pi5"], description: "YouTube without a browser, built for Pi Zero." },
  { id: "radio", name: "Radio", icon: "📻", type: "native", models: ["zero", "zero2", "pi3", "pi4", "pi5"], description: "Internet radio and podcasts." },
  { id: "music", name: "Music & Podcasts", icon: "🎵", type: "native", models: ["zero", "zero2", "pi3", "pi4", "pi5"], description: "Local music, podcasts and internet radio." },
  { id: "usb-files", name: "USB Files", icon: "💾", type: "native", models: ["zero", "zero2", "pi3", "pi4", "pi5"], description: "Browse and play files from USB drives." },
  { id: "photos", name: "Photos", icon: "🖼️", type: "native", models: ["zero", "zero2", "pi3", "pi4", "pi5"], description: "Photo viewer and ambient slideshow." },
  { id: "meteo", name: "Weather", icon: "🌤️", type: "native", models: ["zero", "zero2", "pi3", "pi4", "pi5"], description: "Forecast readable from the couch." },
  { id: "retrogaming", name: "Retro", icon: "🕹️", type: "native", models: ["zero", "zero2", "pi3", "pi4", "pi5"], description: "Retro games with cores adapted to your Pi. Bring your own ROMs." },
  { id: "crunchyroll-web", name: "Crunchyroll (web)", icon: "🍥", type: "web", models: ["pi4", "pi5"], description: "Full-screen web app. Pi 4/5 only." },
  { id: "bilibili-web", name: "Bilibili (web)", icon: "📺", type: "web", models: ["pi4", "pi5"], description: "Full-screen web app. Pi 4/5 only." },
];

/* Demo live-TV data: on the image this comes from the user's M3U
   playlist + XMLTV EPG, parsed by lib.js exactly like here. */
const now = Date.now();
const iso = (ms) => new Date(ms).toISOString().replace(/[-:T]/g, "").slice(0, 14);
const DEMO_M3U = `#EXTM3U
#EXTINF:-1 tvg-id="demo1" group-title="General" catchup="default" catchup-days="7",Demo One
https://example.invalid/demo1.m3u8
#EXTINF:-1 tvg-id="demo2" group-title="Movies",Demo Movies
https://example.invalid/demo2.m3u8
#EXTINF:-1 tvg-id="demo3" group-title="Kids",Demo Kids
https://example.invalid/demo3.m3u8`;
const DEMO_XMLTV = `<tv>
<programme start="${iso(now - 1800e3)}" stop="${iso(now + 1800e3)}" channel="demo1"><title>Morning Show</title></programme>
<programme start="${iso(now + 1800e3)}" stop="${iso(now + 5400e3)}" channel="demo1"><title>News at Noon</title></programme>
<programme start="${iso(now - 3600e3)}" stop="${iso(now + 3600e3)}" channel="demo2"><title>The Great Film</title></programme>
<programme start="${iso(now - 900e3)}" stop="${iso(now + 2700e3)}" channel="demo3"><title>Cartoon Time</title></programme>
</tv>`;
const channels = L.parseM3U(DEMO_M3U);
const programmes = L.parseXMLTV(DEMO_XMLTV);

/* Built-in wallpaper gallery: CSS gradients (zero download, Pi Zero
   friendly). Searchable free sources (Openverse / Wikimedia Commons)
   are wired in docs/personalization.md with a local cache; applying a
   searched image stores its URL in settings.wallpaperUrl. */
const WALLPAPERS = [
  { id: "gradient", name: "Midnight", css: "linear-gradient(160deg,#10131f,#1b2138 60%,#232b4d)" },
  { id: "ocean", name: "Ocean", css: "linear-gradient(160deg,#062a3a,#0a4d68 60%,#088f8f)" },
  { id: "sunset", name: "Sunset", css: "linear-gradient(160deg,#2b1055,#7597de 55%,#ff7e5f)" },
  { id: "forest", name: "Forest", css: "linear-gradient(160deg,#0b2417,#14532d 60%,#3f6212)" },
  { id: "ember", name: "Ember", css: "linear-gradient(160deg,#1a0a0a,#571c1c 60%,#b45309)" },
  { id: "mono", name: "Mono", css: "linear-gradient(160deg,#0a0a0a,#262626 60%,#404040)" },
  { id: "plum", name: "Plum", css: "linear-gradient(160deg,#1e1033,#4c1d95 60%,#9d4edd)" },
  { id: "sand", name: "Sand", css: "linear-gradient(160deg,#292018,#57534e 60%,#a8a29e)" },
];
const THEMES = ["midnight", "ocean", "sunset", "forest", "mono"];

/* ---------- persistent state ---------- */
const store = {
  get(key, fallback) {
    try { return JSON.parse(localStorage.getItem(`plumetv-${key}`)) ?? fallback; }
    catch { return fallback; }
  },
  set(key, value) { localStorage.setItem(`plumetv-${key}`, JSON.stringify(value)); },
};
let settings = L.mergeSettings(store.get("settings", null));
let installed = new Set(store.get("installed", ["iptv", "jellyfin", "youtube-lite", "meteo", "music", "photos"]));
let favorites = store.get("favorites", ["demo1"]);
let recents = store.get("recents", []);
let continueWatching = store.get("continue", [
  { id: "demo-film", title: "The Great Film", app: "jellyfin", positionSec: 2400, durationSec: 7200, updatedAt: now },
]);
let profiles = store.get("profiles", null) || [
  L.makeProfile("Family", { id: "family" }),
  L.makeProfile("Kids", { id: "kids", kids: true, pin: "1234" }),
];
let activeProfileId = store.get("activeProfile", "family");
let recordings = store.get("recordings", []);
let currentView = "home";
let previousView = "home";
let searchQuery = "";
let reorderMode = false;
let openCategory = null; // settings category currently shown
let lastInputLabel = ""; // last gamepad button/stick, for button test
let idleTimer = null;
let sleepTimer = null;

const activeProfile = () => profiles.find((p) => p.id === activeProfileId) || profiles[0];
const saveSettings = () => store.set("settings", settings);

function t(key, vars = {}) {
  let s = strings[key] || key;
  for (const [k, v] of Object.entries(vars)) s = s.replaceAll(`{${k}}`, v);
  return s;
}

async function loadLanguage(code) {
  try {
    const res = await fetch(`i18n/${code}.json`);
    if (!res.ok) throw new Error(res.status);
    const data = await res.json();
    // Partial community translations fall back to English per key.
    if (code !== "en") {
      const en = await (await fetch("i18n/en.json")).json();
      strings = { ...en, ...data };
    } else strings = data;
    lang = code;
  } catch {
    strings = await (await fetch("i18n/en.json")).json();
    lang = "en";
  }
  localStorage.setItem("plumetv-lang", lang);
  document.documentElement.lang = lang;
  document.documentElement.dir = strings._rtl ? "rtl" : "ltr";
}

function compatibleApps() {
  return CATALOG.filter((a) => a.models.includes(model) &&
    L.profileCanUse(activeProfile(), a));
}

let storeCategory = "all";
/* Store country filter: "popular" (default recommendations for the
   user's country), "all" (every app, always available — PlumeTV
   never geo-blocks downloads), or an ISO country code. G key cycles. */
let storeCountryFilter = "popular";
const userCountry = () => L.resolveCountry(
  settings, navigator.language,
  Intl.DateTimeFormat().resolvedOptions().timeZone);
async function loadCatalog() {
  try {
    const r = await fetch("../catalog/index.json");
    if (!r.ok) return;
    const data = await r.json();
    if (Array.isArray(data.apps) && data.apps.length) {
      CATALOG = data.apps;
      render();
    }
  } catch { /* offline prototype: keep the fallback catalog */ }
}

/* ---------- rendering helpers ---------- */
function tile(item, badge, onClick) {
  const b = document.createElement("button");
  b.className = "tile";
  b.dataset.id = item.id;
  b.innerHTML = `<span class="icon">${item.icon || "📺"}</span>
    <span class="name"></span><span class="desc"></span>
    ${badge ? `<span class="badge">${badge}</span>` : ""}`;
  b.querySelector(".name").textContent = item.name || item.title || "";
  b.querySelector(".desc").textContent = item.description || item.desc || "";
  b.addEventListener("click", onClick || (() => openApp(item)));
  return b;
}

function row(titleKey, items, badgeFn) {
  if (!items.length) return null;
  const wrap = document.createElement("div");
  wrap.className = "row";
  const h = document.createElement("h2");
  h.textContent = t(titleKey);
  const grid = document.createElement("div");
  grid.className = `grid tiles-${settings.tileSize}`;
  items.forEach((item) => grid.appendChild(
    tile(item, badgeFn ? badgeFn(item) : null, item.onClick)));
  wrap.append(h, grid);
  return wrap;
}

function applyAppearance() {
  const wp = WALLPAPERS.find((w) => w.id === settings.wallpaper);
  document.body.style.background = settings.wallpaperUrl
    ? `center/cover url("${settings.wallpaperUrl}")`
    : (wp ? wp.css : "");
  document.body.dataset.theme = settings.theme;
  document.body.classList.toggle("high-contrast", settings.highContrast);
  document.body.classList.toggle("reduce-motion", settings.reduceMotion);
  document.body.style.fontSize = `${settings.uiZoom}%`;
  // TV safe area: base margin + user overscan compensation, so
  // nothing is ever clipped by the TV bezel (docs/ui-qa.md).
  const root = document.documentElement.style;
  root.setProperty("--safe-x", `${3.5 + settings.overscan * 0.5}vw`);
  root.setProperty("--safe-y", `${3 + settings.overscan * 0.5}vh`);
  const night = settings.nightMode === "on" ||
    (settings.nightMode === "auto" && (new Date().getHours() >= 22 || new Date().getHours() < 7));
  document.body.classList.toggle("night", night);
  document.body.classList.toggle("no-pointer", !settings.mousePointer);
  document.getElementById("weather").textContent =
    settings.showWeather ? "🌤️ 18°" : "";
  document.getElementById("clock").style.visibility =
    settings.showClock ? "visible" : "hidden";
}

function renderHome() {
  const host = document.getElementById("homeRows");
  host.innerHTML = "";
  const apps = L.orderApps(compatibleApps().filter((a) => installed.has(a.id)), settings);
  const favChannels = channels.filter((c) => favorites.includes(c.id))
    .map((c) => ({ ...c, icon: "⭐", description: channelDesc(c) }));
  const recentApps = recents.map((id) => CATALOG.find((a) => a.id === id))
    .filter((a) => a && compatibleApps().includes(a));
  const cont = continueWatching.map((i) => ({
    id: i.id, name: i.title, icon: "▶️",
    description: `${t("resume")} · ${L.resumeLabel(i)} ${t("left")}`,
  }));
  const rows = {
    favorites: () => row("favorites", favChannels),
    continue: () => row("continue_watching", cont),
    recent: () => row("recent", recentApps),
    apps: () => row(reorderMode ? "reorder_hint" : "apps",
      apps.map((a, i) => ({
        ...a,
        description: reorderMode ? `#${i + 1} · ${a.description}` : a.description,
        onClick: reorderMode ? () => moveFocusedApp(a.id) : undefined,
      }))),
  };
  settings.rows.forEach((r) => {
    const el = rows[r] && rows[r]();
    if (el) host.appendChild(el);
  });
}

function channelDesc(channel) {
  const { now: cur, next } = L.nowNext(programmes, channel.id, Date.now());
  if (!cur) return channel.group || "";
  const pct = L.progressPercent(cur, Date.now());
  return `${cur.title} · ${pct}%${next ? ` → ${next.title}` : ""}`;
}

function renderLive() {
  const grid = document.getElementById("liveGrid");
  grid.innerHTML = "";
  channels.forEach((c) => {
    const fav = favorites.includes(c.id);
    const el = tile(
      { ...c, icon: fav ? "⭐" : "📡", description: channelDesc(c) },
      c.catchup ? t("catchup") : null,
      () => openChannel(c));
    el.addEventListener("contextmenu", (e) => { e.preventDefault(); toggleFav(c.id); });
    grid.appendChild(el);
  });
}

function toggleFav(id) {
  favorites = L.toggleFavorite(favorites, id);
  store.set("favorites", favorites);
  render();
  show(currentView);
}

function openChannel(channel) {
  recents = L.pushRecent(recents, "iptv");
  store.set("recents", recents);
  const { now: cur } = L.nowNext(programmes, channel.id, Date.now());
  document.getElementById("appTitle").textContent = `📡 ${channel.name}`;
  document.getElementById("appDesc").textContent =
    `${cur ? cur.title : ""} — ${t("record_hint")}`;
  show("app");
}

/* Long-press / R key on a live channel schedules a recording;
   the backend plan (ffmpeg capture to USB/NAS) is in docs/features.md. */
function scheduleRecording(channel) {
  const { now: cur, next } = L.nowNext(programmes, channel.id, Date.now());
  const target = next || cur;
  if (!target) return;
  recordings = [...recordings, {
    channel: channel.id, title: target.title,
    start: target.start, stop: target.stop,
  }];
  store.set("recordings", recordings);
}

/* ---------- virtual keyboard (all 25 languages) ----------
   Remote/gamepad-first text entry for search, Wi-Fi, PINs and web
   apps: per-language layouts (AZERTY/QWERTZ, Cyrillic, Arabic RTL,
   Hebrew, Greek, Devanagari, Thai, kana, hangul jamo, pinyin),
   long-press accents, symbols/emoji rows, fast language switching
   and a microphone key for local dictation (whisper.cpp/Vosk via
   the voice-assistant stack — docs/voice-assistant.md). Text can
   also arrive from the phone remote (/api/text). */
let kbLang = null; // defaults to interface language
let kbMode = "letters"; // letters | symbols | emoji
let kbShift = false;

function startDictation(onText, hintEl) {
  if (hintEl) hintEl.textContent = `🎤 ${t("dictation")} — ${t("dictation_hint")}`;
  const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (Rec) {
    const rec = new Rec();
    rec.lang = kbLang || lang;
    rec.onresult = (e) => onText(e.results[0][0].transcript);
    rec.onerror = () => {};
    try { rec.start(); } catch { /* already running */ }
  }
  /* On the image there is no browser speech service: the local
     whisper.cpp/Vosk backend feeds the same onText callback.
     Push-to-talk on Pi Zero, wake word on quad-core models. */
}

function renderKeyboard(host, state, onChange, opts = {}) {
  if (!kbLang) kbLang = lang;
  host.innerHTML = "";
  host.dir = (kbLang === "ar" || kbLang === "he") ? "rtl" : "ltr";
  const rerender = (focusSel) => {
    renderKeyboard(host, state, onChange, opts);
    if (focusSel) host.querySelector(focusSel)?.focus();
  };
  const apply = (key) => {
    const next = L.applyTextKey(state, key);
    state.text = next.text; state.cursor = next.cursor;
    onChange(state);
    rerender(`[data-key="${CSS.escape(String(key))}"]`);
  };
  /* Pinyin candidates for Chinese input. */
  if (kbLang === "zh" && kbMode === "letters") {
    const token = (state.text.slice(0, state.cursor).match(/[a-z]+$/) || [""])[0];
    const cands = L.pinyinCandidates(token);
    if (cands.length) {
      const row = document.createElement("div");
      row.className = "kb-row";
      cands.forEach((hanzi) => {
        const b = document.createElement("button");
        b.className = "key tile candidate";
        b.textContent = hanzi;
        b.addEventListener("click", () => {
          state.text = state.text.slice(0, state.cursor - token.length) +
            hanzi + state.text.slice(state.cursor);
          state.cursor += hanzi.length - token.length;
          onChange(state); rerender(".key");
        });
        row.appendChild(b);
      });
      host.appendChild(row);
    }
  }
  L.keyboardRows(kbLang, kbMode).forEach((rowText) => {
    const row = document.createElement("div");
    row.className = "kb-row";
    [...rowText].forEach((ch) => {
      const label = kbShift && kbMode === "letters" ? ch.toUpperCase() : ch;
      const b = document.createElement("button");
      b.className = "key tile";
      b.dataset.key = label;
      b.textContent = label;
      let pressTimer = null, longPressed = false;
      b.addEventListener("pointerdown", () => {
        longPressed = false;
        pressTimer = setTimeout(() => {
          const variants = L.longPressVariants(ch);
          if (!variants.length) return;
          longPressed = true;
          host.innerHTML = "";
          const vrow = document.createElement("div");
          vrow.className = "kb-row";
          variants.forEach((v) => {
            const vb = document.createElement("button");
            vb.className = "key tile";
            vb.textContent = kbShift ? v.toUpperCase() : v;
            vb.addEventListener("click", () =>
              apply(kbShift ? v.toUpperCase() : v));
            vrow.appendChild(vb);
          });
          const back = document.createElement("button");
          back.className = "key tile wide";
          back.textContent = "←";
          back.addEventListener("click", () => rerender(".key"));
          vrow.appendChild(back);
          host.appendChild(vrow);
          vrow.querySelector(".key")?.focus();
        }, 500);
      });
      b.addEventListener("pointerup", () => clearTimeout(pressTimer));
      b.addEventListener("click", () => { if (!longPressed) apply(label); });
      row.appendChild(b);
    });
    host.appendChild(row);
  });
  const controls = document.createElement("div");
  controls.className = "kb-row";
  const ctl = (label, fn, wide) => {
    const b = document.createElement("button");
    b.className = `key tile${wide ? " wide" : ""}`;
    b.textContent = label;
    b.addEventListener("click", fn);
    controls.appendChild(b);
    return b;
  };
  ctl(`🌐 ${kbLang}`, () => {
    kbLang = L.nextKeyboardLang(kbLang,
      languages.length ? languages.map((l) => l.code) : null);
    rerender(".key");
  });
  ctl("🎤", () => startDictation((text) => {
    const next = L.applyTextKey(state, text);
    state.text = next.text; state.cursor = next.cursor;
    onChange(state); rerender(".key");
  }, opts.hintEl));
  ctl(kbShift ? "⇪" : "⇧", () => { kbShift = !kbShift; rerender(".key"); });
  ctl(kbMode === "symbols" ? "ABC" : "123", () => {
    kbMode = kbMode === "symbols" ? "letters" : "symbols"; rerender(".key");
  });
  ctl("😀", () => {
    kbMode = kbMode === "emoji" ? "letters" : "emoji"; rerender(".key");
  });
  ctl("␣", () => apply("space"), true);
  ctl("⌫", () => apply("backspace"));
  if (opts.onDone) ctl(`✓ ${t("done")}`, () => opts.onDone(state.text), true);
  if (opts.onCancel) ctl(`✕ ${t("cancel")}`, () => opts.onCancel(), true);
  host.appendChild(controls);
}

/* Generic text entry (Wi-Fi password, names, web-app fields…). */
let textEntryState = { text: "", cursor: 0 };
function openTextEntry(title, initial, opts = {}) {
  textEntryState = { text: initial || "", cursor: (initial || "").length };
  document.getElementById("textEntryTitle").textContent = title;
  const hint = document.getElementById("textEntryHint");
  hint.textContent = t("virtual_keyboard");
  const paint = () => {
    document.getElementById("textEntryBox").textContent = opts.password
      ? "●".repeat(textEntryState.text.length) : textEntryState.text;
  };
  paint();
  renderKeyboard(document.getElementById("textEntryKeyboard"),
    textEntryState, paint, {
      hintEl: hint,
      onDone: (text) => { show(previousView); opts.onDone?.(text); },
      onCancel: () => show(previousView),
    });
  show("textentry");
}

function renderSearch() {
  document.getElementById("searchBox").textContent = searchQuery || t("search_hint");
  const state = { text: searchQuery, cursor: searchQuery.length };
  renderKeyboard(document.getElementById("keyboard"), state, (s) => {
    searchQuery = s.text;
    document.getElementById("searchBox").textContent =
      searchQuery || t("search_hint");
    renderSearchResults();
  }, { hintEl: document.querySelector("#view-search .hint") });
  renderSearchResults();
}

function renderSearchResults() {
  const grid = document.getElementById("searchGrid");
  grid.innerHTML = "";
  const results = L.globalSearch(searchQuery, {
    iptv: channels.map((c) => ({ ...c, title: c.name })),
    jellyfin: continueWatching.map((i) => ({ ...i, name: i.title })),
    apps: compatibleApps(),
  });
  results.forEach((r) => grid.appendChild(tile(
    { id: r.id, name: r.title || r.name, icon: r.icon || "🔎",
      description: r.source },
    r.source, () => openApp(CATALOG.find((a) => a.id === r.id) || r))));
}

function storeTile(a) {
  const countries = L.appCountries(a);
  const where = L.isWorldwide(a) ? "🌍" : countries.slice(0, 3).join(" ");
  return tile(a,
    installed.has(a.id) ? t("installed")
      : `${t("install")}${a.size_kb ? ` · ${Math.max(1, Math.round(a.size_kb / 1024))} MB` : ""} · ${where}`);
}

function renderStore() {
  const host = document.getElementById("storeGrid");
  host.innerHTML = "";
  const country = userCountry();
  const apps = compatibleApps();
  const section = (title, list) => {
    if (!list.length) return;
    const h = document.createElement("h2");
    h.textContent = title;
    const grid = document.createElement("div");
    grid.className = `grid tiles-${settings.tileSize}`;
    list.forEach((a) => grid.appendChild(storeTile(a)));
    host.append(h, grid);
  };
  if (storeCountryFilter === "popular") {
    // Recommendations first, then literally everything: foreign apps
    // are never hidden or blocked, only ordered after local ones.
    section(t("popular_in_country", { country }),
      L.filterStoreApps(apps, { category: storeCategory,
        countryFilter: "popular", country }).slice(0, 24));
    section(t("all_countries"),
      L.filterStoreApps(apps, { category: storeCategory,
        countryFilter: "all", country }));
  } else if (storeCountryFilter === "all") {
    section(t("all_countries"),
      L.filterStoreApps(apps, { category: storeCategory,
        countryFilter: "all", country }));
  } else {
    section(`${t("country")}: ${storeCountryFilter}`,
      L.filterStoreApps(apps, { category: storeCategory,
        countryFilter: storeCountryFilter, country }));
  }
  document.getElementById("storeHint").textContent =
    `${t("store_hint", { model: MODELS[model].label, profile })} ` +
    `[${storeCategory} · ${storeCountryFilter}] ${t("store_country_hint")}`;
}

function renderProfiles() {
  const grid = document.getElementById("profilesGrid");
  grid.innerHTML = "";
  profiles.forEach((p) => grid.appendChild(tile(
    { id: p.id, name: p.name, icon: p.kids ? "🧒" : "👤",
      description: p.kids ? t("kids_profile") : t("standard_profile") },
    p.id === activeProfileId ? "✓" : (p.pinHash ? "🔒" : null),
    () => selectProfile(p))));
  grid.appendChild(tile(
    { id: "add-profile", name: t("add_profile"), icon: "➕", description: "" },
    null, addProfile));
  /* Guest mode: temporary profile, auto-erased at session expiry;
     guest history/favorites never touch the real profiles. */
  grid.appendChild(tile(
    { id: "guest", name: t("guest_mode"), icon: "👋",
      description: `${settings.guestSessionMin} min` },
    null, startGuestSession));
}

function selectProfile(p) {
  if (p.pinHash && p.id !== activeProfileId) return askPin(p, () => activate(p));
  activate(p);
}

function activate(p) {
  activeProfileId = p.id;
  store.set("activeProfile", activeProfileId);
  render();
  show("home");
}

let guestSession = null;
function startGuestSession() {
  guestSession = L.makeGuestSession(Date.now(), settings.guestSessionMin);
  const guest = L.makeProfile(t("guest_mode"), { id: "guest" });
  profiles = [...profiles.filter((p) => p.id !== "guest"), guest];
  activate(guest);
  setTimeout(() => {
    if (guestSession && L.guestExpired(guestSession, Date.now())) {
      guestSession = null; // history/favorites erased with the session
      profiles = profiles.filter((p) => p.id !== "guest");
      if (activeProfileId === "guest") activate(profiles[0]);
      render();
    }
  }, settings.guestSessionMin * 60000);
}

function addProfile() {
  const name = `${t("profile")} ${profiles.length + 1}`;
  profiles = [...profiles, L.makeProfile(name)];
  store.set("profiles", profiles);
  renderProfiles();
  show("profiles");
}

function askPin(p, onOk) {
  const pad = document.getElementById("pinPad");
  pad.classList.remove("hidden");
  pad.innerHTML = `<p class="hint">${t("enter_pin")} — ${p.name}</p>`;
  let entered = "";
  const display = document.createElement("div");
  display.className = "pin-display";
  pad.appendChild(display);
  "1234567890".split("").concat(["⌫", "OK"]).forEach((k) => {
    const b = document.createElement("button");
    b.className = "key tile";
    b.textContent = k;
    b.addEventListener("click", () => {
      if (k === "⌫") entered = entered.slice(0, -1);
      else if (k === "OK") {
        if (L.checkPin(p, entered)) { pad.classList.add("hidden"); onOk(); }
        else { entered = ""; display.textContent = "✗"; return; }
      } else if (entered.length < 8) entered += k;
      display.textContent = "●".repeat(entered.length);
    });
    pad.appendChild(b);
  });
  pad.querySelector(".key")?.focus();
}

/* ---------- settings ---------- */
const SETTINGS_CATEGORIES = [
  { id: "personalize", icon: "🎨", key: "personalize", descKey: "personalize_desc" },
  { id: "display", icon: "🖥️", key: "display", descKey: "display_desc" },
  { id: "sound", icon: "🔊", key: "sound", descKey: "sound_desc" },
  { id: "network", icon: "🛜", key: "wifi", descKey: "wifi_desc" },
  { id: "controllers", icon: "🎮", key: "controllers", descKey: "controllers_desc" },
  { id: "profiles", icon: "👤", key: "profiles", descKey: "profiles_hint" },
  { id: "accessibility", icon: "♿", key: "accessibility", descKey: "accessibility_desc" },
  { id: "system", icon: "⚙️", key: "system", descKey: "system_desc" },
  { id: "language", icon: "🌐", key: "language", descKey: "language_desc" },
  { id: "updates", icon: "🔄", key: "updates", descKey: "updates_desc" },
  { id: "about", icon: "ℹ️", key: "about", descKey: "about_desc" },
];

/* Control schema: cycle = pick from list, toggle = on/off,
   range = numeric step. Left/Right on the remote adjusts. */
function controlsFor(category) {
  const modes = ["auto", ...L.DEMO_MODES];
  const resolutions = ["auto", ...new Set(L.DEMO_MODES.map((m) => m.split("@")[0]))];
  const rates = ["auto", "24", "25", "30", "50", "60"];
  switch (category) {
    case "display": return [
      { key: "resolution", label: t("resolution"), type: "cycle", options: resolutions },
      { key: "refreshRate", label: t("refresh_rate"), type: "cycle", options: rates },
      { key: "frameRateMatch", label: t("frame_rate_match"), type: "toggle" },
      { key: "vrr", label: `${t("vrr")}${L.VRR_SUPPORT[model] ? "" : ` (${t("not_supported")})`}`, type: "toggle", disabled: !L.VRR_SUPPORT[model] },
      { key: "hdr", label: "HDR", type: "toggle" },
      { key: "overscan", label: t("overscan"), type: "range", min: 0, max: 10, step: 1, unit: "%" },
      { key: "cecWake", label: t("cec_wake"), type: "toggle" },
      { key: "cecSleep", label: t("cec_sleep"), type: "toggle" },
      { key: "cecVolume", label: t("cec_volume"), type: "toggle" },
      { key: "_modes", label: t("detected_modes"), type: "info", value: modes.slice(1).join("  ") },
    ];
    case "sound": return [
      { key: "audioOutput", label: t("audio_output"), type: "cycle", options: ["hdmi", "analog", "bluetooth", "usb"] },
      { key: "volume", label: t("volume"), type: "range", min: 0, max: 100, step: 5, unit: "%" },
      { key: "passthrough", label: t("passthrough"), type: "toggle" },
      { key: "audioDelayMs", label: t("audio_delay"), type: "range", min: -500, max: 500, step: 25, unit: " ms" },
      { key: "eqPreset", label: t("equalizer"), type: "cycle", options: Object.keys(L.EQ_PRESETS),
        onChange: (v) => { settings.eqBands = L.applyEqPreset(v); } },
      ...L.EQ_BANDS.map((freq, i) => ({
        key: `_eq${i}`, label: `${freq >= 1000 ? `${freq / 1000} kHz` : `${freq} Hz`}`,
        type: "range", min: -12, max: 12, step: 1, unit: " dB",
        get: () => settings.eqBands[i],
        set: (v) => { settings.eqBands[i] = v; settings.eqPreset = "custom"; },
      })),
    ];
    case "network": return [
      { key: "_wifi", label: "Wi-Fi", type: "action",
        run: () => openTextEntry(t("wifi_password"), "",
          { password: true,
            onDone: () => { document.getElementById("footer").textContent =
              "Wi-Fi ✓"; } }) },
      { key: "_eth", label: "Ethernet", type: "info", value: t("ethernet_desc") },
      { key: "dns", label: "DNS", type: "cycle", options: ["auto", "1.1.1.1", "9.9.9.9", "custom"] },
      { key: "vpn", label: "VPN", type: "cycle", options: ["off", "wireguard", "openvpn"] },
      { key: "proxy", label: t("proxy"), type: "info", value: settings.proxy || "—" },
      { key: "bluetooth", label: "Bluetooth", type: "toggle" },
    ];
    case "controllers": return [
      { key: "gamepad", label: t("gamepad"), type: "toggle" },
      { key: "buttonLayout", label: t("button_layout"), type: "cycle",
        options: ["standard", "swap-ab"] },
      { key: "stickDeadzone", label: t("stick_deadzone"), type: "range",
        min: 5, max: 80, step: 5, unit: "%" },
      { key: "vibration", label: t("vibration"), type: "toggle" },
      { key: "_vibtest", label: t("test_vibration"), type: "action",
        run: testVibration },
      { key: "mousePointer", label: t("mouse_pointer"), type: "toggle",
        onChange: applyAppearance },
      { key: "bluetooth", label: "Bluetooth", type: "toggle" },
      { key: "_pair", label: t("pair_bluetooth"), type: "info",
        value: t("pair_bluetooth_desc") },
      { key: "_devices", label: t("detected_devices"), type: "info",
        value: detectedDevicesLabel() },
      { key: "_btntest", label: t("button_test"), type: "info",
        value: lastInputLabel || t("press_any_button") },
      { key: "_kbmouse", label: t("keyboard_mouse_desc"), type: "info",
        value: t("input_hint") },
    ];
    case "accessibility": return [
      { key: "subtitles", label: t("subtitles"), type: "toggle" },
      { key: "subtitleSize", label: t("subtitle_size"), type: "cycle", options: ["small", "medium", "large", "xlarge"] },
      { key: "subtitleColor", label: t("subtitle_color"), type: "cycle", options: ["white", "yellow", "cyan", "green"] },
      { key: "uiZoom", label: t("ui_zoom"), type: "range", min: 80, max: 150, step: 5, unit: "%" },
      { key: "highContrast", label: t("high_contrast"), type: "toggle" },
      { key: "reduceMotion", label: t("reduce_motion"), type: "toggle" },
    ];
    case "personalize": return [
      { key: "theme", label: t("theme"), type: "cycle", options: THEMES },
      { key: "tileSize", label: t("tile_size"), type: "cycle", options: ["small", "medium", "large"] },
      { key: "showClock", label: t("show_clock"), type: "toggle" },
      { key: "showWeather", label: t("show_weather"), type: "toggle" },
      { key: "country", label: t("country"), type: "cycle",
        options: ["auto", ...L.COUNTRIES] },
      { key: "_reorder", label: t("reorder_apps"), type: "action",
        run: () => { reorderMode = true; settings.appOrder = L.orderApps(
          compatibleApps().filter((a) => installed.has(a.id)), settings).map((a) => a.id);
          saveSettings(); render(); show("home"); } },
      { key: "_wallpapers", label: t("wallpaper_gallery"), type: "action", run: renderWallpapers },
    ];
    case "system": return [
      { key: "screensaverMin", label: t("screensaver"), type: "cycle", options: [0, 5, 10, 15, 30], unit: " min" },
      { key: "ambient", label: t("ambient_mode"), type: "toggle" },
      { key: "nightMode", label: t("night_mode"), type: "cycle", options: ["auto", "on", "off"] },
      { key: "sleepTimerMin", label: t("sleep_timer"), type: "cycle", options: [0, 15, 30, 60, 90, 120], unit: " min",
        onChange: armSleepTimer },
      { key: "remoteServer", label: t("phone_remote"), type: "toggle" },
      { key: "phoneNotifications", label: t("phone_notifications"), type: "toggle" },
      { key: "notificationsDnd", label: t("notifications_dnd"), type: "cycle",
        options: ["off", "night", "always"] },
      { key: "offlineQuotaGb", label: t("offline_quota"), type: "range",
        min: 1, max: 128, step: 1, unit: " GB" },
      { key: "guestSessionMin", label: t("guest_session"), type: "cycle",
        options: [30, 60, 120, 240, 480], unit: " min" },
      { key: "castReceiver", label: t("cast_receiver"), type: "toggle" },
      { key: "aiProvider", label: t("ai_provider"), type: "cycle",
        options: Object.keys(L.AI_PROVIDERS)
          .filter((id) => L.AI_PROVIDERS[id].available) },
      { key: "aiConsent", label: t("ai_consent"), type: "toggle" },
      { key: "_aiKey", label: t("ai_api_key"), type: "action",
        run: () => openTextEntry(t("ai_api_key"), "",
          { password: true, onDone: (key) => {
            // Separate local store, never in settings or exports.
            // On the image: encrypted file (docs/ai-assistants.md).
            localStorage.setItem("plumetv-ai-key", key);
            show("settings"); renderSettings();
          } }) },
      { key: "timeFormat", label: t("time_format"), type: "cycle", options: ["24h", "12h"] },
      { key: "_tour", label: t("replay_tour"), type: "action",
        run: () => startOnboarding("tour") },
      { key: "_backup", label: t("backup_settings"), type: "action", run: exportSettings },
      { key: "_import", label: t("import_settings"), type: "action",
        run: importSettings },
      { key: "_storage", label: t("storage"), type: "info", value: t("storage_desc") },
      { key: "_apps", label: t("apps_permissions"), type: "info", value: t("apps_permissions_desc") },
    ];
    case "updates": return [
      { key: "_version", label: t("current_version",
          { version: PLUMETV_VERSION }), type: "info",
        value: updateStatus },
      { key: "updateChannel", label: t("update_channel"), type: "cycle",
        options: ["stable", "prerelease"] },
      { key: "autoUpdates", label: t("auto_updates"), type: "toggle" },
      { key: "_check", label: t("check_updates"), type: "action",
        run: checkForUpdates },
    ];
    default: return [];
  }
}

/* OTA: the shell checks GitHub Releases; the image-side
   system/ota.py downloads, verifies checksum/signature, backs up,
   swaps and rolls back on unhealthy boots (docs/ota.md). */
const PLUMETV_VERSION = "0.2.0";
let updateStatus = "";
async function checkForUpdates() {
  updateStatus = "…";
  openSettingsCategory("updates");
  try {
    const res = await fetch(
      "https://api.github.com/repos/Nathplay15/PlumeTV/releases?per_page=20");
    const found = L.pickRelease(await res.json(), PLUMETV_VERSION,
      settings.updateChannel);
    updateStatus = found
      ? t("update_available", { version: found.version })
      : t("up_to_date");
  } catch { updateStatus = t("up_to_date"); }
  openSettingsCategory("updates");
  document.querySelector("#settingsPanel .control")?.focus();
}

function renderSettings() {
  const grid = document.getElementById("settingsGrid");
  grid.innerHTML = "";
  SETTINGS_CATEGORIES.forEach((c) => grid.appendChild(tile(
    { id: c.id, name: t(c.key), icon: c.icon,
      description: t(c.descKey, { model: MODELS[model].label }) },
    null, () => openSettingsCategory(c.id))));
  const picker = document.getElementById("languageGrid");
  picker.innerHTML = "";
  languages.forEach((l) => picker.appendChild(tile(
    { id: `lang-${l.code}`, name: l.name, icon: "🌐", description: l.code },
    l.code === lang ? "✓" : null,
    async () => { await loadLanguage(l.code); render(); show("settings"); })));
}

function detectedDevicesLabel() {
  const pads = (navigator.getGamepads ? [...navigator.getGamepads()] : [])
    .filter(Boolean);
  if (!pads.length) return t("no_device_detected");
  return pads.map((p) => {
    const info = L.identifyController(p.id);
    return `🎮 ${p.id.replace(/\s*\(Vendor:.*\)$/, "")} [${info.family}]`;
  }).join(" · ");
}

function testVibration() {
  if (!settings.vibration) return;
  const pad = (navigator.getGamepads ? [...navigator.getGamepads()] : [])
    .filter(Boolean)
    .find((p) => p.vibrationActuator && p.vibrationActuator.playEffect);
  if (pad) {
    pad.vibrationActuator.playEffect("dual-rumble", {
      duration: 350, strongMagnitude: 0.7, weakMagnitude: 0.4,
    }).catch(() => {});
  } else if (navigator.vibrate) navigator.vibrate(200);
}

function openSettingsCategory(category) {
  openCategory = category;
  if (category === "language") return toggleLanguagePicker();
  if (category === "profiles") { renderProfiles(); return show("profiles"); }
  if (category === "about") {
    return openApp({ name: t(category), icon: "ℹ️",
      description: `${t("about_desc", { model: MODELS[model].label })} · ` +
        t("current_version", { version: PLUMETV_VERSION }) });
  }
  const panel = document.getElementById("settingsPanel");
  panel.innerHTML = "";
  const h = document.createElement("h2");
  h.textContent = t(SETTINGS_CATEGORIES.find((c) => c.id === category).key);
  panel.appendChild(h);
  const list = document.createElement("div");
  list.className = "control-list";
  controlsFor(category).forEach((ctl) => list.appendChild(controlRow(ctl, category)));
  panel.appendChild(list);
  list.querySelector(".control")?.focus();
}

function controlValue(ctl) {
  if (ctl.type === "info") return ctl.value;
  const v = ctl.get ? ctl.get() : settings[ctl.key];
  if (ctl.type === "toggle") return v ? t("on") : t("off");
  return `${v}${ctl.unit || ""}`;
}

function controlRow(ctl, category) {
  const b = document.createElement("button");
  b.className = "control tile";
  b.disabled = Boolean(ctl.disabled);
  b.innerHTML = `<span class="name"></span><span class="value"></span>`;
  b.querySelector(".name").textContent = ctl.label;
  b.querySelector(".value").textContent = controlValue(ctl);
  const adjust = (delta) => {
    if (ctl.type === "action") return ctl.run();
    if (ctl.type === "info" || ctl.disabled) return;
    if (ctl.type === "toggle") settings[ctl.key] = !settings[ctl.key];
    else if (ctl.type === "cycle") {
      const i = ctl.options.indexOf(settings[ctl.key]);
      settings[ctl.key] = ctl.options[
        (i + delta + ctl.options.length) % ctl.options.length];
    } else if (ctl.type === "range") {
      const cur = ctl.get ? ctl.get() : settings[ctl.key];
      const next = L.clamp(cur + delta * ctl.step, ctl.min, ctl.max);
      if (ctl.set) ctl.set(next); else settings[ctl.key] = next;
    }
    if (ctl.onChange) ctl.onChange(settings[ctl.key]);
    saveSettings();
    applyAppearance();
    b.querySelector(".value").textContent = controlValue(ctl);
    if (category === "sound") renderEqNote();
  };
  b.addEventListener("click", () => adjust(1));
  b.addEventListener("keydown", (e) => {
    if (e.key === "ArrowLeft") { e.preventDefault(); e.stopPropagation(); adjust(-1); }
    if (e.key === "ArrowRight") { e.preventDefault(); e.stopPropagation(); adjust(1); }
  });
  return b;
}

function renderEqNote() {
  // Backend summary for the sound panel (PipeWire full / ALSA light).
  const cfg = L.eqBackendConfig(settings, profile);
  document.getElementById("footer").textContent =
    `${t("equalizer")}: ${cfg.backend} · ${cfg.bands.map((b) => `${b.freq}Hz ${b.gainDb}dB`).join(" · ")}`;
}

function renderWallpapers() {
  const panel = document.getElementById("settingsPanel");
  panel.innerHTML = `<h2>${t("wallpaper_gallery")}</h2>
    <p class="hint">${t("wallpaper_hint")}</p>`;
  const grid = document.createElement("div");
  grid.className = "grid";
  WALLPAPERS.forEach((w) => {
    const b = tile({ id: w.id, name: w.name, icon: "🖼️", description: "" },
      settings.wallpaper === w.id && !settings.wallpaperUrl ? "✓" : null,
      () => {
        settings.wallpaper = w.id;
        settings.wallpaperUrl = "";
        saveSettings(); applyAppearance(); renderWallpapers();
        document.querySelector("#settingsPanel .tile")?.focus();
      });
    b.style.background = w.css;
    grid.appendChild(b);
  });
  const online = tile({ id: "online", name: t("online_wallpapers"),
    icon: "🌐", description: "Openverse" }, null,
    () => openTextEntry(t("online_wallpapers"), "mountain", {
      onDone: async (query) => {
        show("settings");
        try {
          const data = await (await fetch(
            L.openverseSearchUrl(query || "nature"))).json();
          const results = L.parseOpenverse(data).slice(0, 24);
          // Capped local cache index (50 MB budget, oldest evicted).
          const cache = store.get("wallpaperCache", []);
          results.forEach((r) => cache.push(
            { id: r.id, sizeMb: 2, lastUsed: Date.now() }));
          const evict = new Set(L.wallpaperCacheEvictions(cache));
          store.set("wallpaperCache",
            cache.filter((e) => !evict.has(e.id)));
          renderWallpapers();
          const grid2 = document.querySelector("#settingsPanel .grid");
          results.forEach((r) => {
            const b = tile({ id: `wp-${r.id}`, name: r.title || r.id,
              icon: "🖼️", description: r.license }, null, () => {
              settings.wallpaperUrl = r.url;
              saveSettings(); applyAppearance(); renderWallpapers();
            });
            b.style.backgroundImage = `url(${r.url})`;
            b.style.backgroundSize = "cover";
            grid2.appendChild(b);
          });
        } catch { renderWallpapers(); }
      } }));
  grid.appendChild(online);
  panel.appendChild(grid);
  grid.querySelector(".tile")?.focus();
}

function exportSettings() {
  const blob = new Blob([JSON.stringify(
    { settings, profiles: profiles.map(({ pinHash, ...p }) => p),
      favorites, installed: [...installed] }, null, 2)],
    { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "plumetv-backup.json";
  a.click();
  URL.revokeObjectURL(a.href);
}

function importSettings() {
  const input = document.createElement("input");
  input.type = "file";
  input.accept = "application/json";
  input.addEventListener("change", async () => {
    try {
      const payload = JSON.parse(await input.files[0].text());
      settings = L.mergeSettings(payload.settings || payload);
      saveSettings(); applyAppearance(); render();
      show("settings"); renderSettings();
    } catch { /* invalid backup file: keep current settings */ }
  });
  input.click();
}

function toggleLanguagePicker() {
  const picker = document.getElementById("languageGrid");
  picker.classList.toggle("hidden");
  if (!picker.classList.contains("hidden")) picker.querySelector(".tile")?.focus();
}

/* Fire Stick-style free reordering: in reorder mode, Left/Right moves
   the focused app, Enter/Esc leaves the mode. Order persists. */
function moveFocusedApp(id) {
  // Clicking in reorder mode pins/unpins; arrows do the moving.
  settings.pinned = settings.pinned.includes(id)
    ? settings.pinned.filter((p) => p !== id)
    : [...settings.pinned, id];
  saveSettings();
  renderHome();
  document.querySelector(`#homeRows [data-id="${id}"]`)?.focus();
}

function reorderByArrow(delta) {
  const id = document.activeElement?.dataset?.id;
  if (!id || !settings.appOrder.includes(id)) return false;
  settings.appOrder = L.moveApp(settings.appOrder, id, delta);
  settings.pinned = settings.pinned.filter((p) => settings.appOrder.includes(p));
  saveSettings();
  renderHome();
  document.querySelector(`#homeRows [data-id="${id}"]`)?.focus();
  return true;
}

/* ---------- ambient / screensaver / sleep ---------- */
function armIdle() {
  clearTimeout(idleTimer);
  document.getElementById("ambient").classList.add("hidden");
  if (!settings.screensaverMin) return;
  idleTimer = setTimeout(() => {
    if (settings.ambient) {
      document.getElementById("ambient").classList.remove("hidden");
      tickClock();
    }
  }, settings.screensaverMin * 60000);
}

function armSleepTimer() {
  clearTimeout(sleepTimer);
  if (!settings.sleepTimerMin) return;
  sleepTimer = setTimeout(() => {
    document.getElementById("ambient").classList.remove("hidden");
    tickClock();
  }, settings.sleepTimerMin * 60000);
}

/* ---------- navigation ---------- */
function render() {
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    el.textContent = t(el.dataset.i18n);
  });
  document.getElementById("modelLabel").textContent = MODELS[model].label;
  document.getElementById("footer").textContent =
    t("footer", { profile });
  document.getElementById("profileChip").textContent =
    `${activeProfile().kids ? "🧒" : "👤"} ${activeProfile().name}`;
  applyAppearance();
  renderHome();
  renderLive();
  renderSearch();
  renderStore();
  renderSettings();
  renderProfiles();
}

function show(view) {
  if (view !== currentView) previousView = currentView;
  currentView = view;
  document.querySelectorAll(".view").forEach((v) => v.classList.add("hidden"));
  document.getElementById(`view-${view}`).classList.remove("hidden");
  document.querySelectorAll(".tab").forEach((tab) =>
    tab.classList.toggle("active", tab.dataset.view === view));
  document.querySelector(`#view-${view} .tile, #view-${view} .control`)?.focus();
  armIdle();
}

function openApp(app) {
  if (!app) return;
  if (currentView === "store" && !installed.has(app.id)) {
    installed.add(app.id);
    store.set("installed", [...installed]);
    render();
    show("store");
    return;
  }
  if (app.id) {
    recents = L.pushRecent(recents, app.id);
    store.set("recents", recents);
  }
  document.getElementById("appTitle").textContent = `${app.icon || ""} ${app.name || app.title || ""}`;
  document.getElementById("appDesc").textContent = app.description || "";
  show("app");
}

document.querySelectorAll(".tab").forEach((tab) =>
  tab.addEventListener("click", () => show(tab.dataset.view)));
document.getElementById("profileChip").addEventListener("click", () => show("profiles"));

/* ---------- input: remote, gamepad, keyboard, mouse ----------
   Every device maps to abstract actions (lib.js): directions move
   focus, confirm clicks, back goes back, context = favorite/options,
   search opens search, tabPrev/tabNext switch sections, pageUp/
   pageDown jump a screenful. See docs/input.md for the full matrix. */
const VIEWS = ["home", "live", "search", "store", "settings"];

function focusablesNow() {
  return [...document.querySelectorAll(
    `#view-${currentView} .tile, #view-${currentView} .control, nav .tab, #profileChip`)]
    .filter((el) => el.offsetParent !== null && !el.disabled);
}

function moveFocus(action) {
  const focusables = focusablesNow();
  const idx = focusables.indexOf(document.activeElement);
  if (idx === -1) { focusables[0]?.focus(); return; }
  const grid = document.querySelector(`#view-${currentView} .grid:not(.hidden)`);
  const cols = Math.max(1, Math.round((grid?.clientWidth || 240) / 240));
  const delta = { right: 1, left: -1, down: cols, up: -cols,
    pageDown: cols * 3, pageUp: -cols * 3 }[action];
  if (delta === undefined) return;
  const next = Math.min(focusables.length - 1, Math.max(0, idx + delta));
  focusables[next]?.focus();
  focusables[next]?.scrollIntoView({ block: "nearest" });
}

function handleAction(action) {
  if (!action) return;
  armIdle();
  if (action === "back") {
    if (reorderMode) { reorderMode = false; renderHome(); show("home"); return; }
    if (currentView === "app") show(previousView === "app" ? "home" : previousView);
    else if (currentView !== "home") show("home");
    return;
  }
  if (action === "home") { reorderMode = false; show("home"); return; }
  if (action === "search") { show("search"); return; }
  if (action === "menu") { show("settings"); return; }
  if (action === "tabPrev" || action === "tabNext") {
    const i = VIEWS.indexOf(currentView);
    const base = i === -1 ? 0 : i;
    show(VIEWS[(base + (action === "tabNext" ? 1 : VIEWS.length - 1)) % VIEWS.length]);
    return;
  }
  if (action === "context") {
    const id = document.activeElement?.dataset?.id;
    if (currentView === "live" && id) toggleFav(id);
    return;
  }
  if (action === "confirm") { document.activeElement?.click(); return; }
  if (reorderMode && (action === "left" || action === "right")) {
    reorderByArrow(action === "right" ? 1 : -1);
    return;
  }
  /* Left/Right on a focused settings control adjusts its value,
     exactly like the remote; up/down moves between controls. */
  if ((action === "left" || action === "right") &&
      document.activeElement?.classList.contains("control")) {
    document.activeElement.dispatchEvent(new KeyboardEvent("keydown", {
      key: action === "right" ? "ArrowRight" : "ArrowLeft", bubbles: true,
    }));
    return;
  }
  moveFocus(action);
}

/* Focus QA: focused element always scrolled into the safe area,
   and focus is never lost to <body> when a view re-renders —
   remote/gamepad/keyboard navigation stays coherent. */
document.addEventListener("focusin", (e) => {
  e.target.scrollIntoView?.({ block: "nearest", inline: "nearest" });
});
document.addEventListener("focusout", () => {
  setTimeout(() => {
    if (document.activeElement === document.body) {
      document.querySelector(
        `#view-${currentView} .tile, #view-${currentView} .control, ` +
        `#view-${currentView} .key`)?.focus();
    }
  }, 0);
});

document.addEventListener("keydown", (e) => {
  armIdle();
  /* Type-to-search: printable keys edit the query in the search view
     (physical keyboard), Backspace deletes, Esc still goes back. */
  if (currentView === "search" && !e.ctrlKey && !e.metaKey && !e.altKey) {
    if (e.key === "Backspace") {
      e.preventDefault();
      searchQuery = searchQuery.slice(0, -1);
      renderSearch();
      document.querySelector("#keyboard .key")?.focus();
      return;
    }
    if (e.key.length === 1 && e.key !== " ") {
      e.preventDefault();
      searchQuery += e.key;
      renderSearch();
      document.querySelector("#keyboard .key")?.focus();
      return;
    }
  }
  if (e.key === "Backspace") { handleAction("back"); return; }
  const key = e.key.toLowerCase();
  if (key === "f" && currentView === "live") { handleAction("context"); return; }
  if (key === "c" && currentView === "store") {
    const cats = ["all", ...new Set(compatibleApps().map((a) => a.category).filter(Boolean))];
    storeCategory = cats[(cats.indexOf(storeCategory) + 1) % cats.length];
    renderStore();
    document.querySelector("#view-store .tile")?.focus();
    return;
  }
  if (key === "g" && currentView === "store") {
    const filters = ["popular", "all", ...L.catalogCountries(compatibleApps())];
    storeCountryFilter =
      filters[(filters.indexOf(storeCountryFilter) + 1) % filters.length];
    renderStore();
    document.querySelector("#view-store .tile")?.focus();
    return;
  }
  if (key === "r" && currentView === "live") {
    const c = channels.find((ch) => ch.id === document.activeElement?.dataset?.id);
    if (c) scheduleRecording(c);
    return;
  }
  const action = L.keyboardAction(e.key);
  if (action) {
    /* Left/Right on a settings control adjusts it (its own handler);
       everywhere else arrows move focus. Enter/Space click natively. */
    if ((action === "left" || action === "right") &&
        document.activeElement?.classList.contains("control")) return;
    if (action === "confirm") return; // native button activation
    e.preventDefault();
    handleAction(action);
  }
});

/* Gamepads: poll the standard mapping (Xbox/PlayStation/Nintendo/
   8BitDo/arcade/generic HID all normalize to it via kernel drivers +
   SDL gamecontrollerdb on the image). Edge-triggered buttons,
   triggers thresholded, left stick with deadzone + key repeat. */
const padState = new Map(); // index -> {buttons:Set, axisDir, axisSince, lastRepeat}
function pollGamepads(nowMs) {
  requestAnimationFrame(pollGamepads);
  if (!settings.gamepad || !navigator.getGamepads) return;
  for (const pad of navigator.getGamepads()) {
    if (!pad || !pad.connected) continue;
    let st = padState.get(pad.index);
    if (!st) {
      st = { buttons: new Set(), axisDir: null, axisSince: 0, lastRepeat: 0 };
      padState.set(pad.index, st);
    }
    pad.buttons.forEach((btn, i) => {
      const pressed = btn.pressed || btn.value > 0.5;
      if (pressed && !st.buttons.has(i)) {
        st.buttons.add(i);
        lastInputLabel = `🎮 ${L.identifyController(pad.id).family} · button ${i}` +
          ` → ${L.gamepadAction(i, settings) || "—"}`;
        if (currentView === "settings" && openCategory === "controllers") {
          openSettingsCategory("controllers");
        }
        handleAction(L.gamepadAction(i, settings));
      } else if (!pressed) st.buttons.delete(i);
    });
    const dir = L.axesToDirection(pad.axes[0], pad.axes[1], settings.stickDeadzone);
    if (dir !== st.axisDir) {
      st.axisDir = dir;
      st.axisSince = nowMs;
      st.lastRepeat = nowMs;
      if (dir) {
        lastInputLabel = `🎮 ${L.identifyController(pad.id).family} · stick ${dir}`;
        handleAction(dir);
      }
    } else if (dir && nowMs - st.axisSince > 450 && nowMs - st.lastRepeat > 140) {
      st.lastRepeat = nowMs;
      handleAction(dir);
    }
  }
}
window.addEventListener("gamepadconnected", (e) => {
  lastInputLabel = `🎮 ${e.gamepad.id}`;
  if (currentView === "settings" && openCategory === "controllers") {
    openSettingsCategory("controllers");
  }
});
window.addEventListener("gamepaddisconnected", (e) => {
  padState.delete(e.gamepad.index);
  if (currentView === "settings" && openCategory === "controllers") {
    openSettingsCategory("controllers");
  }
});
requestAnimationFrame(pollGamepads);

/* Mouse: hover takes focus (so remote/gamepad continue from there),
   click opens (native), wheel scrolls a screenful of focus. The
   pointer itself can be hidden in Settings > Controllers. */
document.addEventListener("mouseover", (e) => {
  const el = e.target.closest?.(".tile, .control, .tab, #profileChip");
  if (el && !el.disabled && document.activeElement !== el) el.focus();
});
/* Phone remote: poll queued keys and typed text (tools/
   remote_server.py). Typed text lands in search or the open text
   entry — the fastest way to enter a Wi-Fi password. */
setInterval(async () => {
  if (!settings.remoteServer) return;
  try {
    const r = await fetch("/api/keys");
    if (!r.ok) return;
    const { keys = [], texts = [] } = await r.json();
    keys.forEach((k) => handleAction(L.keyboardAction(k) ||
      (k === "Home" ? "home" : null)));
    texts.forEach((text) => {
      if (currentView === "textentry") {
        const next = L.applyTextKey(textEntryState, text);
        textEntryState.text = next.text;
        textEntryState.cursor = next.cursor;
        document.getElementById("textEntryBox").textContent = textEntryState.text;
      } else {
        searchQuery += text;
        if (currentView === "search") renderSearch();
      }
    });
  } catch { /* remote server not running in the prototype */ }
}, 700);

document.addEventListener("wheel", (e) => {
  if (!settings.mousePointer) return;
  armIdle();
  handleAction(e.deltaY > 0 ? "pageDown" : "pageUp");
}, { passive: true });

function tickClock() {
  const d = new Date();
  const opts = { hour: "2-digit", minute: "2-digit",
    hour12: settings.timeFormat === "12h" };
  document.getElementById("clock").textContent = d.toLocaleTimeString(lang, opts);
  document.getElementById("ambientClock").textContent =
    d.toLocaleTimeString(lang, opts);
  document.getElementById("ambientDate").textContent =
    d.toLocaleDateString(lang, { weekday: "long", day: "numeric", month: "long" });
}

/* First-boot wizard, Fire Stick level for complete beginners:
   language -> country -> Wi-Fi -> profile (optional) -> popular
   apps of the country -> short skippable tour -> home.
   Every screen: one question, big text, Back always possible,
   "Later" always visible, no mandatory account, no terminal.
   Profiles are optional (family, kids PIN, guest); the single
   default profile means zero friction. Tour replayable from
   Settings > System. See docs/first-boot.md. */
let onboardingStep = "language";
let onboardingTourCard = 0;
let onboardingPicked = new Set();

function onboardingButton(label, onClick) {
  const b = document.createElement("button");
  b.className = "control onboarding-btn";
  b.textContent = label;
  b.addEventListener("click", onClick);
  return b;
}

function renderOnboarding() {
  const title = document.getElementById("onboardingTitle");
  const hint = document.getElementById("onboardingHint");
  const grid = document.getElementById("onboardingGrid");
  const footer = document.getElementById("onboardingFooter");
  grid.innerHTML = "";
  footer.innerHTML = "";
  hint.textContent = "";
  const go = (action) => {
    const next = L.onboardingNext(onboardingStep, action);
    if (next === "home") {
      store.set("firstBootDone", true);
      render();
      show("home");
      return;
    }
    onboardingStep = next;
    renderOnboarding();
  };
  // Back + Later on every screen (Later keeps the defaults).
  if (onboardingStep !== "language") {
    footer.appendChild(onboardingButton(`← ${t("back")}`, () => go("back")));
  }
  footer.appendChild(onboardingButton(t("later"), () => go("later")));

  if (onboardingStep === "language") {
    title.textContent = t("welcome");
    hint.textContent = t("language");
    languages.forEach((l) => grid.appendChild(tile(
      { id: l.code, name: l.name, icon: "🌐" }, null,
      async () => { await loadLanguage(l.code); render(); go("next"); })));
  } else if (onboardingStep === "country") {
    title.textContent = t("ob_country_q");
    hint.textContent = t("store_country_hint");
    const detected = userCountry();
    const shortlist = [...new Set([detected, "FR", "BE", "CH", "CA",
      "GB", "US", "DE", "ES", "IT", "PT", "NL", "PL"])];
    shortlist.forEach((code) => grid.appendChild(tile(
      { id: code, name: code, icon: "📍" },
      code === detected ? "✓" : null,
      () => { settings.country = code; saveSettings(); go("next"); })));
  } else if (onboardingStep === "wifi") {
    title.textContent = t("ob_wifi_q");
    hint.textContent = t("ob_wifi_phone");
    grid.appendChild(tile(
      { id: "wifi-connect", name: t("wifi"), icon: "📶",
        description: t("wifi_desc") }, null,
      () => openTextEntry(t("wifi"), "", { onDone: (ssid) => {
        if (!ssid) { show("onboarding"); renderOnboarding(); return; }
        openTextEntry(t("wifi_password"), "", { password: true,
          onDone: () => {
            // Real association is the image's NetworkManager backend
            // (docs/first-boot.md); the shell only collects input.
            show("onboarding"); go("next");
          } });
      } })));
  } else if (onboardingStep === "timezone") {
    title.textContent = t("ob_timezone_q");
    const detected = Intl.DateTimeFormat().resolvedOptions().timeZone;
    const zones = [...new Set([detected, "Europe/Paris", "Europe/London",
      "America/New_York", "America/Sao_Paulo", "Asia/Tokyo",
      "Asia/Shanghai", "Australia/Sydney", "UTC"])];
    zones.forEach((zone) => grid.appendChild(tile(
      { id: zone, name: zone, icon: "🕐" },
      zone === detected ? "✓" : null,
      () => { settings.timezone = zone; saveSettings(); go("next"); })));
  } else if (onboardingStep === "profile") {
    title.textContent = t("ob_profile_q");
    hint.textContent = t("profiles_hint");
    grid.appendChild(tile(
      { id: "just-me", name: t("ob_just_me"), icon: "🙂" }, null,
      () => go("next"))); // single default profile, zero friction
    grid.appendChild(tile(
      { id: "family", name: t("ob_family"), icon: "👨‍👩‍👧" }, null,
      () => go("next"))); // family + kids profiles already exist
    grid.appendChild(tile(
      { id: "kids", name: t("kids_profile"), icon: "🧒" }, null,
      () => openTextEntry(t("enter_pin"), "", { password: true,
        onDone: (pin) => {
          if (/^\d{4}$/.test(pin)) {
            profiles = profiles.map((p) => p.id === "kids"
              ? L.makeProfile(p.name, { id: "kids", kids: true, pin }) : p);
            store.set("profiles", profiles);
          }
          show("onboarding"); go("next");
        } })));
    grid.appendChild(tile(
      { id: "guest", name: t("guest_mode"), icon: "👋" }, null,
      () => go("next"))); // guest session from the profile screen
  } else if (onboardingStep === "apps") {
    title.textContent = t("ob_apps_q");
    const popular = L.popularInCountry(compatibleApps(), userCountry())
      .filter((a) => !installed.has(a.id)).slice(0, 12);
    popular.forEach((app) => grid.appendChild(tile(app,
      onboardingPicked.has(app.id) ? "✓" : null, () => {
        if (onboardingPicked.has(app.id)) onboardingPicked.delete(app.id);
        else onboardingPicked.add(app.id);
        renderOnboarding();
      })));
    footer.appendChild(onboardingButton(t("ob_install_selected"), () => {
      onboardingPicked.forEach((id) => installed.add(id));
      store.set("installed", [...installed]);
      onboardingPicked = new Set();
      go("next");
    }));
  } else if (onboardingStep === "tour") {
    title.textContent = t(L.TOUR_CARDS[onboardingTourCard]);
    hint.textContent = `${onboardingTourCard + 1} / ${L.TOUR_CARDS.length}`;
    footer.appendChild(onboardingButton(t("skip_tour"), () => go("later")));
    footer.appendChild(onboardingButton(t("next"), () => {
      onboardingTourCard += 1;
      if (onboardingTourCard >= L.TOUR_CARDS.length) {
        onboardingTourCard = 0;
        go("next");
      } else renderOnboarding();
    }));
  }
  show("onboarding");
}

function startOnboarding(step = "language") {
  onboardingStep = step;
  onboardingTourCard = 0;
  renderOnboarding();
}

function maybeFirstBoot() {
  if (store.get("firstBootDone", false)) return;
  startOnboarding("language");
}

(async () => {
  try {
    languages = (await (await fetch("i18n/index.json")).json()).languages;
  } catch { languages = [{ code: "en", name: "English" }]; }
  await loadLanguage(lang);
  render();
  loadCatalog();
  show("home");
  maybeFirstBoot();
  tickClock();
  setInterval(tickClock, 30000);
  armSleepTimer();
})();
