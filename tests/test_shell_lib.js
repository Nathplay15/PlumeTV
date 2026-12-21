"use strict";
/* Node tests for shell/lib.js — run: node tests/test_shell_lib.js */
const assert = require("node:assert");
const L = require("../shell/lib.js");

let passed = 0;
function check(name, fn) {
  fn();
  passed++;
  console.log(`OK   ${name}`);
}

check("settings merge keeps defaults and clamps", () => {
  const s = L.mergeSettings({ volume: 250, theme: "ocean", bogus: 1 });
  assert.equal(s.volume, 100);
  assert.equal(s.theme, "ocean");
  assert.equal(s.bogus, undefined);
  assert.equal(s.eqBands.length, 5);
});

check("equalizer presets and backend config", () => {
  assert.deepEqual(L.applyEqPreset("flat"), [0, 0, 0, 0, 0]);
  assert.equal(L.applyEqPreset("movie")[0], 4);
  const cfg = L.eqBackendConfig({ eqBands: [1, 2, 3, 4, 5] }, "full");
  assert.equal(cfg.backend, "pipewire");
  assert.equal(cfg.bands[4].freq, 14000);
  assert.match(cfg.mpvAf, /equalizer=f=60/);
  assert.equal(L.eqBackendConfig({ eqBands: [] }, "light").backend, "alsa");
});

check("profiles, PIN and parental rules", () => {
  const kids = L.makeProfile("Kids", { id: "kids", kids: true, pin: "1234" });
  assert.equal(L.checkPin(kids, "1234"), true);
  assert.equal(L.checkPin(kids, "0000"), false);
  assert.equal(L.profileCanUse(kids, { id: "x", type: "web" }), false);
  assert.equal(L.profileCanUse(kids, { id: "iptv", type: "native" }), true);
  const locked = L.makeProfile("A", { allowedApps: ["iptv"] });
  assert.equal(L.profileCanUse(locked, { id: "plex", type: "native" }), false);
});

check("M3U parsing with catch-up attributes", () => {
  const ch = L.parseM3U(`#EXTM3U
#EXTINF:-1 tvg-id="a" group-title="News" catchup="default" catchup-days="7",Chan A
https://x/a.m3u8?utc={utc}&duration={duration}
#EXTINF:-1 tvg-id="b",Chan B
https://x/b.m3u8`);
  assert.equal(ch.length, 2);
  assert.equal(ch[0].group, "News");
  assert.equal(ch[0].catchupDays, 7);
  assert.match(L.catchupUrl(ch[0], 1700000000000, 3600), /utc=1700000000/);
  assert.equal(L.catchupUrl(ch[1], 0), null);
});

check("XMLTV parsing, now/next and progress", () => {
  const progs = L.parseXMLTV(`<tv>
<programme start="20261221180000 +0100" stop="20261221190000 +0100" channel="a"><title>Show</title></programme>
<programme start="20261221190000 +0100" stop="20261221200000 +0100" channel="a"><title>Next</title></programme></tv>`);
  assert.equal(progs.length, 2);
  const at1830 = Date.UTC(2026, 11, 21, 17, 30); // 18:30 at +0100
  const { now, next } = L.nowNext(progs, "a", at1830);
  assert.equal(now.title, "Show");
  assert.equal(next.title, "Next");
  assert.equal(L.progressPercent(now, at1830), 50);
});

check("favorites, recents, continue watching", () => {
  assert.deepEqual(L.toggleFavorite(["a"], "b"), ["a", "b"]);
  assert.deepEqual(L.toggleFavorite(["a", "b"], "a"), ["b"]);
  assert.deepEqual(L.pushRecent(["a", "b"], "b"), ["b", "a"]);
  let cont = L.upsertContinue([], { id: "f", positionSec: 10, durationSec: 100 });
  assert.equal(cont.length, 1);
  cont = L.upsertContinue(cont, { id: "f", positionSec: 99, durationSec: 100 });
  assert.equal(cont.length, 0); // finished -> removed
});

check("global search is accent-insensitive and multi-source", () => {
  const res = L.globalSearch("meteo", {
    iptv: [{ id: "1", title: "Météo du soir" }],
    apps: [{ id: "meteo", name: "Weather" }],
  });
  assert.equal(res.length, 1);
  assert.equal(res[0].source, "iptv");
  assert.deepEqual(L.globalSearch("", { apps: [] }), []);
});

check("app ordering, pinning and free reorder", () => {
  const apps = [{ id: "a" }, { id: "b" }, { id: "c" }];
  const ordered = L.orderApps(apps, { pinned: ["c"], appOrder: ["b", "a", "c"] });
  assert.deepEqual(ordered.map((a) => a.id), ["c", "b", "a"]);
  assert.deepEqual(L.moveApp(["a", "b", "c"], "a", 1), ["b", "a", "c"]);
  assert.deepEqual(L.moveApp(["a", "b"], "a", -5), ["a", "b"]);
});

check("display modes and frame-rate matching", () => {
  assert.deepEqual(L.parseMode("1920x1080@50"), { width: 1920, height: 1080, hz: 50 });
  assert.equal(L.matchFrameRate(L.DEMO_MODES, 24, "1920x1080"), "1920x1080@24");
  assert.equal(L.matchFrameRate(L.DEMO_MODES, 25, "3840x2160"), "3840x2160@25");
  assert.equal(L.matchFrameRate(L.DEMO_MODES, 50, "1280x720"), "1280x720@50");
  assert.equal(L.VRR_SUPPORT.zero, false);
  assert.equal(L.VRR_SUPPORT.pi5, false);
});

check("store countries: recommendations, never geo-blocking", () => {
  const apps = [
    { id: "fr-app", name: "FR App", category: "media", countries: ["FR"] },
    { id: "jp-app", name: "JP App", category: "media", countries: ["JP"] },
    { id: "global", name: "Global", category: "media", countries: ["*"] },
    { id: "legacy", name: "Legacy", category: "media" }, // no field = worldwide
  ];
  // Popular in FR: local first, then worldwide; JP-only not recommended.
  assert.deepEqual(
    L.popularInCountry(apps, "FR").map((a) => a.id),
    ["fr-app", "global", "legacy"]);
  // "All countries" always lists everything, foreign apps included.
  assert.equal(L.filterStoreApps(apps,
    { countryFilter: "all", country: "FR" }).length, 4);
  // A specific-country filter shows that country plus worldwide.
  assert.deepEqual(L.filterStoreApps(apps,
    { countryFilter: "JP", country: "FR" }).map((a) => a.id),
    ["jp-app", "global", "legacy"]);
  assert.deepEqual(L.catalogCountries(apps), ["FR", "JP"]);
  assert.equal(L.offeredIn(apps[1], "FR"), false); // info only, no block
  assert.equal(L.detectCountry("fr-FR", null), "FR");
  assert.equal(L.detectCountry("en", "Europe/Paris"), "FR");
  assert.equal(L.resolveCountry({ country: "JP" }, "fr-FR", null), "JP");
  assert.equal(L.resolveCountry({ country: "auto" }, "de-DE", null), "DE");
  assert.equal(L.mergeSettings({ country: "france" }).country, "auto");
  // Search covers countries/languages too.
  const res = L.globalSearch("jp", { apps: [
    { id: "x", name: "X", countries: ["JP"], languages: ["ja"] }] });
  assert.equal(res.length, 1);
});

check("gamepad standard mapping, swap-ab and remap", () => {
  assert.equal(L.gamepadAction(0), "confirm"); // A / Cross
  assert.equal(L.gamepadAction(1), "back");    // B / Circle
  assert.equal(L.gamepadAction(2), "context"); // X / Square
  assert.equal(L.gamepadAction(3), "search");  // Y / Triangle
  assert.equal(L.gamepadAction(4), "tabPrev");
  assert.equal(L.gamepadAction(5), "tabNext");
  assert.equal(L.gamepadAction(6), "pageUp");
  assert.equal(L.gamepadAction(7), "pageDown");
  assert.equal(L.gamepadAction(12), "up");
  assert.equal(L.gamepadAction(15), "right");
  assert.equal(L.gamepadAction(16), "home");
  assert.equal(L.gamepadAction(99), null);
  // Nintendo-position layout swaps confirm/back.
  assert.equal(L.gamepadAction(0, { buttonLayout: "swap-ab" }), "back");
  assert.equal(L.gamepadAction(1, { buttonLayout: "swap-ab" }), "confirm");
  // Explicit remap wins over preset and standard mapping.
  assert.equal(L.gamepadAction(2, {}, { 2: "home" }), "home");
});

check("stick deadzone and dominant axis", () => {
  assert.equal(L.axesToDirection(0.1, -0.1, 35), null);
  assert.equal(L.axesToDirection(0.9, 0.2, 35), "right");
  assert.equal(L.axesToDirection(-0.9, 0.2, 35), "left");
  assert.equal(L.axesToDirection(0.2, 0.9, 35), "down");
  assert.equal(L.axesToDirection(0.2, -0.9, 35), "up");
  assert.equal(L.axesToDirection(0.2, 0, 10), "right");
  assert.equal(L.axesToDirection(undefined, undefined), null);
});

check("keyboard mapping", () => {
  assert.equal(L.keyboardAction("ArrowDown"), "down");
  assert.equal(L.keyboardAction("Enter"), "confirm");
  assert.equal(L.keyboardAction("Escape"), "back");
  assert.equal(L.keyboardAction("PageDown"), "pageDown");
  assert.equal(L.keyboardAction("/"), "search");
  assert.equal(L.keyboardAction("a"), null); // type-to-search instead
});

check("controller identification by vendor id and name", () => {
  assert.equal(L.identifyController(
    "Xbox 360 Controller (Vendor: 045e Product: 028e)").family, "xbox");
  assert.equal(L.identifyController(
    "DualSense Wireless Controller (Vendor: 054c Product: 0ce6)").family,
    "playstation");
  assert.equal(L.identifyController(
    "Nintendo Switch Pro Controller (Vendor: 057e Product: 2009)").family,
    "nintendo");
  assert.equal(L.identifyController("8BitDo Pro 2").family, "8bitdo");
  assert.equal(L.identifyController(
    "DragonRise Inc. Generic USB Joystick (Vendor: 0079 Product: 0006)").family,
    "generic"); // hitbox / arcade encoder
  const unknown = L.identifyController("Some Pad");
  assert.equal(unknown.family, "generic");
  assert.equal(unknown.vendorId, null);
  assert.equal(L.CONTROLLER_SUPPORT.xbox.dongle, true);
  assert.equal(L.CONTROLLER_SUPPORT.generic.rumble, false);
  // Input settings are clamped/validated on merge.
  const s = L.mergeSettings({ stickDeadzone: 500, buttonLayout: "weird" });
  assert.equal(s.stickDeadzone, 80);
  assert.equal(s.buttonLayout, "standard");
});

check("offline download queue and quota eviction", () => {
  let q = [];
  q = L.downloadQueueStep(q, { type: "add",
    item: { id: "a", sizeBytes: 100, addedAt: 1 } });
  q = L.downloadQueueStep(q, { type: "add",
    item: { id: "a", sizeBytes: 100, addedAt: 1 } }); // dedupe
  q = L.downloadQueueStep(q, { type: "add",
    item: { id: "b", sizeBytes: 100, addedAt: 2 } });
  q = L.downloadQueueStep(q, { type: "start", id: "a" });
  q = L.downloadQueueStep(q, { type: "done", id: "a" });
  q = L.downloadQueueStep(q, { type: "done", id: "b" });
  assert.equal(q.length, 2);
  q[0].watched = true;
  // Over quota: only the watched download is evicted.
  assert.deepEqual(L.offlineEvictions(q, 150), ["a"]);
  assert.deepEqual(L.offlineEvictions(q, 500), []);
  q = L.downloadQueueStep(q, { type: "remove", id: "b" });
  assert.equal(q.length, 1);
});

check("multi-TV sync merge is last-writer-wins", () => {
  const merged = L.mergeSyncEntries(
    [{ key: "theme", value: "ocean", updatedAt: 10, deviceId: "tv1" },
     { key: "volume", value: 40, updatedAt: 5, deviceId: "tv1" }],
    [{ key: "theme", value: "mono", updatedAt: 12, deviceId: "tv2" },
     { key: "volume", value: null, updatedAt: 9, deviceId: "tv2",
       deleted: true }]);
  assert.deepEqual(merged, [
    { key: "theme", value: "mono", updatedAt: 12, deviceId: "tv2" }]);
});

check("guest session expiry, timers, notifications DND", () => {
  const g = L.makeGuestSession(1000, 60);
  assert.equal(L.guestExpired(g, 1000 + 59 * 60000), false);
  assert.equal(L.guestExpired(g, 1000 + 61 * 60000), true);
  const t = L.makeTimer("Pasta", 10, 0);
  assert.equal(L.timerRemainingSec(t, 60000), 540);
  assert.equal(L.dueTimers([t], 10 * 60000).length, 1);
  assert.equal(L.dueTimers([t], 0).length, 0);
  const on = { phoneNotifications: true, notificationsDnd: "night" };
  assert.equal(L.shouldShowNotification(on, {}, 12), true);
  assert.equal(L.shouldShowNotification(on, {}, 23), false);
  assert.equal(L.shouldShowNotification(on, { priority: "urgent" }, 23), true);
  assert.equal(L.shouldShowNotification(
    { phoneNotifications: false, notificationsDnd: "off" }, {}, 12), false);
});

check("NAS discovery parsing and local voice commands", () => {
  assert.equal(L.classifyNasService("_smb._tcp"), "smb");
  assert.equal(L.classifyNasService("_nfs._tcp"), "nfs");
  assert.equal(L.classifyNasService("_http._tcp"), null);
  assert.deepEqual(L.parseShareUrl("smb://nas.local/films"),
    { protocol: "smb", host: "nas.local", path: "/films" });
  assert.equal(L.parseShareUrl("https://example.com"), null);
  assert.deepEqual(L.parseVoiceCommand("ouvre Jellyfin"),
    { intent: "open", target: "jellyfin" });
  assert.deepEqual(L.parseVoiceCommand("search dune"),
    { intent: "search", query: "dune" });
  assert.deepEqual(L.parseVoiceCommand("minuteur 12 minutes"),
    { intent: "timer", minutes: 12 });
  assert.deepEqual(L.parseVoiceCommand("volume plus"),
    { intent: "volume", delta: 5 });
  assert.equal(L.parseVoiceCommand("blabla").intent, "unknown");
});

check("OTA rollback decision and honest cast support", () => {
  assert.deepEqual(
    L.otaBootDecision({ slot: "b", bootAttempts: 1, healthOk: true }),
    { action: "keep", slot: "b", markGood: true });
  assert.equal(L.otaBootDecision(
    { slot: "b", bootAttempts: 2, healthOk: false }).action, "retry");
  assert.deepEqual(L.otaBootDecision(
    { slot: "b", bootAttempts: 3, healthOk: false }),
    { action: "rollback", slot: "a", markGood: false });
  assert.equal(L.castSupport("zero").dlna, true);
  assert.equal(L.castSupport("zero").miracast, false);
  assert.equal(L.castSupport("pi5").miracast, true);
  assert.equal(L.castSupport("pi5").googleCastOfficial, false);
  assert.equal(L.castSupport("pi3").googleCastExperimental, true);
  assert.equal(L.castSupport("zero").googleCastExperimental, false);
});

check("virtual keyboard layouts for all 25 languages", () => {
  const langs = ["en","fr","es","de","it","pt","nl","pl","ru","uk","tr",
    "ar","zh","ja","ko","hi","sv","da","fi","cs","el","he","id","vi","th"];
  for (const lang of langs) {
    assert.ok(L.keyboardLayoutFor(lang).length >= 3, lang);
    assert.ok(L.keyboardRows(lang).join("").length >= 20, lang);
  }
  assert.match(L.keyboardLayoutFor("fr")[0], /^azerty/); // AZERTY
  assert.match(L.keyboardLayoutFor("de")[0], /^qwertz/); // QWERTZ
  assert.match(L.keyboardLayoutFor("ru").join(""), /й/); // Cyrillic
  assert.match(L.keyboardLayoutFor("ar").join(""), /ض/); // Arabic
  assert.match(L.keyboardLayoutFor("he").join(""), /ק/); // Hebrew
  assert.match(L.keyboardLayoutFor("el").join(""), /α/); // Greek
  assert.match(L.keyboardLayoutFor("ja").join(""), /あ/); // kana
  assert.match(L.keyboardLayoutFor("ko").join(""), /ㅂ/); // hangul jamo
  assert.match(L.keyboardLayoutFor("hi").join(""), /क/); // Devanagari
  assert.match(L.keyboardLayoutFor("th").join(""), /ก|ฟ/); // Thai
  assert.equal(L.keyboardRows("en", "symbols")[0], "1234567890");
  assert.match(L.keyboardRows("en", "emoji").join(""), /😀/);
  assert.deepEqual(L.longPressVariants("e"), ["è", "é", "ê", "ë"]);
  assert.deepEqual(L.longPressVariants("q"), []);
  assert.ok(L.pinyinCandidates("ni").includes("你"));
  assert.deepEqual(L.pinyinCandidates(""), []);
  assert.equal(L.nextKeyboardLang("fr", ["en", "fr", "de"]), "de");
  assert.equal(L.nextKeyboardLang("de", ["en", "fr", "de"]), "en");
});

check("virtual keyboard text editing state", () => {
  let s = { text: "", cursor: 0 };
  s = L.applyTextKey(s, "b"); s = L.applyTextKey(s, "o");
  s = L.applyTextKey(s, "n"); s = L.applyTextKey(s, "space");
  s = L.applyTextKey(s, "🎬");
  assert.equal(s.text, "bon 🎬");
  s = L.applyTextKey(s, "left");
  s = L.applyTextKey(s, "backspace"); // removes the space
  assert.equal(s.text, "bon🎬");
  s = L.applyTextKey(s, "home"); s = L.applyTextKey(s, "X");
  assert.equal(s.text, "Xbon🎬");
  assert.deepEqual(L.applyTextKey(s, "clear"), { text: "", cursor: 0 });
});

check("AI providers: local default, BYOK cloud, honest unavailable", () => {
  const s = L.mergeSettings(null);
  assert.equal(s.aiProvider, "local");
  assert.equal(s.aiConsent, false);
  assert.ok(!("aiApiKey" in s), "key never in settings/exports");
  for (const id of ["openai", "anthropic", "gemini", "mistral",
                    "ollama", "lmstudio", "custom"]) {
    assert.equal(L.AI_PROVIDERS[id].available, true, id);
  }
  for (const id of ["alexa", "google-assistant", "muse"]) {
    assert.equal(L.AI_PROVIDERS[id].available, false, id);
    assert.ok(L.AI_PROVIDERS[id].reason.length > 10, id);
    assert.equal(L.validateAiConfig({ ...s, aiProvider: id }, "k").ok, false);
  }
  assert.equal(L.validateAiConfig({ ...s, aiProvider: "openai" }, "").ok, false);
  assert.equal(L.validateAiConfig({ ...s, aiProvider: "openai" }, "k").ok, true);
  assert.equal(L.validateAiConfig(
    { ...s, aiProvider: "custom", aiEndpoint: "http://x" }, "k").ok, false);
  assert.equal(L.validateAiConfig(
    { ...s, aiProvider: "custom", aiEndpoint: "https://x" }, "k").ok, true);
});

check("AI requests use official APIs, minimal context only with consent", () => {
  const s = L.mergeSettings(null);
  assert.equal(L.aiMinimalContext(s, { installedApps: ["Jellyfin"] }), null);
  const ctx = L.aiMinimalContext({ ...s, aiConsent: true },
    { profileName: "Family", installedApps: ["Jellyfin"], language: "fr" });
  assert.deepEqual(ctx.installedApps, ["Jellyfin"]);
  const openai = L.buildAiRequest({ ...s, aiProvider: "openai" },
    "secret", "hello", ctx);
  assert.match(openai.url, /api\.openai\.com/);
  assert.equal(openai.headers.authorization, "Bearer secret");
  assert.match(JSON.stringify(openai.body), /Jellyfin/);
  const noCtx = L.buildAiRequest({ ...s, aiProvider: "openai" },
    "secret", "hello", null);
  assert.doesNotMatch(JSON.stringify(noCtx.body), /Jellyfin/);
  const claude = L.buildAiRequest({ ...s, aiProvider: "anthropic" },
    "secret", "hello", null);
  assert.equal(claude.headers["x-api-key"], "secret");
  const gemini = L.buildAiRequest({ ...s, aiProvider: "gemini" },
    "secret", "hello", null);
  assert.match(gemini.url, /generativelanguage\.googleapis\.com/);
  assert.equal(gemini.headers["x-goog-api-key"], "secret");
  const ollama = L.buildAiRequest({ ...s, aiProvider: "ollama" },
    "", "hello", null);
  assert.ok(!ollama.headers.authorization, "LAN provider needs no key");
  const redacted = L.redactAiRequest(openai);
  assert.doesNotMatch(JSON.stringify(redacted), /secret/);
});

check("onboarding flow: order, Later skips, Back always possible", () => {
  assert.deepEqual(L.ONBOARDING_STEPS,
    ["language", "country", "wifi", "timezone", "profile", "apps", "tour"]);
  let step = "language";
  const seen = [step];
  while (step !== "home") {
    step = L.onboardingNext(step, "later"); // Later everywhere works
    seen.push(step);
  }
  assert.deepEqual(seen, [...L.ONBOARDING_STEPS, "home"]);
  assert.equal(L.onboardingNext("wifi", "back"), "country");
  assert.equal(L.onboardingNext("language", "back"), "language");
  assert.equal(L.TOUR_CARDS.length, 5);
});

check("OTA pickRelease: channel, bundle required, no downgrade", () => {
  const rel = (tag, pre) => ({ tag_name: tag, prerelease: pre, draft: false,
    assets: [{ name: `plumetv-bundle-${tag.replace("v", "")}.tar.gz` },
             { name: "SHA256SUMS" }] });
  assert.equal(L.compareVersions("1.0.0-beta", "1.0.0"), -1);
  assert.equal(L.pickRelease([rel("v0.3.0", true)], "0.2.0", "stable"), null);
  assert.equal(L.pickRelease([rel("v0.3.0", true)], "0.2.0", "prerelease").version, "0.3.0");
  assert.equal(L.pickRelease([rel("v0.1.0", false)], "0.2.0", "stable"), null);
  const noBundle = { tag_name: "v9.9.9", prerelease: false, assets: [] };
  assert.equal(L.pickRelease([noBundle], "0.2.0", "stable"), null);
});

check("online wallpapers + voice search", () => {
  assert.match(L.openverseSearchUrl("sea"), /api\.openverse\.org/);
  const parsed = L.parseOpenverse({ results: [
    { id: 1, url: "https://x/a.jpg", width: 1920, license: "cc0" },
    { id: 2, url: "https://x/b.jpg", width: 640 }] });
  assert.equal(parsed.length, 1);
  assert.equal(L.voiceSearchQuery("recherche Dune"), "dune");
});

console.log(`\n${passed} shell-lib tests passed.`);
