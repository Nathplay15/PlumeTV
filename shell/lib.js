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
  // Input: gamepads, keyboard, mouse (see docs/input.md)
  gamepad: true, vibration: true, mousePointer: true,
  stickDeadzone: 35, // percent
  buttonLayout: "standard", // standard | swap-ab (Nintendo-style)
  // Optional extras (downloadable apps, docs/downloadable-apps.md)
  phoneNotifications: true, notificationsDnd: "off", // off | night | always
  // Optional AI assistants: local by default, cloud is opt-in BYOK.
  // The API key itself is NEVER in settings (never exported): it
  // lives in a separate encrypted local store (docs/ai-assistants.md).
  aiProvider: "local", aiModel: "", aiEndpoint: "", aiConsent: false,
  offlineQuotaGb: 8, guestSessionMin: 120,
  // OTA updates (docs/ota.md): stable ignores pre-releases.
  updateChannel: "stable", autoUpdates: true,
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
  out.stickDeadzone = clamp(out.stickDeadzone, 5, 80);
  if (!["standard", "swap-ab"].includes(out.buttonLayout)) {
    out.buttonLayout = "standard";
  }
  out.offlineQuotaGb = clamp(out.offlineQuotaGb, 1, 512);
  out.guestSessionMin = clamp(out.guestSessionMin, 15, 1440);
  if (!["off", "night", "always"].includes(out.notificationsDnd)) {
    out.notificationsDnd = "off";
  }
  if (!["stable", "prerelease"].includes(out.updateChannel)) {
    out.updateChannel = "stable";
  }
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

/* ---- Input: gamepads, keyboard, mouse (docs/input.md) ----
   The shell speaks in abstract actions; every device maps onto them.
   Gamepads use the W3C "standard" mapping, which the kernel drivers
   (xpad/xpadneo/xone, hid-playstation, hid-nintendo) plus SDL's
   gamecontrollerdb normalize to for Xbox, PlayStation, Nintendo,
   8BitDo, arcade sticks/hitboxes and generic HID pads alike. */
const GAMEPAD_BUTTON_ACTIONS = {
  0: "confirm",   // A / Cross / B (Nintendo position)
  1: "back",      // B / Circle / A (Nintendo position)
  2: "context",   // X / Square — favorite, options
  3: "search",    // Y / Triangle
  4: "tabPrev",   // LB / L1
  5: "tabNext",   // RB / R1
  6: "pageUp",    // LT / L2 (analog trigger, thresholded by caller)
  7: "pageDown",  // RT / R2
  8: "menu",      // View / Share / Select / Minus
  9: "home",      // Menu / Options / Start / Plus
  12: "up", 13: "down", 14: "left", 15: "right", // D-pad
  16: "home",     // Guide / PS / Home, when the OS exposes it
};

/* Button index -> action, honouring the user's layout preset and an
   optional per-button remap ({buttonIndex: action}). "swap-ab" is the
   Nintendo position layout: confirm on the right button. */
function gamepadAction(buttonIndex, settings = {}, remap = null) {
  if (remap && remap[buttonIndex]) return remap[buttonIndex];
  if (settings.buttonLayout === "swap-ab") {
    if (buttonIndex === 0) return "back";
    if (buttonIndex === 1) return "confirm";
  }
  return GAMEPAD_BUTTON_ACTIONS[buttonIndex] || null;
}

/* Analog stick -> direction, dominant axis, deadzone in percent.
   Returns null inside the deadzone so a resting stick never drifts. */
function axesToDirection(x, y, deadzonePercent = 35) {
  const dz = clamp(deadzonePercent, 0, 90) / 100;
  const ax = Math.abs(x || 0), ay = Math.abs(y || 0);
  if (Math.max(ax, ay) < dz) return null;
  if (ax >= ay) return x > 0 ? "right" : "left";
  return y > 0 ? "down" : "up";
}

/* Keyboard -> action. Printable keys return null here; the shell
   treats them as text input in the search view (type-to-search). */
function keyboardAction(key) {
  switch (key) {
    case "ArrowUp": return "up";
    case "ArrowDown": return "down";
    case "ArrowLeft": return "left";
    case "ArrowRight": return "right";
    case "Enter": case " ": return "confirm";
    case "Escape": return "back";
    case "PageUp": return "pageUp";
    case "PageDown": return "pageDown";
    case "Home": return "home";
    case "Tab": return "tabNext";
    case "/": return "search";
    default: return null;
  }
}

/* Identify a controller family from the Gamepad API id string, which
   embeds USB vendor/product ids ("Xbox 360 Controller (Vendor: 045e
   Product: 028e)") or a Bluetooth name. Used for the Settings device
   list and pairing hints; unknown pads are "generic" HID and still
   work through the standard mapping. */
const CONTROLLER_VENDORS = {
  "045e": "xbox",        // Microsoft: Xbox 360 / One / Series, dongles
  "054c": "playstation", // Sony: DualShock 4, DualSense
  "057e": "nintendo",    // Nintendo: Pro Controller, Joy-Con
  "2dc8": "8bitdo",      // 8BitDo
  "046d": "logitech",
  "1532": "razer",
  "20d6": "powera",
  "0e6f": "pdp",
  "24c6": "powera",
  "0079": "generic",     // DragonRise arcade encoders (hitboxes)
  "16c0": "generic",     // generic HID / Brook-style boards
  "1a86": "generic",
};

function identifyController(id) {
  const s = String(id || "");
  const m = s.match(/Vendor:\s*([0-9a-f]{4})\s+Product:\s*([0-9a-f]{4})/i) ||
    s.match(/\b([0-9a-f]{4})-([0-9a-f]{4})\b/i);
  const vendorId = m ? m[1].toLowerCase() : null;
  const productId = m ? m[2].toLowerCase() : null;
  let family = vendorId ? CONTROLLER_VENDORS[vendorId] : null;
  if (!family) {
    const lower = s.toLowerCase();
    if (/xbox/.test(lower)) family = "xbox";
    else if (/dualsense|dualshock|playstation|wireless controller/.test(lower)) family = "playstation";
    else if (/nintendo|joy-?con|pro controller/.test(lower)) family = "nintendo";
    else if (/8bitdo/.test(lower)) family = "8bitdo";
    else family = "generic";
  }
  return { family, vendorId, productId };
}

/* Honest per-family capability notes for the Settings screen and
   docs/input.md: what works, what is limited, per connection type. */
const CONTROLLER_SUPPORT = {
  xbox:        { usb: true, bluetooth: true, dongle: true,  rumble: true,
                 note: "360 wired/dongle, One/Series USB+BT; dongle needs xone (full profile)" },
  playstation: { usb: true, bluetooth: true, dongle: false, rumble: true,
                 note: "DualShock 4 / DualSense via hid-playstation; pad audio/mic not routed" },
  nintendo:    { usb: true, bluetooth: true, dongle: false, rumble: true,
                 note: "Pro Controller and Joy-Con via hid-nintendo; Joy-Con pair = one pad" },
  "8bitdo":    { usb: true, bluetooth: true, dongle: true,  rumble: true,
                 note: "Use X-input mode for the standard mapping" },
  generic:     { usb: true, bluetooth: true, dongle: false, rumble: false,
                 note: "Arcade sticks, hitboxes and generic HID pads; D-pad + buttons" },
};

/* ---- Optional extras: downloadable apps, lean launcher ----
   Pure logic for the catalog apps in apps/ (offline downloads,
   multi-TV sync, guest mode, timers, phone notifications, NAS
   discovery, local voice commands, OTA rollback, cast receivers).
   Backends are roadmap where hardware/services are involved; see
   docs/downloadable-apps.md for the honest split. */

/* Offline downloads (Jellyfin etc.): queue + quota eviction.
   Items: {id, title, sizeBytes, state, watched, addedAt}. */
function downloadQueueStep(queue, event) {
  // event: {type:"add",item} | {type:"start"|"done"|"fail"|"remove",id}
  let list = [...queue];
  if (event.type === "add") {
    if (!list.some((i) => i.id === event.item.id)) {
      list.push({ state: "queued", watched: false, ...event.item });
    }
  } else if (event.type === "remove") {
    list = list.filter((i) => i.id !== event.id);
  } else {
    const next = { start: "downloading", done: "done", fail: "failed" }[event.type];
    list = list.map((i) => (i.id === event.id ? { ...i, state: next } : i));
  }
  return list;
}

function offlineEvictions(queue, quotaBytes) {
  // Over quota: evict watched downloads first, oldest first; never
  // evict unwatched or in-progress items automatically.
  let total = queue.filter((i) => i.state === "done")
    .reduce((sum, i) => sum + (i.sizeBytes || 0), 0);
  const evict = [];
  const candidates = queue
    .filter((i) => i.state === "done" && i.watched)
    .sort((a, b) => (a.addedAt || 0) - (b.addedAt || 0));
  for (const item of candidates) {
    if (total <= quotaBytes) break;
    evict.push(item.id);
    total -= item.sizeBytes || 0;
  }
  return evict;
}

/* Multi-PlumeTV sync: last-writer-wins per key over the LAN or a
   shared folder/NAS. Entries: {key, value, updatedAt, deviceId,
   deleted?}. No cloud account; the transport is roadmap. */
function mergeSyncEntries(local, remote) {
  const byKey = new Map();
  for (const entry of [...(local || []), ...(remote || [])]) {
    const cur = byKey.get(entry.key);
    if (!cur || entry.updatedAt > cur.updatedAt ||
        (entry.updatedAt === cur.updatedAt &&
         String(entry.deviceId) > String(cur.deviceId))) {
      byKey.set(entry.key, entry);
    }
  }
  return [...byKey.values()]
    .filter((e) => !e.deleted)
    .sort((a, b) => a.key.localeCompare(b.key));
}

/* Guest mode: temporary profile, auto-erased at expiry. Guest data
   lives only in the session object; nothing is persisted. */
function makeGuestSession(nowMs, ttlMin = 120) {
  return { id: "guest", startedAt: nowMs,
           expiresAt: nowMs + clamp(ttlMin, 15, 1440) * 60000,
           history: [], favorites: [] };
}

function guestExpired(session, nowMs) {
  return !session || nowMs >= session.expiresAt;
}

/* Kitchen timers & reminders. */
function makeTimer(label, minutes, nowMs) {
  return { id: `timer-${nowMs}`, label: String(label || "Timer"),
           endsAt: nowMs + Math.max(0, minutes) * 60000, done: false };
}

function dueTimers(timers, nowMs) {
  return (timers || []).filter((t) => !t.done && nowMs >= t.endsAt);
}

function timerRemainingSec(timer, nowMs) {
  return Math.max(0, Math.ceil((timer.endsAt - nowMs) / 1000));
}

/* Phone notifications in the corner: user-toggleable, with a
   do-not-disturb window. Priority "urgent" always shows. */
function shouldShowNotification(settings, notif, hour) {
  if (!settings.phoneNotifications) return false;
  if (notif && notif.priority === "urgent") return true;
  if (settings.notificationsDnd === "always") return false;
  if (settings.notificationsDnd === "night" &&
      (hour >= 22 || hour < 7)) return false;
  return true;
}

/* NAS discovery: classify mDNS service types and parse share URLs
   found on the LAN (SMB/NFS). Discovery itself (avahi) is image
   work; parsing/classification is pure and tested. */
function classifyNasService(serviceType) {
  const s = String(serviceType || "").toLowerCase();
  if (s.includes("_smb._tcp") || s.includes("_microsoft-ds")) return "smb";
  if (s.includes("_nfs._tcp")) return "nfs";
  if (s.includes("_afpovertcp")) return "afp";
  if (s.includes("_webdav")) return "webdav";
  return null;
}

function parseShareUrl(url) {
  const m = String(url || "").match(
    /^(smb|nfs|afp|webdavs?):\/\/([^/]+)(\/.*)?$/i);
  if (!m) return null;
  return { protocol: m[1].toLowerCase().replace("webdavs", "webdav"),
           host: m[2], path: m[3] || "/" };
}

/* Local voice assistant: a small on-device command grammar (no
   cloud). Speech recognition (whisper.cpp tiny / Vosk, Pi 4/5 for
   real-time) feeds text here; intent parsing is pure. EN + FR. */
function parseVoiceCommand(text) {
  const s = normalizeText(text).trim();
  const rules = [
    [/^(open|ouvre|launch|lance)\s+(.+)$/, (m) => ({ intent: "open", target: m[2] })],
    [/^(search|cherche|recherche)\s+(.+)$/, (m) => ({ intent: "search", query: m[2] })],
    [/^(play|lis|joue|mets)\s+(.+)$/, (m) => ({ intent: "play", target: m[2] })],
    [/volume\s+(up|down|plus|moins|monte|baisse)/,
      (m) => ({ intent: "volume", delta: /up|plus|monte/.test(m[1]) ? 5 : -5 })],
    [/(timer|minuteur|rappel).*?(\d+)\s*(min|minute)/,
      (m) => ({ intent: "timer", minutes: Number(m[2]) })],
    [/^(pause|stop|arrete|arrête)$/, () => ({ intent: "pause" })],
    [/^(home|accueil|menu)$/, () => ({ intent: "home" })],
    [/^(back|retour)$/, () => ({ intent: "back" })],
  ];
  for (const [re, make] of rules) {
    const m = s.match(re);
    if (m) return make(m);
  }
  return { intent: "unknown", text: s };
}

/* Repair mode / OTA A-B rollback: after an update, the new slot
   must prove health (shell up, network optional) within a few
   boots, otherwise the bootloader returns to the previous slot.
   Decision logic only; A/B partitions + bootloader are image work. */
function otaBootDecision({ slot, bootAttempts, healthOk, maxAttempts = 3 }) {
  if (healthOk) return { action: "keep", slot, markGood: true };
  if (bootAttempts >= maxAttempts) {
    return { action: "rollback", slot: slot === "a" ? "b" : "a",
             markGood: false };
  }
  return { action: "retry", slot, markGood: false };
}

/* Cast receivers, honestly: DLNA and AirPlay have solid open-source
   receivers; Miracast needs Wi-Fi Direct (Pi 3+); an official
   Google Cast (Chromecast) receiver is impossible — proprietary
   protocol, Google certification and device keys — so the catalog
   app is an experimental unofficial receiver (shanocast-style)
   with variable per-app compatibility and no DRM playback. */
function castSupport(model) {
  const full = model === "pi4" || model === "pi5";
  return {
    dlna: true,                       // gmediarender/upmpdcli, all models
    airplayAudio: true,              // shairport-sync, all models
    airplayVideo: full,              // UxPlay, full profile only
    miracast: model !== "zero" && model !== "zero2", // Wi-Fi Direct sink
    googleCastOfficial: false,       // never: certification + keys
    googleCastExperimental: model === "pi3" || full,
  };
}

/* ---- Virtual keyboard: every interface language (25) ----
   Remote-first text entry for search, Wi-Fi, PINs and web apps.
   Layouts per language (AZERTY/QWERTZ, Cyrillic, Arabic RTL,
   Hebrew, Greek, Devanagari, Thai, kana, hangul jamo, pinyin for
   Chinese), long-press accents, symbols and emoji rows, fast
   language switching, and a microphone key for local dictation
   (whisper.cpp/Vosk via the voice-assistant stack, docs/input.md).
   CJK honesty: Chinese uses pinyin with a small built-in candidate
   table in the prototype (a full IME dictionary is a downloadable
   data pack); Japanese kana and Korean jamo insert directly, with
   composition/kanji conversion in the same data-pack roadmap. */
const QWERTY = ["qwertyuiop", "asdfghjkl", "zxcvbnm"];
const KEYBOARD_LAYOUTS = {
  en: QWERTY,
  fr: ["azertyuiop", "qsdfghjklm", "wxcvbn", "àâéèêëîïôùûüÿç"],
  de: ["qwertzuiopü", "asdfghjklöä", "yxcvbnmß"],
  es: ["qwertyuiop", "asdfghjklñ", "zxcvbnm", "áéíóúü¡¿"],
  it: ["qwertyuiop", "asdfghjkl", "zxcvbnm", "àèéìòù"],
  pt: ["qwertyuiop", "asdfghjklç", "zxcvbnm", "áàâãéêíóôõú"],
  nl: QWERTY,
  pl: ["qwertyuiop", "asdfghjkl", "zxcvbnm", "ąćęłńóśźż"],
  cs: ["qwertzuiop", "asdfghjkl", "yxcvbnm", "áčďéěíňóřšťúůýž"],
  tr: ["qwertyuıopğü", "asdfghjklşi", "zxcvbnmöç"],
  sv: ["qwertyuiopå", "asdfghjklöä", "zxcvbnm"],
  da: ["qwertyuiopå", "asdfghjklæø", "zxcvbnm"],
  fi: ["qwertyuiopå", "asdfghjklöä", "zxcvbnm"],
  id: QWERTY,
  vi: ["qwertyuiop", "asdfghjkl", "zxcvbnm", "ăâđêôơưáàảãạéèẻẽẹíìỉĩịóòỏõọúùủũụýỳỷỹỵ"],
  ru: ["йцукенгшщзхъ", "фывапролджэ", "ячсмитьбюё"],
  uk: ["йцукенгшщзхї", "фівапролджє", "ячсмитьбюґ"],
  ar: ["ضصثقفغعهخحجد", "شسيبلاتنمكط", "ئءؤرلاىةوزظ"],
  he: ["קראטוןםפ", "שדגכעיחלךף", "זסבהנמצתץ"],
  el: ["ςερτυθιοπ", "ασδφγηξκλ", "ζχψωβνμ", "άέήίόύώ"],
  hi: ["कखगघङचछजझञ", "टठडढणतथदधन", "पफबभमयरलवश", "षसहािीुूेैोौंः"],
  th: ["ๆไำพะัีรนยบล", "ฟหกดเาสวง", "ผปแอิืทมใฝ", "ูฃชซศษสฬฦ"],
  ja: ["あいうえおかきくけこ", "さしすせそたちつてと", "なにぬねのはひふへほ", "まみむめもやゆよらり", "るれろわをんー"],
  ko: ["ㅂㅈㄷㄱㅅㅛㅕㅑㅐㅔ", "ㅁㄴㅇㄹㅎㅗㅓㅏㅣ", "ㅋㅌㅊㅍㅠㅜㅡ"],
  zh: QWERTY, // pinyin input; candidates below
};
const KEYBOARD_SYMBOLS = ["1234567890", "-_@#€%&*+=", ".,!?;:'\"()/", "[]{}<>|\\~`^"];
const KEYBOARD_EMOJI = ["😀😂😍😎🤔😴😢😡👍👎", "❤️🔥⭐🎉🎬🎵🎮⚽🍕☕", "🐶🐱🐉🌍🚀🏠🚗✈️📺🔔"];
const LONG_PRESS_ACCENTS = {
  a: "àáâäãåæ", e: "èéêë", i: "ìíîï", o: "òóôöõøœ", u: "ùúûü",
  y: "ýÿ", c: "çćč", n: "ñńň", s: "śšşß", z: "źżž", l: "ł", d: "ďđ",
  r: "ř", t: "ť", g: "ğ", ı: "i",
};
const PINYIN_CANDIDATES = {
  ni: "你", hao: "好", xie: "谢", zhong: "中", guo: "国", dian: "电",
  shi: "视", ying: "影", yin: "音", yue: "乐", ai: "爱", jia: "家",
  ren: "人", da: "大", xiao: "小", shui: "水", huo: "火", tian: "天",
  ri: "日", yue2: "月", shan: "山", hai: "海", hua: "花", ma: "马",
  long: "龙", feng: "风", yu: "雨", xue: "雪", chun: "春", xia: "夏",
  qiu: "秋", dong: "冬", xin: "新", nian: "年", kuai: "快", le: "乐",
};

function keyboardLayoutFor(lang) {
  return KEYBOARD_LAYOUTS[lang] || QWERTY;
}

function keyboardRows(lang, mode = "letters") {
  if (mode === "symbols") return KEYBOARD_SYMBOLS;
  if (mode === "emoji") return KEYBOARD_EMOJI;
  return keyboardLayoutFor(lang);
}

function longPressVariants(char) {
  return (LONG_PRESS_ACCENTS[String(char).toLowerCase()] || "").split("");
}

function pinyinCandidates(input) {
  const key = String(input || "").toLowerCase().trim();
  if (!key) return [];
  return Object.entries(PINYIN_CANDIDATES)
    .filter(([pinyin]) => pinyin.startsWith(key))
    .map(([, hanzi]) => hanzi)
    .slice(0, 8);
}

function nextKeyboardLang(current, enabled) {
  const list = enabled && enabled.length ? enabled : Object.keys(KEYBOARD_LAYOUTS);
  const i = list.indexOf(current);
  return list[(i + 1) % list.length];
}

/* Pure text-editing state for the virtual keyboard: {text, cursor}.
   Keys: a character string, or "backspace" | "space" | "clear" |
   "left" | "right" | "home" | "end". */
function applyTextKey(state, key) {
  let { text, cursor } = state;
  cursor = clamp(cursor, 0, text.length);
  if (key === "backspace") {
    if (cursor > 0) {
      // Remove one code point (emoji are two UTF-16 units).
      const before = [...text.slice(0, cursor)];
      before.pop();
      const head = before.join("");
      text = head + text.slice(cursor);
      cursor = head.length;
    }
  } else if (key === "space") {
    text = text.slice(0, cursor) + " " + text.slice(cursor); cursor++;
  } else if (key === "clear") { text = ""; cursor = 0; }
  else if (key === "left") {
    const before = [...text.slice(0, cursor)];
    before.pop();
    cursor = before.join("").length;
  } else if (key === "right") {
    const next = [...text.slice(cursor)][0] || "";
    cursor = Math.min(text.length, cursor + next.length);
  }
  else if (key === "home") cursor = 0;
  else if (key === "end") cursor = text.length;
  else if (typeof key === "string" && key.length) {
    text = text.slice(0, cursor) + key + text.slice(cursor);
    cursor += key.length;
  }
  return { text, cursor };
}

/* ---- Optional AI assistants: local by default, cloud BYOK ----
   The local assistant (docs/voice-assistant.md) is the default and
   needs no account. Cloud/LAN providers are strictly opt-in,
   "bring your own key" through official APIs, keys stored locally
   encrypted and never in settings/exports or this repository.
   The provider receives only the request plus a minimal launcher
   context, and only with explicit consent. Honest limits: Alexa
   and consumer Google Assistant/Gemini offer no free equivalent
   integration (certification/partnership), and Muse has no
   promised public API — they are listed as unavailable, not faked. */
const AI_PROVIDERS = {
  local:     { name: "PlumeTV local assistant", kind: "local",
               api: "local", needsKey: false, available: true },
  openai:    { name: "ChatGPT (OpenAI API)", kind: "cloud",
               api: "openai", needsKey: true, available: true,
               endpoint: "https://api.openai.com/v1/chat/completions",
               defaultModel: "gpt-4o-mini" },
  anthropic: { name: "Claude (Anthropic API)", kind: "cloud",
               api: "anthropic", needsKey: true, available: true,
               endpoint: "https://api.anthropic.com/v1/messages",
               defaultModel: "claude-sonnet-4-5" },
  gemini:    { name: "Gemini (Google AI API)", kind: "cloud",
               api: "gemini", needsKey: true, available: true,
               endpoint: "https://generativelanguage.googleapis.com/v1beta/models",
               defaultModel: "gemini-2.5-flash" },
  mistral:   { name: "Mistral AI API", kind: "cloud",
               api: "openai", needsKey: true, available: true,
               endpoint: "https://api.mistral.ai/v1/chat/completions",
               defaultModel: "mistral-small-latest" },
  ollama:    { name: "Ollama (home network)", kind: "lan",
               api: "openai", needsKey: false, available: true,
               endpoint: "http://localhost:11434/v1/chat/completions",
               defaultModel: "llama3.2" },
  lmstudio:  { name: "LM Studio (home network)", kind: "lan",
               api: "openai", needsKey: false, available: true,
               endpoint: "http://localhost:1234/v1/chat/completions",
               defaultModel: "local-model" },
  custom:    { name: "Custom OpenAI-compatible endpoint", kind: "cloud",
               api: "openai", needsKey: true, available: true,
               endpoint: "", defaultModel: "" },
  alexa:     { name: "Alexa", kind: "cloud", api: "none",
               needsKey: false, available: false,
               reason: "No free integration: Alexa on third-party TVs requires Amazon certification/partnership." },
  "google-assistant": { name: "Google Assistant", kind: "cloud",
               api: "none", needsKey: false, available: false,
               reason: "No free equivalent integration for third-party TV systems; the Gemini API above is the supported path." },
  muse:      { name: "Muse", kind: "cloud", api: "none",
               needsKey: false, available: false,
               reason: "No public API promised; cannot be integrated today." },
};

/* Minimal launcher context sent to a cloud provider — only with
   consent, and only names/labels, never history, files or keys. */
function aiMinimalContext(settings, { profileName, installedApps,
                                       language } = {}) {
  if (!settings.aiConsent) return null;
  return {
    device: "PlumeTV (Raspberry Pi TV)",
    language: language || "en",
    profile: profileName || null,
    installedApps: (installedApps || []).slice(0, 50),
  };
}

function validateAiConfig(settings, apiKey) {
  const provider = AI_PROVIDERS[settings.aiProvider];
  if (!provider) return { ok: false, error: "unknown provider" };
  if (!provider.available) return { ok: false, error: provider.reason };
  if (provider.needsKey && !apiKey) {
    return { ok: false, error: "API key required (bring your own key)" };
  }
  if (settings.aiProvider === "custom" &&
      !/^https:\/\//.test(settings.aiEndpoint || "")) {
    return { ok: false, error: "custom endpoint must be https" };
  }
  return { ok: true };
}

/* Build the official-API request for a provider. The returned
   headers contain the user's key: callers must never log them;
   redactAiRequest() exists for display/debug. */
function buildAiRequest(settings, apiKey, prompt, context) {
  const provider = AI_PROVIDERS[settings.aiProvider];
  const model = settings.aiModel || provider.defaultModel || "";
  const system = "You are the assistant of a PlumeTV television. " +
    "Answer briefly. You can suggest opening installed apps." +
    (context ? ` Context: ${JSON.stringify(context)}` : "");
  if (provider.api === "anthropic") {
    return { url: provider.endpoint,
      headers: { "content-type": "application/json",
        "x-api-key": apiKey, "anthropic-version": "2023-06-01" },
      body: { model, max_tokens: 512, system,
        messages: [{ role: "user", content: prompt }] } };
  }
  if (provider.api === "gemini") {
    return { url: `${provider.endpoint}/${model}:generateContent`,
      headers: { "content-type": "application/json",
        "x-goog-api-key": apiKey },
      body: { systemInstruction: { parts: [{ text: system }] },
        contents: [{ role: "user", parts: [{ text: prompt }] }] } };
  }
  // OpenAI-compatible: OpenAI, Mistral, Ollama, LM Studio, custom.
  const url = settings.aiProvider === "custom" || settings.aiEndpoint
    ? (settings.aiEndpoint || provider.endpoint) : provider.endpoint;
  const headers = { "content-type": "application/json" };
  if (apiKey) headers.authorization = `Bearer ${apiKey}`;
  return { url, headers,
    body: { model, messages: [
      { role: "system", content: system },
      { role: "user", content: prompt }] } };
}

function redactAiRequest(request) {
  const headers = { ...request.headers };
  for (const k of Object.keys(headers)) {
    if (/key|authorization/i.test(k)) headers[k] = "•••";
  }
  return { ...request, headers };
}

/* ---- First-boot onboarding (Fire Stick level, complete beginners) ----
   One question per screen, big text, Back always possible, "Later"
   always visible, no mandatory account, no technical step imposed.
   language -> country -> Wi-Fi -> profile (optional) -> popular
   apps of the country -> short skippable tour -> home. The tour is
   replayable from Settings. A single default profile means zero
   friction for people who never touch profiles. */
const ONBOARDING_STEPS = ["language", "country", "wifi", "timezone",
  "profile", "apps", "tour"];
const TOUR_CARDS = ["tour_home", "tour_search", "tour_store",
  "tour_settings", "tour_remote"];

/* action: "next" | "later" (skip this step) | "back".
   Returns the next step id, "home" when finished, or the same
   step when backing out of the first screen. */
function onboardingNext(step, action) {
  const i = ONBOARDING_STEPS.indexOf(step);
  if (i < 0) return "language";
  if (action === "back") return ONBOARDING_STEPS[Math.max(0, i - 1)];
  // "next" and "later" both advance; later just keeps defaults.
  return ONBOARDING_STEPS[i + 1] || "home";
}


/* ---- OTA update decision (mirrors system/ota.py) ---- */
function parseVersion(text) {
  const m = /^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?$/
    .exec(String(text || "").trim());
  if (!m) return null;
  return { nums: [Number(m[1]), Number(m[2]), Number(m[3])],
           pre: m[4] ? m[4].split(".") : [] };
}
function compareVersions(a, b) {
  const pa = parseVersion(a), pb = parseVersion(b);
  if (!pa || !pb) return 0;
  for (let i = 0; i < 3; i++) {
    if (pa.nums[i] !== pb.nums[i]) return pa.nums[i] < pb.nums[i] ? -1 : 1;
  }
  if (!pa.pre.length && !pb.pre.length) return 0;
  if (!pa.pre.length) return 1;   // release beats pre-release
  if (!pb.pre.length) return -1;
  return pa.pre.join(".") < pb.pre.join(".") ? -1 : 1;
}
/* Newest GitHub release with a bundle + SHA256SUMS, channel-aware.
   Downgrades are never offered. */
function pickRelease(releases, current, channel = "stable") {
  let best = null;
  for (const rel of releases || []) {
    if (rel.draft) continue;
    if (channel === "stable" && rel.prerelease) continue;
    const version = String(rel.tag_name || "").replace(/^v/, "");
    if (!parseVersion(version) || compareVersions(version, current) <= 0) {
      continue;
    }
    const names = (rel.assets || []).map((a) => a.name);
    if (!names.includes(`plumetv-bundle-${version}.tar.gz`) ||
        !names.includes("SHA256SUMS")) continue;
    if (!best || compareVersions(version, best.version) > 0) {
      best = { version, prerelease: Boolean(rel.prerelease),
               notes: rel.body || "" };
    }
  }
  return best;
}

/* ---- Online wallpapers (Openverse, free licenses) ---- */
function openverseSearchUrl(query) {
  const params = new URLSearchParams({ q: query, license_type: "all",
    size: "large", page_size: "24" });
  return `https://api.openverse.org/v1/images/?${params}`;
}
function parseOpenverse(data) {
  return ((data && data.results) || [])
    .filter((i) => i.url && (i.width || 0) >= 1280)
    .map((i) => ({ id: i.id, title: i.title || "", url: i.url,
                   license: i.license || "", creator: i.creator || "" }));
}
function wallpaperCacheEvictions(entries, capMb = 50) {
  let total = entries.reduce((sum, e) => sum + e.sizeMb, 0);
  const evict = [];
  for (const e of [...entries].sort((a, b) => a.lastUsed - b.lastUsed)) {
    if (total <= capMb) break;
    evict.push(e.id); total -= e.sizeMb;
  }
  return evict;
}

/* Voice search transcript -> query (local recognition, no cloud). */
function voiceSearchQuery(transcript) {
  const cmd = parseVoiceCommand(transcript || "");
  if (cmd.intent === "search") return cmd.query;
  return normalizeText(transcript || "").trim();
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
  GAMEPAD_BUTTON_ACTIONS, gamepadAction, axesToDirection,
  keyboardAction, identifyController, CONTROLLER_SUPPORT,
  downloadQueueStep, offlineEvictions, mergeSyncEntries,
  makeGuestSession, guestExpired, makeTimer, dueTimers,
  timerRemainingSec, shouldShowNotification, classifyNasService,
  parseShareUrl, parseVoiceCommand, otaBootDecision, castSupport,
  KEYBOARD_LAYOUTS, keyboardLayoutFor, keyboardRows, longPressVariants,
  pinyinCandidates, nextKeyboardLang, applyTextKey,
  AI_PROVIDERS, aiMinimalContext, validateAiConfig,
  buildAiRequest, redactAiRequest,
  ONBOARDING_STEPS, TOUR_CARDS, onboardingNext,
  parseVersion, compareVersions, pickRelease,
  openverseSearchUrl, parseOpenverse, wallpaperCacheEvictions,
  voiceSearchQuery,
};

if (typeof module !== "undefined" && module.exports) module.exports = PlumeLib;
if (typeof window !== "undefined") window.PlumeLib = PlumeLib;
