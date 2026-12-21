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

console.log(`\n${passed} shell-lib tests passed.`);
