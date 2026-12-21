"use strict";
/* PlumeTV core logic: pure, dependency-free, shared by the TV shell
   (browser global `PlumeLib`) and the Node test-suite. Everything here
   is light enough for a Pi Zero: no framework, no network, no DOM. */

const EQ_BANDS = [60, 230, 910, 3600, 14000]; // Hz, 5-band equalizer
const EQ_PRESETS = {
  flat:    [0, 0, 0, 0, 0],
  movie:   [4, 2, -1, 1, 3],
  music:   [3, 1, 0, 2, 4],
  voice:   [-2, 0, 4, 3, 0],
  night:   [-4, -2, 2, 1, -2],
  bass:    [6, 4, 0, -1, -2],
};

const DEFAULT_SETTINGS = {
  // Display
  resolution: "auto", hdr: true, overscan: 0, refreshRate: "auto",
  frameRateMatch: true, vrr: false,
  cecWake: true, cecSleep: true, cecVolume: true,
  // Sound
  audioOutput: "hdmi", passthrough: false, audioDelayMs: 0,
  volume: 60, eqPreset: "flat", eqBands: [0, 0, 0, 0, 0],
  // Network
  vpn: "off", proxy: "", dns: "auto",
  // Accessibility
  subtitles: true, subtitleSize: "medium", subtitleColor: "white",
  uiZoom: 100, highContrast: false, reduceMotion: false,
  // System
  screensaverMin: 10, ambient: true, nightMode: "auto",
  sleepTimerMin: 0, timezone: "auto", timeFormat: "24h",
  remoteServer: true, castReceiver: true, bluetooth: true,
  // Launcher personalization
  theme: "midnight", wallpaper: "gradient", wallpaperUrl: "", tileSize: "medium",
  showClock: true, showWeather: true,
  rows: ["favorites", "continue", "recent", "apps"],
  // Store country: "auto" = detected from locale, else ISO alpha-2.
  // Recommendation only — never a download restriction.
  country: "auto",
  pinned: ["iptv", "jellyfin", "youtube-lite"],
  appOrder: [],
};

function mergeSettings(saved) {
  const out = JSON.parse(JSON.stringify(DEFAULT_SETTINGS));
  if (saved && typeof saved === "object") {
    for (const [k, v] of Object.entries(saved)) {
      if (k in out && typeof v === typeof out[k]) out[k] = v;
    }
  }
  out.eqBands = normalizeEq(out.eqBands);
  out.overscan = clamp(out.overscan, 0, 10);
  out.audioDelayMs = clamp(out.audioDelayMs, -500, 500);
  out.volume = clamp(out.volume, 0, 100);
  out.uiZoom = clamp(out.uiZoom, 80, 150);
  if (out.country !== "auto" && !/^[A-Z]{2}$/.test(out.country)) {
    out.country = "auto";
  }
  return out;
}

function clamp(v, lo, hi) {
  v = Number(v);
  return Number.isFinite(v) ? Math.min(hi, Math.max(lo, v)) : lo;
}

function normalizeEq(bands) {
  const b = Array.isArray(bands) ? bands : [];
  return EQ_BANDS.map((_, i) => clamp(b[i] ?? 0, -12, 12));
}

function applyEqPreset(name) {
  return normalizeEq(EQ_PRESETS[name] || EQ_PRESETS.flat);
}

/* PipeWire filter-chain / ALSA equalizer backend description.
   On the full profile PipeWire applies these biquads; on the light
   profile ALSA's equal plugin (or mpv --af) applies the same gains. */
function eqBackendConfig(settings, profile) {
  const bands = normalizeEq(settings.eqBands);
  return {
    backend: profile === "full" ? "pipewire" : "alsa",
    bands: EQ_BANDS.map((freq, i) => ({ freq, gainDb: bands[i], q: 1.0 })),
    mpvAf: `equalizer=f=${EQ_BANDS.map((f, i) =>
      `${f}:width_type=o:width=1:g=${bands[i]}`).join(",equalizer=f=")}`,
  };
}

/* ---- Profiles & parental control ---- */
// PINs are stored hashed (FNV-1a + salt) — enough to keep kids out of
// settings on a TV box; this is not a security boundary for secrets.
function hashPin(pin, salt) {
  let h = 0x811c9dc5;
  const s = `${salt}:${pin}`;
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h.toString(16).padStart(8, "0");
}

function makeProfile(name, opts = {}) {
  const id = (opts.id || name).toLowerCase().replace(/[^a-z0-9]+/g, "-");
  return {
    id, name,
    kids: Boolean(opts.kids),
    pinHash: opts.pin ? hashPin(opts.pin, id) : null,
    allowedApps: opts.allowedApps || null, // null = everything
    maxRating: opts.maxRating || (opts.kids ? "7" : "18"),
  };
}

function checkPin(profile, pin) {
  if (!profile || !profile.pinHash) return true;
  return hashPin(String(pin), profile.id) === profile.pinHash;
}

function profileCanUse(profile, app) {
  if (!profile) return true;
  if (profile.allowedApps && !profile.allowedApps.includes(app.id)) return false;
  if (profile.kids && app.type === "web") return false;
  return true;
}

/* ---- IPTV: M3U playlist + XMLTV EPG parsing ---- */
function parseM3U(text) {
  const channels = [];
  let pending = null;
  for (const raw of String(text).split(/\r?\n/)) {
    const line = raw.trim();
    if (line.startsWith("#EXTINF:")) {
      const name = line.slice(line.lastIndexOf(",") + 1).trim();
      const attr = (k) => (line.match(new RegExp(`${k}="([^"]*)"`)) || [])[1] || "";
      pending = {
        id: attr("tvg-id") || name, name,
        logo: attr("tvg-logo"), group: attr("group-title"),
        catchup: attr("catchup") || attr("catchup-type") || "",
        catchupDays: Number(attr("catchup-days")) || 0,
      };
    } else if (line && !line.startsWith("#") && pending) {
      channels.push({ ...pending, url: line });
      pending = null;
    }
  }
  return channels;
}

function parseXmltvTime(s) {
  // "20261221183000 +0100" -> epoch ms (offset honoured when present)
  const m = String(s).match(/^(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})\s*([+-]\d{4})?/);
  if (!m) return null;
  const [, y, mo, d, h, mi, sec, off] = m;
  let ms = Date.UTC(+y, +mo - 1, +d, +h, +mi, +sec);
  if (off) {
    const sign = off[0] === "-" ? 1 : -1;
    ms += sign * (Number(off.slice(1, 3)) * 60 + Number(off.slice(3))) * 60000;
  }
  return ms;
}

function parseXMLTV(text) {
  const programmes = [];
  const re = /<programme\s+([^>]*)>([\s\S]*?)<\/programme>/g;
  let m;
  while ((m = re.exec(String(text))) !== null) {
    const attrs = m[1];
    const get = (k) => (attrs.match(new RegExp(`${k}="([^"]*)"`)) || [])[1] || "";
    const title = (m[2].match(/<title[^>]*>([^<]*)<\/title>/) || [])[1] || "";
    const desc = (m[2].match(/<desc[^>]*>([^<]*)<\/desc>/) || [])[1] || "";
    const start = parseXmltvTime(get("start"));
    const stop = parseXmltvTime(get("stop"));
    if (start !== null) {
      programmes.push({ channel: get("channel"), start, stop, title, desc });
    }
  }
  return programmes.sort((a, b) => a.start - b.start);
}

function nowNext(programmes, channelId, nowMs) {
  const list = programmes.filter((p) => p.channel === channelId);
  const now = list.find((p) => p.start <= nowMs && (p.stop ?? Infinity) > nowMs) || null;
  const next = list.find((p) => p.start > nowMs) || null;
  return { now, next };
}

function progressPercent(programme, nowMs) {
  if (!programme || !programme.stop || programme.stop <= programme.start) return 0;
  return Math.round(clamp(
    ((nowMs - programme.start) / (programme.stop - programme.start)) * 100, 0, 100));
}

/* Catch-up/replay URL for providers using the common template style. */
function catchupUrl(channel, startMs, durationSec) {
  if (!channel.catchup) return null;
  const start = Math.floor(startMs / 1000);
  return channel.url
    .replace("{utc}", String(start))
    .replace("{duration}", String(durationSec || 3600));
}

/* ---- Library state: favorites, recents, continue watching ---- */
function toggleFavorite(favorites, id) {
  const set = new Set(favorites);
  set.has(id) ? set.delete(id) : set.add(id);
  return [...set];
}

function pushRecent(recents, id, max = 12) {
  return [id, ...recents.filter((r) => r !== id)].slice(0, max);
}

function upsertContinue(list, item, max = 20) {
  // item: {id, title, app, positionSec, durationSec, updatedAt}
  const rest = list.filter((i) => i.id !== item.id);
  const done = item.durationSec > 0 &&
    item.positionSec / item.durationSec > 0.95;
  return (done ? rest : [item, ...rest]).slice(0, max);
}

function resumeLabel(item) {
  if (!item.durationSec) return "";
  const left = Math.max(0, Math.round((item.durationSec - item.positionSec) / 60));
  return `${left} min`;
}

/* ---- Global search across IPTV, Jellyfin, Plex, apps ---- */
function normalizeText(s) {
  return String(s).toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
}

function globalSearch(query, sources) {
  const q = normalizeText(query).trim();
  if (!q) return [];
  const results = [];
  for (const [source, items] of Object.entries(sources || {})) {
    for (const item of items || []) {
      const hay = normalizeText(
        `${item.title || item.name || ""} ${item.group || ""} ` +
        `${item.description || ""} ${item.category || ""} ` +
        `${(item.countries || []).join(" ")} ${(item.languages || []).join(" ")}`);
      if (hay.includes(q)) results.push({ source, ...item });
    }
  }
  return results.sort((a, b) =>
    normalizeText(a.title || a.name).indexOf(q) -
    normalizeText(b.title || b.name).indexOf(q));
}

/* ---- Launcher personalization ---- */
function orderApps(apps, settings) {
  const order = settings.appOrder || [];
  const pinned = settings.pinned || [];
  const rank = (a) => {
    const p = pinned.indexOf(a.id);
    if (p !== -1) return p;
    const o = order.indexOf(a.id);
    return 1000 + (o === -1 ? 500 : o);
  };
  return [...apps].sort((a, b) => rank(a) - rank(b));
}

function moveApp(order, id, delta) {
  const list = [...order];
  const i = list.indexOf(id);
  if (i === -1) return list;
  const j = clamp(i + delta, 0, list.length - 1);
  list.splice(i, 1);
  list.splice(j, 0, id);
  return list;
}

/* HDMI display modes: on the real image these come from the DRM/KMS
   connector (modetest / /sys/class/drm). All resolutions the TV
   advertises in EDID are accepted; this list is the demo fallback. */
const DEMO_MODES = [
  "3840x2160@60", "3840x2160@50", "3840x2160@30", "3840x2160@25",
  "3840x2160@24", "2560x1440@60", "1920x1080@60", "1920x1080@50",
  "1920x1080@30", "1920x1080@25", "1920x1080@24", "1280x720@60",
  "1280x720@50", "720x576@50", "720x480@60",
];

function parseMode(mode) {
  const m = String(mode).match(/^(\d+)x(\d+)@(\d+(?:\.\d+)?)$/);
  return m ? { width: +m[1], height: +m[2], hz: +m[3] } : null;
}

/* Frame-rate matching: pick the display mode whose refresh rate is an
   exact multiple of the content frame rate (24->24/48, 25->50, 30->60)
   at the current resolution when possible. */
function matchFrameRate(modes, contentFps, currentResolution) {
  const parsed = modes.map(parseMode).filter(Boolean);
  const fps = Math.round(contentFps);
  const candidates = parsed.filter((m) =>
    Math.abs(m.hz % fps) < 0.01 || Math.abs(m.hz - fps * 1000 / 1001) < 0.05);
  const pool = candidates.length ? candidates : parsed;
  const sameRes = currentResolution
    ? pool.filter((m) => `${m.width}x${m.height}` === currentResolution)
    : [];
  const list = sameRes.length ? sameRes : pool;
  list.sort((a, b) => (a.hz - b.hz) || (b.width * b.height - a.width * a.height));
  const best = list[0];
  return best ? `${best.width}x${best.height}@${best.hz}` : null;
}

/* VRR (HDMI 2.1 variable refresh rate) reality check per model.
   The vc4 DRM driver exposes no VRR on any Pi today; Pi 4/5 HDMI 2.0
   hardware could not carry HDMI 2.1 VRR signalling anyway. The toggle
   exists so the UI is ready if the driver ever lands it. */
const VRR_SUPPORT = {
  zero: false, zero2: false, pi3: false, pi4: false, pi5: false,
};

/* ---- Store countries: recommendations, never geo-blocking ----
   Manifests declare `countries` (ISO alpha-2 list, or ["*"] for
   worldwide; absent = worldwide, retrocompatible) and `languages`.
   The store highlights "Popular in your country" and can filter by
   country, but every app stays downloadable from every country:
   PlumeTV applies no geographic restriction of its own. A service
   may still geo-restrict its own playback by IP/account country —
   that is the service's rule, documented per manifest, and the
   store does not circumvent it. */
const COUNTRIES = ["FR","BE","CH","LU","MC","GB","IE","DE","AT","ES","PT",
  "IT","NL","PL","SE","NO","DK","FI","CZ","SK","HU","RO","HR","SI","BG",
  "GR","US","CA","MX","BR","AR","CL","CO","PE","JP","KR","CN","TW","HK",
  "IN","ID","MY","SG","TH","VN","PH","AU","NZ","TR","IL","AE","SA","EG",
  "ZA","NG","KE","RU","UA","KZ"];

function appCountries(app) {
  return Array.isArray(app.countries) && app.countries.length
    ? app.countries : ["*"];
}

function isWorldwide(app) {
  return appCountries(app).includes("*");
}

/* Offered in `country` (or worldwide). Purely informational: used for
   recommendations/filtering, never to block a download. */
function offeredIn(app, country) {
  return isWorldwide(app) || appCountries(app).includes(country);
}

/* "Popular in your country": country-specific apps first, then
   worldwide ones. Foreign-only apps are not hidden from the store —
   they stay in the "All countries" section. */
function popularInCountry(apps, country, limit = 24) {
  const local = apps.filter((a) => !isWorldwide(a) &&
    appCountries(a).includes(country));
  const global = apps.filter((a) => isWorldwide(a));
  return [...local, ...global].slice(0, limit);
}

/* Store filter: "popular" (recommendations), "all" (every app,
   whatever the country — always available), or an ISO country code
   (apps offered there plus worldwide apps). */
function filterStoreApps(apps, { category = "all", countryFilter = "all",
                                 country = "FR" } = {}) {
  let list = apps.filter((a) => category === "all" || a.category === category);
  if (countryFilter === "popular") return popularInCountry(list, country, 1000);
  if (countryFilter === "all") return list;
  return list.filter((a) => offeredIn(a, countryFilter));
}

function catalogCountries(apps) {
  const set = new Set();
  apps.forEach((a) => appCountries(a).forEach((c) => {
    if (c !== "*") set.add(c);
  }));
  return [...set].sort();
}

/* Detect the user's country from a locale ("fr-FR" -> "FR"), falling
   back to a few common timezones, then "FR" is NOT assumed: unknown
   stays "US" only as a neutral default the user can change in
   Settings. Detection only orders recommendations. */
const TZ_COUNTRY = {
  "Europe/Paris": "FR", "Europe/Brussels": "BE", "Europe/Zurich": "CH",
  "Europe/London": "GB", "Europe/Dublin": "IE", "Europe/Berlin": "DE",
  "Europe/Vienna": "AT", "Europe/Madrid": "ES", "Europe/Lisbon": "PT",
  "Europe/Rome": "IT", "Europe/Amsterdam": "NL", "Europe/Warsaw": "PL",
  "Europe/Stockholm": "SE", "Europe/Oslo": "NO", "Europe/Copenhagen": "DK",
  "Europe/Helsinki": "FI", "Europe/Prague": "CZ", "Europe/Budapest": "HU",
  "Europe/Bucharest": "RO", "Europe/Athens": "GR", "Europe/Istanbul": "TR",
  "Europe/Moscow": "RU", "Europe/Kyiv": "UA", "Asia/Tokyo": "JP",
  "Asia/Seoul": "KR", "Asia/Shanghai": "CN", "Asia/Taipei": "TW",
  "Asia/Hong_Kong": "HK", "Asia/Kolkata": "IN", "Asia/Jakarta": "ID",
  "Asia/Kuala_Lumpur": "MY", "Asia/Singapore": "SG", "Asia/Bangkok": "TH",
  "Asia/Ho_Chi_Minh": "VN", "Asia/Manila": "PH", "Asia/Dubai": "AE",
  "Asia/Riyadh": "SA", "Asia/Jerusalem": "IL", "Africa/Cairo": "EG",
  "Africa/Johannesburg": "ZA", "Africa/Lagos": "NG", "Africa/Nairobi": "KE",
  "Australia/Sydney": "AU", "Pacific/Auckland": "NZ",
  "America/Toronto": "CA", "America/Vancouver": "CA",
  "America/Mexico_City": "MX", "America/Sao_Paulo": "BR",
  "America/Argentina/Buenos_Aires": "AR", "America/Santiago": "CL",
  "America/Bogota": "CO", "America/Lima": "PE",
};

function detectCountry(locale, timezone) {
  const m = String(locale || "").match(/[-_]([A-Za-z]{2})(?:$|[-_])/);
  if (m) return m[1].toUpperCase();
  if (timezone && TZ_COUNTRY[timezone]) return TZ_COUNTRY[timezone];
  return "US";
}

function resolveCountry(settings, locale, timezone) {
  return settings && settings.country && settings.country !== "auto"
    ? settings.country : detectCountry(locale, timezone);
}

const PlumeLib = {
  EQ_BANDS, EQ_PRESETS, DEFAULT_SETTINGS, mergeSettings, clamp,
  normalizeEq, applyEqPreset, eqBackendConfig,
  hashPin, makeProfile, checkPin, profileCanUse,
  parseM3U, parseXMLTV, parseXmltvTime, nowNext, progressPercent, catchupUrl,
  toggleFavorite, pushRecent, upsertContinue, resumeLabel,
  normalizeText, globalSearch, orderApps, moveApp,
  DEMO_MODES, parseMode, matchFrameRate, VRR_SUPPORT,
  COUNTRIES, appCountries, isWorldwide, offeredIn, popularInCountry,
  filterStoreApps, catalogCountries, detectCountry, resolveCountry,
};

if (typeof module !== "undefined" && module.exports) module.exports = PlumeLib;
if (typeof window !== "undefined") window.PlumeLib = PlumeLib;
