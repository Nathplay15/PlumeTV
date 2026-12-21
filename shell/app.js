"use strict";
/* PlumeTV — TV interface prototype.
   Remote-first navigation: arrow keys + Enter (OK) + Esc (back).
   Interface strings live in i18n/<code>.json (25 languages, RTL aware);
   the app catalog below mirrors catalog/apps/*.json in this repository.
   On the real image both are read from the installed system. */

const MODELS = {
  zero:  { label: "Raspberry Pi Zero",    profile: "light" },
  zero2: { label: "Raspberry Pi Zero 2 W", profile: "light" },
  pi3:   { label: "Raspberry Pi 3",       profile: "light" },
  pi4:   { label: "Raspberry Pi 4",       profile: "full" },
  pi5:   { label: "Raspberry Pi 5",       profile: "full" },
};

const params = new URLSearchParams(location.search);
const model = MODELS[params.get("model")] ? params.get("model") : "zero";
let lang = params.get("lang") || localStorage.getItem("plumetv-lang") || "en";
let strings = {};
let languages = [];

const CATALOG = [
  { id: "iptv", name: "IPTV", icon: "📡", type: "native",
    models: ["zero", "zero2", "pi3", "pi4", "pi5"],
    description: "TV channels from M3U playlists with EPG guide." },
  { id: "jellyfin", name: "Jellyfin", icon: "🎬", type: "native",
    models: ["zero", "zero2", "pi3", "pi4", "pi5"],
    description: "Your Jellyfin media library on the TV." },
  { id: "plex", name: "Plex", icon: "🍿", type: "native",
    models: ["zero", "zero2", "pi3", "pi4", "pi5"],
    description: "Your Plex media library on the TV." },
  { id: "youtube-lite", name: "YouTube (lite)", icon: "▶️", type: "native",
    models: ["zero", "zero2", "pi3", "pi4", "pi5"],
    description: "YouTube without a browser, built for Pi Zero." },
  { id: "radio", name: "Radio", icon: "📻", type: "native",
    models: ["zero", "zero2", "pi3", "pi4", "pi5"],
    description: "Internet radio and podcasts." },
  { id: "meteo", name: "Weather", icon: "🌤️", type: "native",
    models: ["zero", "zero2", "pi3", "pi4", "pi5"],
    description: "Forecast readable from the couch." },
  { id: "crunchyroll-web", name: "Crunchyroll (web)", icon: "🍥", type: "web",
    models: ["pi4", "pi5"],
    description: "Full-screen web app. Pi 4/5 only." },
  { id: "bilibili-web", name: "Bilibili (web)", icon: "📺", type: "web",
    models: ["pi4", "pi5"],
    description: "Full-screen web app. Pi 4/5 only." },
];

const installed = new Set(["iptv", "jellyfin", "youtube-lite", "meteo"]);
let currentView = "home";
let previousView = "home";

function t(key, vars = {}) {
  let s = strings[key] || key;
  for (const [k, v] of Object.entries(vars)) s = s.replaceAll(`{${k}}`, v);
  return s;
}

async function loadLanguage(code) {
  try {
    const res = await fetch(`i18n/${code}.json`);
    if (!res.ok) throw new Error(res.status);
    strings = await res.json();
    lang = code;
  } catch {
    const res = await fetch("i18n/en.json");
    strings = await res.json();
    lang = "en";
  }
  localStorage.setItem("plumetv-lang", lang);
  document.documentElement.lang = lang;
  document.documentElement.dir = strings._rtl ? "rtl" : "ltr";
}

function compatibleApps() {
  return CATALOG.filter((a) => a.models.includes(model));
}

function tile(app, badge, onClick) {
  const b = document.createElement("button");
  b.className = "tile";
  b.dataset.appId = app.id;
  b.innerHTML = `<span class="icon">${app.icon}</span>
    <span class="name">${app.name}</span>
    <span class="desc">${app.description || ""}</span>
    ${badge ? `<span class="badge">${badge}</span>` : ""}`;
  b.addEventListener("click", onClick || (() => openApp(app)));
  return b;
}

function render() {
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    el.textContent = t(el.dataset.i18n);
  });
  document.getElementById("modelLabel").textContent = MODELS[model].label;
  document.getElementById("footer").textContent =
    t("footer", { profile: MODELS[model].profile });

  const home = document.getElementById("homeGrid");
  home.innerHTML = "";
  compatibleApps().filter((a) => installed.has(a.id))
    .forEach((a) => home.appendChild(tile(a)));

  const store = document.getElementById("storeGrid");
  store.innerHTML = "";
  compatibleApps().forEach((a) => store.appendChild(
    tile(a, installed.has(a.id) ? t("installed") : t("install"))));
  document.getElementById("storeHint").textContent = t("store_hint", {
    model: MODELS[model].label, profile: MODELS[model].profile,
  });

  const settings = document.getElementById("settingsGrid");
  settings.innerHTML = "";
  [
    { id: "wifi", name: t("wifi"), icon: "🛜", description: t("wifi_desc") },
    { id: "display", name: t("display"), icon: "🖥️", description: t("display_desc") },
    { id: "language", name: t("language"), icon: "🌐", description: t("language_desc") },
    { id: "updates", name: t("updates"), icon: "🔄", description: t("updates_desc") },
    { id: "about", name: t("about"), icon: "ℹ️",
      description: t("about_desc", { model: MODELS[model].label }) },
  ].forEach((a) => settings.appendChild(tile(a, null, () => {
    if (a.id === "language") toggleLanguagePicker();
    else openApp(a);
  })));

  const picker = document.getElementById("languageGrid");
  picker.innerHTML = "";
  languages.forEach((l) => picker.appendChild(tile(
    { id: `lang-${l.code}`, name: l.name, icon: "🌐", description: l.code },
    l.code === lang ? "✓" : null,
    async () => { await loadLanguage(l.code); render(); show("settings"); },
  )));
}

function toggleLanguagePicker() {
  const picker = document.getElementById("languageGrid");
  picker.classList.toggle("hidden");
  const first = picker.querySelector(".tile");
  if (first && !picker.classList.contains("hidden")) first.focus();
}

function show(view) {
  previousView = currentView;
  currentView = view;
  document.querySelectorAll(".view").forEach((v) => v.classList.add("hidden"));
  document.getElementById(`view-${view}`).classList.remove("hidden");
  document.querySelectorAll(".tab").forEach((tab) =>
    tab.classList.toggle("active", tab.dataset.view === view));
  const first = document.querySelector(`#view-${view} .tile`);
  if (first) first.focus();
}

function openApp(app) {
  if (currentView === "store" && !installed.has(app.id)) {
    installed.add(app.id);
    render();
    show("store");
    return;
  }
  document.getElementById("appTitle").textContent = `${app.icon} ${app.name}`;
  document.getElementById("appDesc").textContent = app.description || "";
  show("app");
}

document.querySelectorAll(".tab").forEach((tab) =>
  tab.addEventListener("click", () => show(tab.dataset.view)));

/* Simple spatial navigation: arrows move through the grid,
   Esc/Backspace goes back, like a TV remote. */
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" || e.key === "Backspace") {
    if (currentView === "app") show(previousView === "app" ? "home" : previousView);
    else if (currentView !== "home") show("home");
    return;
  }
  const focusables = [...document.querySelectorAll(
    `#view-${currentView} .tile, nav .tab`)].filter((el) => el.offsetParent !== null);
  const idx = focusables.indexOf(document.activeElement);
  if (idx === -1) return;
  const grid = document.querySelector(`#view-${currentView} .grid:not(.hidden)`);
  const cols = Math.max(1, Math.round((grid?.clientWidth || 240) / 240));
  let next = null;
  if (e.key === "ArrowRight") next = idx + 1;
  else if (e.key === "ArrowLeft") next = idx - 1;
  else if (e.key === "ArrowDown") next = idx + cols;
  else if (e.key === "ArrowUp") next = idx - cols;
  if (next !== null && focusables[next]) {
    e.preventDefault();
    focusables[next].focus();
  }
});

function tickClock() {
  document.getElementById("clock").textContent =
    new Date().toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" });
}

(async () => {
  try {
    const res = await fetch("i18n/index.json");
    languages = (await res.json()).languages;
  } catch { languages = [{ code: "en", name: "English" }]; }
  await loadLanguage(lang);
  render();
  show("home");
  tickClock();
  setInterval(tickClock, 30000);
})();
