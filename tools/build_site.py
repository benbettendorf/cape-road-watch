#!/usr/bin/env python3
"""Build the caperoadwatch.co.za site (an installable web app) into site/.

Cloudflare Pages runs this on every push to main:
  Build command:     python3 tools/build_site.py
  Output directory:  site

The site is the same app as the old public page (built from app/claude-version.html), plus:
- a full HTML page with its own title, link preview, icons and manifest, so phones can install it,
- the Liquid Glass look (frosted header and floating tab bar),
- self-hosted fonts (no Google requests), security headers (pwa/_headers),
- a service worker so it opens offline with the last events it loaded,
- the event and film data served from the same address (copied from events.json and films.json).

Usage: python3 tools/build_site.py [OUTPUT_DIR]   (default: site)
"""
import hashlib
import html
import re
from datetime import datetime, timedelta, timezone
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_public as bp  # noqa: E402
import event_pages  # noqa: E402

SAST = timezone(timedelta(hours=2))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PWA = os.path.join(ROOT, "pwa")
SITE_URL = "https://caperoadwatch.co.za/"
TITLE = "Cape Road Watch: Cape Town road closures and traffic"
DESCRIPTION = ("Road closures, traffic and crowds from events in Cape Town and the Winelands, checked every morning. "
               "See what affects your drive today and this week.")
INDEXABLE = True  # False hides the site from Google (then also add "X-Robots-Tag: noindex" back to pwa/_headers)

GOOGLE_FONT_LINKS = [
    '<link rel="preconnect" href="https://fonts.googleapis.com">\n',
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n',
    '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Overpass:wght@400;600;800&family=Overpass+Mono:wght@400;600&family=Source+Sans+3:wght@400;600&display=swap">\n',
]
FONTS = [
    ("Overpass", 400, "overpass-latin-400-normal.woff2"),
    ("Overpass", 600, "overpass-latin-600-normal.woff2"),
    ("Overpass", 800, "overpass-latin-800-normal.woff2"),
    ("Overpass Mono", 400, "overpass-mono-latin-400-normal.woff2"),
    ("Overpass Mono", 600, "overpass-mono-latin-600-normal.woff2"),
    ("Source Sans 3", 400, "source-sans-3-latin-400-normal.woff2"),
    ("Source Sans 3", 600, "source-sans-3-latin-600-normal.woff2"),
]

# Data comes from this site. The service worker answers with the saved copy when offline and marks it.
SITE_LOADER = '''const DATA_URL = "/events.json";
const FILMS_URL = "/films.json";
async function getJson(u) {
  const r = await fetch(u, { cache: "no-cache" });
  if (!r.ok) throw new Error("HTTP " + r.status);
  return { j: await r.json(), offline: r.headers.get("x-rw-offline") === "1" };
}
async function loadFilms() {
  try {
    const { j } = await getJson(FILMS_URL);
    if (j && j.days) { films = { days: j.days, generatedAt: j.generatedAt }; if (raw.length) render(); }
  } catch (err) { /* film shoots are optional */ }
}
let lastLoad = 0;
async function loadEvents(first) {
  lastLoad = Date.now();
  loadFilms();
  try {
    const { j, offline } = await getJson(DATA_URL);
    window.__rwOffline = offline;
    raw = Array.isArray(j.events) ? j.events : [];
    meta = j.meta || null;
    render();
  } catch (err) {
    if (first || !raw.length) { $("status").hidden = false; $("status").textContent = "Couldn't load the events. Check your connection and try again."; }
  }
}
loadEvents(true);
setInterval(() => { if (document.visibilityState === "visible") loadEvents(false); }, 30 * 60e3);
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible" && Date.now() - lastLoad > 5 * 60e3) loadEvents(false); });
window.addEventListener("online", () => loadEvents(false));
'''

GLASS_CSS = '''
#rw .static-list { padding: 8px 0 24px; color: var(--fg); }
#rw .static-list h2 { font-size: 1.1rem; text-transform: none; margin: 0 0 8px; }
#rw .static-list ul { margin: 0; padding-left: 1.1em; display: grid; gap: 6px; font-size: 0.95rem; }
/* ===== App version: Liquid Glass layer ===== */
html, body { margin: 0; background: var(--bg); }
#rw { min-height: 100vh; padding-bottom: calc(96px + env(safe-area-inset-bottom, 0px)); }
#rw .band { position: sticky; top: 0; z-index: 15; background: rgba(244, 195, 0, 0.74); -webkit-backdrop-filter: blur(20px) saturate(180%); backdrop-filter: blur(20px) saturate(180%); border-bottom: 1px solid rgba(17, 17, 17, 0.28); box-shadow: inset 0 -1px 0 rgba(255, 255, 255, 0.45), 0 6px 24px rgba(0, 0, 0, 0.08); padding-top: env(safe-area-inset-top, 0px); }
#rw .band .btn-band { border-radius: 999px; border-width: 1.5px; background: rgba(255, 255, 255, 0.28); -webkit-backdrop-filter: blur(8px); backdrop-filter: blur(8px); box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.6); }
#rw .viewtabs { position: fixed; z-index: 20; left: 12px; right: 12px; bottom: calc(12px + env(safe-area-inset-bottom, 0px)); max-width: 520px; margin: 0 auto; padding: 6px; gap: 4px; border: 1px solid rgba(255, 255, 255, 0.6); border-radius: 28px; background: rgba(255, 255, 255, 0.55); -webkit-backdrop-filter: blur(24px) saturate(190%); backdrop-filter: blur(24px) saturate(190%); box-shadow: 0 12px 34px rgba(0, 0, 0, 0.2), inset 0 1px 0 rgba(255, 255, 255, 0.85), inset 0 -1px 0 rgba(0, 0, 0, 0.05); }
#rw .viewtabs button { min-height: 54px; margin: 0; border: 0; border-radius: 22px; flex-direction: column; gap: 3px; padding: 4px 2px; font-size: 0.72rem; letter-spacing: 0.01em; color: var(--muted); }
#rw .viewtabs button svg { display: block !important; width: 22px; height: 22px; }
#rw .viewtabs .long { display: none !important; }
#rw .viewtabs .short { display: inline !important; }
#rw .viewtabs button[aria-pressed="true"] { color: var(--fg); background: rgba(244, 195, 0, 0.42); box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.7), 0 1px 2px rgba(0, 0, 0, 0.08); }
#rw .glance-row, #rw .alert, #rw .ev, #rw .area, #rw .shoot, #rw .notice, #rw .mine, #rw .busy-row, #rw .ongo-head, #rw .map-frame, #rw .install-tip { border-radius: 14px; }
#rw .cal-day { border-radius: 10px; }
#rw .ev, #rw .day, #rw .viewtabs + * { scroll-margin-top: calc(120px + env(safe-area-inset-top, 0px)); }
#rw #secList { scroll-margin-top: calc(110px + env(safe-area-inset-top, 0px)); }
#rw .daytab { border-radius: 12px; }
#rw .seg button, #rw .search { border-radius: 999px; }
#rw .search { padding: 9px 16px; }
@media (max-width: 560px) {
  #rw .cat-chips, #rw #rangeSeg { flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; margin-inline: -16px; padding-inline: 16px; }
  #rw .cat-chips::-webkit-scrollbar, #rw #rangeSeg::-webkit-scrollbar { display: none; }
  #rw .seg button { flex: none; min-height: 40px; padding: 6px 14px; }
}
#rw .install-tip { position: fixed; z-index: 30; left: 12px; right: 12px; bottom: calc(92px + env(safe-area-inset-bottom, 0px)); max-width: 440px; margin: 0 auto; display: flex; gap: 10px 12px; align-items: center; flex-wrap: wrap; padding: 14px 14px 12px; border: 1px solid rgba(255, 255, 255, 0.7); border-radius: 20px; background: rgba(255, 255, 255, 0.86); -webkit-backdrop-filter: blur(24px) saturate(180%); backdrop-filter: blur(24px) saturate(180%); box-shadow: 0 16px 40px rgba(0, 0, 0, 0.28); animation: rwTipIn 0.35s ease-out; }
#rw .install-tip img { width: 44px; height: 44px; border-radius: 11px; flex: none; }
#rw .install-tip p { margin: 0; flex: 1 1 180px; min-width: 0; font-size: 0.95rem; line-height: 1.35; padding-right: 26px; }
#rw .install-tip .tip-x { position: absolute; top: 6px; right: 6px; width: 40px; height: 40px; border: 0; background: none; color: var(--muted); font-size: 1.4rem; line-height: 1; text-align: center; cursor: pointer; border-radius: 999px; }
#rw .install-tip .tip-btns { display: flex; gap: 8px; margin-left: auto; }
#rw .install-tip[data-arrow]::after { content: ""; position: absolute; bottom: -9px; width: 18px; height: 18px; background: inherit; border-right: 1px solid rgba(255, 255, 255, 0.7); border-bottom: 1px solid rgba(255, 255, 255, 0.7); transform: rotate(45deg); }
#rw .install-tip[data-arrow="right"]::after { right: 26px; }
#rw .install-tip[data-arrow="centre"]::after { left: calc(50% - 9px); }
@keyframes rwTipIn { from { opacity: 0; transform: translateY(14px); } to { opacity: 1; transform: none; } }
@media (prefers-reduced-motion: reduce) { #rw .install-tip { animation: none; } }
#rw .icon-pick { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 0.85rem; color: var(--muted); }
#rw .icon-pick button { display: inline-flex; align-items: center; gap: 6px; border: 1px solid var(--line); background: var(--surface); color: var(--fg); border-radius: 999px; padding: 4px 12px 4px 4px; min-height: 40px; cursor: pointer; font-size: 0.85rem; }
#rw .icon-pick button img { width: 30px; height: 30px; border-radius: 8px; }
#rw .icon-pick button[aria-pressed="true"] { border-color: var(--fg); box-shadow: inset 0 0 0 1px var(--fg); font-weight: 600; }
#rw .install-tip .icon-pick { flex-basis: 100%; }
#rw .icon-pick-wrap { padding-block: 0 28px; display: flex; flex-wrap: wrap; align-items: center; gap: 10px 16px; }
#rw .install-link { font-weight: 600; }
@media (prefers-color-scheme: dark) {
  #rw .band { background: rgba(244, 195, 0, 0.84); }
  #rw .viewtabs { background: rgba(32, 37, 43, 0.6); border-color: rgba(255, 255, 255, 0.14); box-shadow: 0 12px 34px rgba(0, 0, 0, 0.5), inset 0 1px 0 rgba(255, 255, 255, 0.12); }
  #rw .viewtabs button[aria-pressed="true"] { background: rgba(244, 195, 0, 0.26); }
  #rw .install-tip { background: rgba(32, 37, 43, 0.9); border-color: rgba(255, 255, 255, 0.14); }
  #rw .install-tip[data-arrow]::after { border-color: rgba(255, 255, 255, 0.14); }
}
'''

APP_SCRIPT = '''<script>
// Home screen icon choice (yellow by default). Phones keep the icon that was selected when the app was added.
const ICONS = {
  yellow: { apple: "/icons/apple-touch-icon.png", manifest: "/manifest.webmanifest", img: "/icons/icon-192.png", label: "Yellow" },
  dark: { apple: "/icons/apple-touch-icon-dark.png", manifest: "/manifest-dark.webmanifest", img: "/icons/icon-dark-192.png", label: "Dark" }
};
function iconChoice() { try { return localStorage.getItem("rw.icon") === "dark" ? "dark" : "yellow"; } catch (e) { return "yellow"; } }
function setIcon(k) {
  try { localStorage.setItem("rw.icon", k); } catch (e) {}
  document.getElementById("appleIcon").href = ICONS[k].apple;
  document.getElementById("manifestLink").href = ICONS[k].manifest;
  document.querySelectorAll(".icon-pick button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.icon === k)));
  document.querySelectorAll(".install-tip > img").forEach((i) => { i.src = ICONS[k].img; });
}
function iconPicker() {
  const box = document.createElement("div"); box.className = "icon-pick"; box.setAttribute("role", "group"); box.setAttribute("aria-label", "Home screen icon");
  const lab = document.createElement("span"); lab.textContent = "Home screen icon:"; box.append(lab);
  for (const k of ["yellow", "dark"]) {
    const b = document.createElement("button"); b.type = "button"; b.dataset.icon = k; b.setAttribute("aria-pressed", String(iconChoice() === k));
    const img = document.createElement("img"); img.src = ICONS[k].img; img.alt = "";
    b.append(img, ICONS[k].label); b.onclick = () => setIcon(k); box.append(b);
  }
  return box;
}
// Install prompts. Phones get a one-time pop-up a few seconds after the first visit; "Install the app" at the bottom brings it back.
const STANDALONE = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
const UA = navigator.userAgent;
const IOS = /iphone|ipad|ipod/i.test(UA) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
// Built-in browsers of other apps (Facebook, Instagram, WhatsApp, TikTok and similar) can't add to the home screen.
const IN_APP = /FBAN|FBAV|FB_IAB|FBIOS|Instagram|WhatsApp|Messenger|LinkedInApp|Snapchat|TikTok|musical_ly|Line\\/|MicroMessenger|; wv\\)/i.test(UA);
const PHONE = matchMedia("(max-width: 820px) and (pointer: coarse)").matches;
let deferredPrompt = null;
// Safari on iOS 26 hides Share behind the ••• button (Compact layout, the default). Other iPhone browsers show Share in their own bar.
const SAFARI_VER = (/Version\\/(\\d+)/.exec(UA) || [])[1] * 1 || 0;
const IOS_SAFARI = IOS && !/CriOS|FxiOS|EdgiOS|OPiOS|GSA\\//.test(UA) && !IN_APP;
function installText() {
  if (IN_APP) return IOS
    ? "To add Cape Road Watch to your home screen, open this page in Safari first: use this app's menu (often \\u2022\\u2022\\u2022), then \\u201cOpen in Safari\\u201d or \\u201cOpen in browser\\u201d."
    : "To add Cape Road Watch to your home screen, open this page in Chrome first: use this app's menu (\\u22ee), then \\u201cOpen in Chrome\\u201d or \\u201cOpen in browser\\u201d.";
  if (IOS_SAFARI && SAFARI_VER >= 26) return "Add Cape Road Watch to your home screen: tap \\u2022\\u2022\\u2022 below, then Share, then \\u201cAdd to Home Screen\\u201d.";
  if (IOS_SAFARI) return "Add Cape Road Watch to your home screen: tap the Share button below, then \\u201cAdd to Home Screen\\u201d.";
  if (IOS) return "Add Cape Road Watch to your home screen: tap the Share button (or open the menu, then Share), then \\u201cAdd to Home Screen\\u201d.";
  if (deferredPrompt) return "Add Cape Road Watch to your home screen for quick access, even with no signal.";
  return "Add Cape Road Watch to your home screen: open your browser's menu (\\u22ee), then \\u201cAdd to Home screen\\u201d or \\u201cInstall app\\u201d.";
}
function tipDone() { try { localStorage.setItem("rw.installTip", "done"); } catch (e) {} }
async function runPrompt() {
  const e = deferredPrompt; if (!e) return;
  deferredPrompt = null;
  e.prompt(); try { await e.userChoice; } catch (err) {}
}
function showTip() {
  const old = document.querySelector(".install-tip"); if (old) old.remove();
  const el = document.createElement("section");
  el.className = "install-tip"; el.setAttribute("role", "dialog"); el.setAttribute("aria-label", "Add to home screen");
  // Point at Safari's own bar below the page: ••• sits at the bottom right on iOS 26, Share in the middle before that.
  if (IOS_SAFARI) el.dataset.arrow = SAFARI_VER >= 26 ? "right" : "centre";
  const img = document.createElement("img"); img.src = ICONS[iconChoice()].img; img.alt = "";
  const p = document.createElement("p"); p.textContent = installText();
  const close = () => { tipDone(); el.remove(); };
  const x = document.createElement("button"); x.type = "button"; x.className = "tip-x"; x.setAttribute("aria-label", "Close"); x.textContent = "\\u00d7"; x.onclick = close;
  el.append(img, p, x, iconPicker());
  const btns = document.createElement("div"); btns.className = "tip-btns";
  if (deferredPrompt && !IN_APP) {
    const b = document.createElement("button"); b.type = "button"; b.className = "btn btn-sign"; b.textContent = "Install";
    b.onclick = async () => { await runPrompt(); close(); };
    btns.append(b);
  }
  const n = document.createElement("button"); n.type = "button"; n.className = "btn btn-quiet"; n.textContent = "Not now"; n.onclick = close;
  btns.append(n); el.append(btns);
  (document.getElementById("rw") || document.body).append(el);
  document.addEventListener("keydown", function esc(ev) { if (ev.key === "Escape" && el.isConnected) { close(); document.removeEventListener("keydown", esc); } });
}
function addPicker() {
  if (STANDALONE || document.querySelector(".icon-pick-wrap")) return;
  const foot = document.getElementById("foot"); if (!foot || !foot.parentNode) return;
  const wrap = document.createElement("div"); wrap.className = "wrap icon-pick-wrap";
  const inst = document.createElement("button"); inst.type = "button"; inst.className = "btn btn-quiet install-link"; inst.id = "installLink";
  inst.textContent = "Install the app"; inst.hidden = !PHONE;
  inst.onclick = () => { if (deferredPrompt && !IN_APP) runPrompt(); else showTip(); };
  wrap.append(inst, iconPicker());
  foot.parentNode.after(wrap);
}
addPicker();
(() => {
  if ("serviceWorker" in navigator) window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
  if (STANDALONE) return;
  let done = false; try { done = localStorage.getItem("rw.installTip") === "done"; } catch (e) {}
  const auto = PHONE && !done;
  const t0 = Date.now(), DELAY = 4000;
  const later = () => setTimeout(() => { if (!document.querySelector(".install-tip")) showTip(); }, Math.max(0, DELAY - (Date.now() - t0)));
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault(); deferredPrompt = e;
    const link = document.getElementById("installLink"); if (link) link.hidden = false;
    if (auto && !IN_APP) later();
  });
  window.addEventListener("appinstalled", () => {
    tipDone(); deferredPrompt = null;
    document.querySelectorAll(".install-tip, #installLink").forEach((n) => n.remove());
  });
  if (auto && (IOS || IN_APP)) later();
})();
</script>
'''


ALERTS_SCRIPT = r"""<style>
#rw .al-dlg .sheet { max-width: 520px; }
#rw .al-intro { margin: 0; color: var(--muted); }
#rw .al-row { display: grid; gap: 6px; }
#rw .al-row > b { font-size: 0.9rem; }
#rw .al-levels { display: flex; flex-wrap: wrap; gap: 6px; }
#rw .al-levels label { display: inline-flex; align-items: center; gap: 8px; min-height: 42px; padding: 0 14px; border: 1.5px solid var(--line); border-radius: 999px; cursor: pointer; background: var(--surface-2); font-weight: 600; }
#rw .al-levels input { position: absolute; opacity: 0; pointer-events: none; }
#rw .al-levels label:has(input:checked) { border-color: var(--fg); background: var(--surface); box-shadow: inset 0 0 0 1px var(--fg); }
#rw .al-levels i { width: 10px; height: 10px; border-radius: 50%; background: var(--c); }
#rw .al-time { min-height: 44px; border-radius: 10px; border: 1.5px solid var(--line); background: var(--surface-2); color: var(--fg); font: inherit; padding: 0 12px; max-width: 280px; }
#rw .al-areas { margin: 0; font-size: 0.95rem; }
#rw .al-areas button { background: none; border: 0; padding: 0; color: var(--link); font: inherit; text-decoration: underline; cursor: pointer; }
#rw .al-status { margin: 0; padding: 10px 12px; border-radius: 10px; background: var(--surface-2); font-weight: 600; }
#rw .al-status.on { background: var(--lv1-bg); color: var(--lv1-ink); }
#rw .al-status.err { background: var(--lv4-bg); color: var(--lv4-ink); }
#rw .al-status:empty { display: none; }
#rw .al-note { margin: 0; font-size: 0.85rem; color: var(--muted); }
#rw .al-link::before { content: ""; display: inline-block; width: 14px; height: 14px; margin-right: 6px; vertical-align: -2px; background: currentColor; -webkit-mask: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M12 22a2.5 2.5 0 0 0 2.45-2h-4.9A2.5 2.5 0 0 0 12 22zm7-6V11a7 7 0 0 0-5.5-6.84V3a1.5 1.5 0 0 0-3 0v1.16A7 7 0 0 0 5 11v5l-2 2v1h18v-1z'/%3E%3C/svg%3E") center/contain no-repeat; mask: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M12 22a2.5 2.5 0 0 0 2.45-2h-4.9A2.5 2.5 0 0 0 12 22zm7-6V11a7 7 0 0 0-5.5-6.84V3a1.5 1.5 0 0 0-3 0v1.16A7 7 0 0 0 5 11v5l-2 2v1h18v-1z'/%3E%3C/svg%3E") center/contain no-repeat; }
</style>
<script>
// Disruption alerts (Web Push). Settings stay on this device; the server keeps only the push address, areas, level and time.
(() => {
  const ZONE_NAMES = { cbd: "City Centre & Foreshore", greenpoint: "Green Point & Waterfront", atlantic: "Atlantic Seaboard", southern: "Southern Suburbs", northern: "Northern Suburbs", flats: "Cape Flats & N2", farsouth: "Far South", westcoast: "Blouberg & West Coast", helderberg: "Helderberg", winelands: "Winelands", regional: "Routes into town" };
  const LEVEL_OPTS = [[3, "Medium and up"], [4, "High and up"], [5, "Extreme only"]];
  const TIME_OPTS = [["Evening before", ["17:00", "18:00", "19:00", "20:00", "21:00"]], ["On the morning", ["06:00", "06:30", "07:00"]]];
  const get = (k) => { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch (e) { return null; } };
  const set = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} };
  const zonesNow = () => { const p = get("rw.prefs"); return p && Array.isArray(p.zones) ? p.zones.filter((z) => ZONE_NAMES[z]) : []; };
  const standalone = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
  const ios = /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const supported = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  const b64ToBytes = (b) => { const s = (b + "===".slice((b.length + 3) % 4)).replace(/-/g, "+").replace(/_/g, "/"); const r = atob(s); return Uint8Array.from(r, (c) => c.charCodeAt(0)); };
  async function post(path, body) {
    const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    let d = {}; try { d = await r.json(); } catch (e) {}
    if (!r.ok) throw new Error(d.error || "Couldn't reach the alerts service. Try again in a moment.");
    return d;
  }
  async function currentSub() { if (!supported) return null; const reg = await navigator.serviceWorker.ready; return reg.pushManager.getSubscription(); }
  async function subscribe(settings) {
    const reg = await navigator.serviceWorker.ready;
    let sub = await reg.pushManager.getSubscription();
    if (!sub) {
      const k = await fetch("/api/push/key").then((r) => { if (!r.ok) throw new Error("Alerts aren't available right now. Try again later."); return r.json(); });
      sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(k.key) });
    }
    const zones = zonesNow();
    await post("/api/push/subscribe", { subscription: sub.toJSON(), zones, minLevel: settings.minLevel, time: settings.time });
    set("rw.alerts", { on: true, minLevel: settings.minLevel, time: settings.time, zones: zones.join(","), synced: Date.now() });
    return sub;
  }

  function el(tag, attrs, ...kids) { const n = document.createElement(tag); for (const [k, v] of Object.entries(attrs || {})) { if (k === "class") n.className = v; else if (k.startsWith("on")) n[k] = v; else if (v != null && v !== false) n.setAttribute(k, v); } for (const c of kids.flat()) if (c != null) n.append(c); return n; }
  let dlg;
  function openAlerts() {
    if (!dlg) { dlg = el("dialog", { class: "al-dlg", "aria-labelledby": "alTitle" }); (document.getElementById("rw") || document.body).append(dlg); }
    const saved = get("rw.alerts") || {};
    const s = { minLevel: saved.minLevel || 4, time: saved.time || "18:00" };
    const status = el("p", { class: "al-status", role: "status", "aria-live": "polite" });
    const say = (t, cls) => { status.textContent = t; status.className = "al-status" + (cls ? " " + cls : ""); };
    const zones = zonesNow();
    const areas = el("p", { class: "al-areas" }, zones.length ? "For your areas: " + zones.map((z) => ZONE_NAMES[z]).join(", ") + ". " : "For all areas. ",
      el("button", { type: "button", onclick: () => { close(); const b = document.getElementById("areasBtn"); if (b) b.click(); } }, zones.length ? "Change areas" : "Pick your areas"));
    const levels = el("div", { class: "al-levels", role: "radiogroup", "aria-label": "Disruption level" },
      LEVEL_OPTS.map(([v, t]) => el("label", { "data-l": v }, el("input", { type: "radio", name: "alLevel", value: v, checked: v === s.minLevel ? "" : null, onchange: () => { s.minLevel = v; } }), el("i"), t)));
    const time = el("select", { class: "al-time", "aria-label": "When to send alerts", onchange: (e) => { s.time = e.target.value; } },
      TIME_OPTS.map(([g, ts]) => el("optgroup", { label: g }, ts.map((t) => el("option", { value: t, selected: t === s.time ? "" : null }, t + (g === "Evening before" ? " the evening before" : " on the day"))))));
    const actions = el("div", { class: "actions" });
    const close = () => { if (dlg.close) dlg.close(); else dlg.removeAttribute("open"); };
    const body = [el("h2", { id: "alTitle" }, "Disruption alerts"),
      el("p", { class: "al-intro" }, "Get a notification when something big is coming: road closures, stadium days, races and traffic surges. Only when it matters, no sign-up.")];

    if (!supported || (ios && !standalone)) {
      body.push(el("p", { class: "al-status" }, ios && !standalone
        ? "On iPhone and iPad, alerts work once Cape Road Watch is on your Home Screen. Add it, open it from the Home Screen, then turn alerts on here."
        : "This browser can't show notifications. Try Chrome, Edge, Firefox or Safari, or add the app to your home screen."));
      if (ios && !standalone) actions.append(el("button", { class: "btn btn-sign", type: "button", onclick: () => { close(); const l = document.getElementById("installLink"); if (l) { l.hidden = false; l.click(); } } }, "How to add it"));
      actions.append(el("button", { class: "btn btn-quiet", type: "button", onclick: close }, "Close"));
      dlg.replaceChildren(el("form", { class: "sheet", onsubmit: (e) => e.preventDefault() }, body, actions));
    } else {
      const on = !!saved.on && Notification.permission === "granted";
      const save = el("button", { class: "btn btn-sign", type: "button" }, on ? "Save" : "Turn on alerts");
      const test = el("button", { class: "btn btn-quiet", type: "button", hidden: on ? null : "" }, "Send a test");
      const off = el("button", { class: "btn btn-quiet", type: "button", hidden: on ? null : "" }, "Turn off");
      const busy = (b) => { [save, test, off].forEach((x) => { x.disabled = b; }); };
      save.onclick = async () => {
        busy(true); say("Turning on\u2026");
        try {
          if (Notification.permission === "denied") throw new Error("Notifications are blocked for this site. Allow them in your browser or phone settings, then try again.");
          if (Notification.permission !== "granted" && (await Notification.requestPermission()) !== "granted") throw new Error("Notifications weren't allowed, so alerts stay off.");
          const sub = await subscribe(s);
          const first = !on;
          save.textContent = "Save"; test.hidden = false; off.hidden = false;
          say("Alerts are on: " + LEVEL_OPTS.find((o) => o[0] === s.minLevel)[1].toLowerCase() + ", at " + s.time + (Number(s.time.slice(0, 2)) >= 12 ? " the evening before." : " on the day."), "on");
          if (first) post("/api/push/test", { endpoint: sub.endpoint }).catch(() => {});
          updateLink();
        } catch (err) { say(err.message || String(err), "err"); }
        busy(false);
      };
      test.onclick = async () => {
        busy(true);
        try { const sub = await currentSub(); if (!sub) throw new Error("Turn alerts on first."); await post("/api/push/test", { endpoint: sub.endpoint }); say("Test sent. It should arrive in a few seconds.", "on"); }
        catch (err) { say(err.message || String(err), "err"); }
        busy(false);
      };
      off.onclick = async () => {
        busy(true);
        try { const sub = await currentSub(); if (sub) { await post("/api/push/unsubscribe", { endpoint: sub.endpoint }).catch(() => {}); await sub.unsubscribe(); } set("rw.alerts", { on: false, minLevel: s.minLevel, time: s.time }); save.textContent = "Turn on alerts"; test.hidden = true; off.hidden = true; say("Alerts are off."); updateLink(); }
        catch (err) { say(err.message || String(err), "err"); }
        busy(false);
      };
      actions.append(save, test, off, el("button", { class: "btn btn-quiet", type: "button", onclick: close }, "Close"));
      if (on) say("Alerts are on.", "on");
      body.push(el("div", { class: "al-row" }, el("b", null, "Which disruptions"), levels), el("div", { class: "al-row" }, el("b", null, "When"), time), areas, status,
        el("p", { class: "al-note" }, "We keep only this device's notification address, your areas, level and time. You can turn alerts off here at any time."));
      dlg.replaceChildren(el("form", { class: "sheet", onsubmit: (e) => e.preventDefault() }, body, actions));
    }
    if (dlg.showModal) dlg.showModal(); else dlg.setAttribute("open", "");
  }
  function updateLink() { const a = document.getElementById("alertsLink"); if (a) a.textContent = (get("rw.alerts") || {}).on ? "Alerts on" : "Get alerts"; }
  function addLink() {
    const nav = document.querySelector("#foot .foot-links"); if (!nav || document.getElementById("alertsLink")) return;
    const b = el("button", { class: "log-link al-link", id: "alertsLink", type: "button", onclick: openAlerts }, "Get alerts");
    nav.prepend(b); updateLink();
  }
  addLink();
  // Offer alerts in the My areas dialog too
  const pref = document.getElementById("prefForm");
  if (pref && !document.getElementById("alPrefLink")) pref.append(el("p", { class: "al-note", id: "alPrefLink" }, "Want a heads-up before big disruptions in these areas? ", el("button", { type: "button", class: "log-link", style: "padding:0;text-decoration:underline", onclick: () => { const d = document.getElementById("prefDlg"); if (d && d.close) d.close(); openAlerts(); } }, "Get alerts")));
  // Keep the server in step: re-send when My areas change, when the browser renewed the subscription, or weekly.
  window.addEventListener("load", async () => {
    const a = get("rw.alerts"); if (!a || !a.on || !supported || Notification.permission !== "granted") return;
    try {
      const sub = await currentSub();
      if (!sub || a.zones !== zonesNow().join(",") || Date.now() - (a.synced || 0) > 7 * 86400e3) await subscribe(a);
    } catch (e) {}
  });
  window.rwOpenAlerts = openAlerts;
})();
</script>
"""

def head(font_css):
    robots = "index, follow" if INDEXABLE else "noindex"
    ld_json = json.dumps({
        "@context": "https://schema.org", "@type": "WebApplication", "name": "Cape Road Watch", "url": SITE_URL,
        "description": DESCRIPTION, "applicationCategory": "TravelApplication", "operatingSystem": "Any",
        "inLanguage": "en-ZA", "isAccessibleForFree": True,
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "ZAR"},
        "areaServed": {"@type": "City", "name": "Cape Town"},
        "image": SITE_URL + "share.png",
    }, ensure_ascii=False)
    return f'''<!doctype html>
<html lang="en-ZA">
<head>
<meta charset="utf-8">
<script>if (location.hostname.indexOf("www.") === 0) location.replace("https://caperoadwatch.co.za" + location.pathname + location.search + location.hash);</script>
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{TITLE}</title>
<meta name="description" content="{DESCRIPTION}">
<meta name="robots" content="{robots}">
<meta name="theme-color" content="#f4c300">
<link rel="canonical" href="{SITE_URL}">
<link rel="manifest" id="manifestLink" href="/manifest.webmanifest">
<link rel="icon" href="/icons/favicon.svg" type="image/svg+xml" media="(prefers-color-scheme: light)">
<link rel="icon" href="/icons/favicon-dark.svg" type="image/svg+xml" media="(prefers-color-scheme: dark)">
<link rel="icon" href="/icons/favicon-32.png" sizes="32x32" type="image/png">
<link rel="apple-touch-icon" id="appleIcon" href="/icons/apple-touch-icon.png">
<script>try {{ if (localStorage.getItem("rw.icon") === "dark") {{ document.getElementById("appleIcon").href = "/icons/apple-touch-icon-dark.png"; document.getElementById("manifestLink").href = "/manifest-dark.webmanifest"; }} }} catch (e) {{}}</script>
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Road Watch">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Cape Road Watch">
<meta property="og:title" content="{TITLE}">
<meta property="og:description" content="{DESCRIPTION}">
<meta property="og:url" content="{SITE_URL}">
<meta property="og:image" content="{SITE_URL}share.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:locale" content="en_ZA">
<meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">{ld_json}</script>
<link rel="preload" href="/fonts/overpass-latin-800-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/fonts/source-sans-3-latin-400-normal.woff2" as="font" type="font/woff2" crossorigin>
<style>
{font_css}
</style>
</head>
<body>
'''


def ics_text(t):
    return str(t).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\n").replace("\n", "\\n")


def ics_fold(line):
    """Fold a content line at 75 octets (RFC 5545)."""
    out, cur = [], b""
    for ch in line:
        c = ch.encode("utf-8")
        if len(cur) + len(c) > (75 if not out else 74):
            out.append(cur.decode("utf-8"))
            cur = b""
        cur += c
    out.append(cur.decode("utf-8"))
    return "\r\n ".join(out)


def parse_iso(value):
    if not value:
        return None
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=SAST)
    except ValueError:
        return None


def event_ics(eid, ev, stamp):
    """One calendar file per event: the road-impact window, the advice and closures, a reminder at 18:00 the evening before."""
    start = parse_iso(ev.get("disruptStart")) or parse_iso(ev.get("start"))
    if not start:
        return None
    s_ev = parse_iso(ev.get("start"))
    if s_ev and start > s_ev:
        start = s_ev
    end = parse_iso(ev.get("disruptEnd")) or parse_iso(ev.get("end"))
    e_ev = parse_iso(ev.get("end"))
    if end and e_ev and end < e_ev:
        end = e_ev
    if not end or end <= start:
        end = start + timedelta(hours=3)
    link = SITE_URL + "e/" + eid
    lines = []
    if ev.get("advice"):
        lines.append(ev["advice"])
    roads = ["- " + ", ".join(x for x in (c.get("road"), c.get("section")) if x) for c in ev.get("closures") or [] if c.get("road")]
    if roads:
        lines.append("Road closures:\n" + "\n".join(roads))
    if ev.get("dateNote"):
        lines.append("Times: " + ev["dateNote"])
    lines.append("Latest details: " + link)
    utc = lambda d: d.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    body = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Cape Road Watch//caperoadwatch.co.za//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
            "BEGIN:VEVENT", f"UID:{eid}@caperoadwatch.co.za", "DTSTAMP:" + utc(stamp)]
    if ev.get("allDay"):
        s_day = start.astimezone(SAST).date()
        e_day = end.astimezone(SAST).date() + timedelta(days=1)
        body += [f"DTSTART;VALUE=DATE:{s_day:%Y%m%d}", f"DTEND;VALUE=DATE:{e_day:%Y%m%d}"]
    else:
        body += ["DTSTART:" + utc(start), "DTEND:" + utc(end)]
    body += ["SUMMARY:" + ics_text(ev.get("title", "Cape Road Watch")),
             "DESCRIPTION:" + ics_text("\n\n".join(lines)),
             "URL:" + link]
    if ev.get("venue"):
        body.append("LOCATION:" + ics_text(ev["venue"]))
    if ev.get("lat") is not None and ev.get("lng") is not None:
        body.append(f"GEO:{float(ev['lat']):.5f};{float(ev['lng']):.5f}")
    remind = datetime.combine(start.astimezone(SAST).date() - timedelta(days=1), datetime.min.time(), SAST).replace(hour=18)
    body += ["BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:" + ics_text("Tomorrow: " + ev.get("title", "road disruption") + ". Check Cape Road Watch for closures."),
             "TRIGGER;VALUE=DATE-TIME:" + utc(remind), "END:VALARM", "END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(ics_fold(l) for l in body) + "\r\n"


LEVEL_NAMES = ["Clear", "Minor", "Low", "Medium", "High", "Extreme"]


def static_list(days_ahead=14):
    """Plain HTML list of the next two weeks' events, for search engines and for the moment before the app loads.
    The app removes it once its own view is drawn. Built from events.json on every deploy (so every morning)."""
    try:
        with open(os.path.join(ROOT, "events.json"), encoding="utf-8") as f:
            items = json.load(f).get("events", [])
    except (OSError, ValueError):
        return ""
    now = datetime.now(SAST)
    until = now + timedelta(days=days_ahead)
    rows = []
    for item in items:
        ev = item.get("data") or {}
        s, e = parse_iso(ev.get("start")), parse_iso(ev.get("end"))
        if not s or ev.get("status") == "cancelled" or int(ev.get("impact") or 0) < 2:
            continue
        e = e or s
        if e < now or s > until or (e - s).days > 7:
            continue
        rows.append((s, e, item.get("id"), ev))
    rows.sort(key=lambda r: r[0])
    if not rows:
        return ""
    esc = html.escape
    lis = []
    for s, e, eid, ev in rows[:60]:
        sl = s.astimezone(SAST)
        when = f"{sl:%a} {sl.day} {sl:%b}" + ("" if ev.get("allDay") else f", {sl:%H:%M}")
        if e.astimezone(SAST).date() != sl.date() and (ev.get("allDay") or (e - s) >= timedelta(days=1)):
            el = e.astimezone(SAST)
            when += f" to {el:%a} {el.day} {el:%b}"
        place = (ev.get("venue") or "").split(",")[0].strip()
        roads = []
        for c in ev.get("closures") or []:
            r = (c.get("road") or "").strip()
            if r and r not in roads:
                roads.append(r)
        title = esc(ev.get('title', ''))
        if eid and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,120}", str(eid)):
            title = f'<a href="/e/{eid}">{title}</a>'
        line = f"<li><b>{esc(when)}</b>: {title}" + (f", {esc(place)}" if place and place.lower() not in ev.get("title", "").lower() else "")
        line += f". {LEVEL_NAMES[int(ev.get('impact') or 0)]} disruption" + (" (expected traffic surge)." if ev.get("category") == "surge" else ".")
        if roads:
            line += " Roads affected: " + esc(", ".join(roads[:8])) + ("." if len(roads) <= 8 else f" and {len(roads) - 8} more.")
        lis.append(line + "</li>")
    return ('<section class="static-list" id="staticList" aria-label="Coming up">\n'
            '<h2>Coming up in Cape Town: events, road closures and traffic</h2>\n<ul>\n' + "\n".join(lis) + '\n</ul>\n</section>\n')


def main(out_dir="site"):
    out = os.path.join(ROOT, out_dir) if not os.path.isabs(out_dir) else out_dir
    if os.path.exists(out):
        shutil.rmtree(out)
    os.makedirs(out)

    src = open(os.path.join(ROOT, "app", "claude-version.html"), encoding="utf-8").read()
    for link in GOOGLE_FONT_LINKS:
        src = bp.rep(src, link, "")
    body = bp.build(src, SITE_LOADER)
    body = bp.rep(body, '$("lastRun").textContent = "Events updated " + (d ? fStamp.format(d) : "recently");',
                  '$("lastRun").textContent = "Events updated " + (d ? fStamp.format(d) : "recently") + (window.__rwOffline ? " · offline, showing saved events" : "");')

    body = bp.rep(body, '<div class="wrap"><footer id="foot">', '<div class="wrap">' + static_list() + '</div>\n<div class="wrap"><footer id="foot">')

    font_css = "\n".join(
        f'@font-face {{ font-family: "{fam}"; font-style: normal; font-weight: {w}; font-display: swap; src: url(/fonts/{f}) format("woff2"); }}'
        for fam, w, f in FONTS)
    page = head(font_css) + body + "\n<style>" + GLASS_CSS + "</style>\n" + APP_SCRIPT + ALERTS_SCRIPT + "</body>\n</html>\n"
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)

    # Static files: fonts, icons, manifest, headers, robots, share image
    for name in os.listdir(PWA):
        p = os.path.join(PWA, name)
        if name == "sw.js":
            continue
        if os.path.isdir(p):
            shutil.copytree(p, os.path.join(out, name))
        else:
            shutil.copy2(p, os.path.join(out, name))

    # Data
    for name in ("events.json", "films.json"):
        p = os.path.join(ROOT, name)
        if os.path.exists(p):
            shutil.copy2(p, os.path.join(out, name))

    # About and privacy page
    shutil.copy2(os.path.join(ROOT, "app", "about.html"), os.path.join(out, "about.html"))

    # Calendar files, one per event
    cal_dir = os.path.join(out, "cal")
    os.makedirs(cal_dir)
    stamp = datetime.now(timezone.utc).replace(microsecond=0)
    n_cal = 0
    try:
        with open(os.path.join(ROOT, "events.json"), encoding="utf-8") as f:
            for item in json.load(f).get("events", []):
                eid = str(item.get("id", ""))
                if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,120}", eid):
                    continue
                text = event_ics(eid, item.get("data") or {}, stamp)
                if text:
                    with open(os.path.join(cal_dir, eid + ".ics"), "w", encoding="utf-8", newline="") as g:
                        g.write(text)
                    n_cal += 1
    except (OSError, ValueError) as err:
        print("Calendar files skipped:", err)

    # One page per event, at /e/<id> (events drop out of events.json 14 days after they end)
    e_dir = os.path.join(out, "e")
    os.makedirs(e_dir)
    page_urls = []
    try:
        with open(os.path.join(ROOT, "events.json"), encoding="utf-8") as f:
            items = [(str(i.get("id", "")), i.get("data") or {}) for i in json.load(f).get("events", [])]
        items = [(i, d) for i, d in items if re.fullmatch(r"[a-z0-9][a-z0-9-]{0,120}", i) and d.get("title")]
        now_sast = datetime.now(event_pages.SAST)
        for eid, ev in items:
            with open(os.path.join(e_dir, eid + ".html"), "w", encoding="utf-8") as g:
                g.write(event_pages.event_page(eid, ev, items, now_sast, font_css))
            _, _, _, de = event_pages.times(ev)
            if not de or de >= now_sast:
                upd = event_pages.parse(ev.get("updatedAt"))
                page_urls.append((SITE_URL + "e/" + eid, upd.date().isoformat() if upd else None))
    except (OSError, ValueError) as err:
        print("Event pages skipped:", err)
    # Small feed for the alert sender (worker/index.js): Medium and up, starting within the next 4 days
    feed = []
    now_ms = datetime.now(timezone.utc).timestamp() * 1000
    for eid, ev in items:
        lvl = int(ev.get("impact") or 0)
        s_, e_, ds_, de_ = event_pages.times(ev)
        if lvl < 3 or not ds_ or not de_ or (de_ - ds_) > timedelta(days=7):
            continue
        ds_ms = ds_.timestamp() * 1000
        if not (now_ms - 86400e3 <= ds_ms <= now_ms + 4 * 86400e3):
            continue
        froms = [event_pages.parse(c.get("from")) for c in ev.get("closures") or [] if c.get("road")]
        froms = [x for x in froms if x]
        feed.append({"id": eid, "title": ev.get("title", ""), "zone": ev.get("zone", ""), "impact": lvl,
                     "venue": (ev.get("venue") or "").split(",")[0].strip(), "ds": int(ds_ms), "s": int((s_ or ds_).timestamp() * 1000),
                     "allDay": bool(ev.get("allDay")), "roadsFrom": int(min(froms).timestamp() * 1000) if froms else None})
    with open(os.path.join(out, "alert-feed.json"), "w", encoding="utf-8") as f:
        json.dump({"generatedAt": datetime.now(timezone.utc).isoformat(), "events": feed}, f, ensure_ascii=False, separators=(",", ":"))

    # llms.txt: a plain-text guide for AI assistants and search tools (https://llmstxt.org), rebuilt with the data
    up = []
    for eid, ev in items:
        s_, e_, ds_, de_ = event_pages.times(ev)
        lvl = int(ev.get("impact") or 0)
        if not s_ or lvl < 3 or not de_ or de_ < now_sast or ds_ > now_sast + timedelta(days=30):
            continue
        up.append((ds_, eid, ev, lvl, s_))
    up.sort(key=lambda r: r[0])
    lv_names = ["Clear", "Minor", "Low", "Medium", "High", "Extreme"]
    lines = [f"- [{ev.get('title','')}]({SITE_URL}e/{eid}): " + (f"ongoing since {event_pages.d_short(s_)}" if s_ < now_sast - timedelta(days=1) else f"{event_pages.d_short(s_)} {s_.year}") + ", "
             f"{(ev.get('venue') or event_pages.ZONES.get(ev.get('zone'), 'Cape Town')).split(',')[0]}, {lv_names[lvl]} disruption"
             for _, eid, ev, lvl, s_ in up[:40]]
    llms = f"""# Cape Road Watch

> Free, independent guide to road closures, traffic and crowds from events in Cape Town, South Africa, and up to about 80 km around it (Stellenbosch, Paarl, Somerset West, the West Coast). Checked every morning from public sources: City of Cape Town road-closure notices, venues, ticket sellers, race and festival organisers, news reports, traffic authorities and the City's film permit system.

Each event has its own page with the date and times in South African time (UTC+2), the area, a disruption level, the roads closed and when, advice for drivers, getting there, and sources. Closures marked as official come from the City's published lists; otherwise the page says they are the roads usually closed for that kind of event. Information can change at short notice; on the day, road signs, traffic officers and official announcements take priority. Cape Road Watch is not run by or linked to the City of Cape Town or any venue.

Disruption levels: Minor (small events, short roadworks), Low (busier roads near a venue), Medium (closures around a venue or peak-hour congestion, holiday traffic peaks), High (big crowds and several closures), Extreme (route closures across large parts of the city, such as the Cape Town Cycle Tour).

## Main pages

- [Cape Road Watch app]({SITE_URL}): calendar, map and list of upcoming events and closures
- [About and privacy]({SITE_URL}about): how it works, sources, disruption levels
- [Sitemap]({SITE_URL}sitemap.xml): every upcoming event page

## Data

- [events.json]({SITE_URL}events.json): all upcoming events as JSON, updated every morning (fields include title, start, end, disruptStart, disruptEnd, venue, zone, impact 1-5, status, closures with road, section, from, to and kind, advice, sources)
- [films.json]({SITE_URL}films.json): City Centre film shoot bookings by day

## Coming up in the next 30 days (Medium and up)

""" + ("\n".join(lines) if lines else "- Nothing Medium or above in the next 30 days.") + f"""

## Contact

- hello@caperoadwatch.co.za for corrections and missing closures

Generated {now_sast:%Y-%m-%d %H:%M} (UTC+2).
"""
    with open(os.path.join(out, "llms.txt"), "w", encoding="utf-8") as f:
        f.write(llms)

    with open(os.path.join(out, "event-page.css"), "w", encoding="utf-8") as f:
        f.write(event_pages.stylesheet(font_css))
    with open(os.path.join(out, "404.html"), "w", encoding="utf-8") as f:
        f.write(event_pages.NOT_FOUND)

    # Sitemap, dated by the latest event data
    lastmod = None
    try:
        with open(os.path.join(ROOT, "events.json"), encoding="utf-8") as f:
            lastmod = (json.load(f).get("generatedAt") or "")[:10] or None
    except (OSError, ValueError):
        pass
    with open(os.path.join(out, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                f'  <url><loc>{SITE_URL}</loc>' + (f'<lastmod>{lastmod}</lastmod>' if lastmod else '') + '<changefreq>daily</changefreq></url>\n'
                f'  <url><loc>{SITE_URL}about</loc><changefreq>monthly</changefreq></url>\n'
                + "".join(f'  <url><loc>{u}</loc>' + (f'<lastmod>{d}</lastmod>' if d else '') + '<changefreq>daily</changefreq></url>\n' for u, d in page_urls)
                + '</urlset>\n')

    # Service worker: a new version whenever the app files change, so phones pick up updates
    shell = ["/", "/manifest.webmanifest", "/icons/icon-192.png", "/icons/apple-touch-icon.png", "/icons/favicon.svg"] + \
            ["/fonts/" + f for _, _, f in FONTS]
    h = hashlib.sha256(page.encode("utf-8"))
    for f in sorted(os.listdir(os.path.join(PWA, "icons"))) + [x[2] for x in FONTS]:
        h.update(f.encode())
    sw = open(os.path.join(PWA, "sw.js"), encoding="utf-8").read()
    sw = sw.replace("__VERSION__", h.hexdigest()[:12]).replace("__SHELL_FILES__", json.dumps(shell))
    with open(os.path.join(out, "sw.js"), "w", encoding="utf-8") as f:
        f.write(sw)

    total = sum(os.path.getsize(os.path.join(dp, fn)) for dp, _, fns in os.walk(out) for fn in fns)
    print(f"Built {out}: index.html {len(page):,} characters, {n_cal} calendar files, {len(os.listdir(e_dir))} event pages, {total / 1024:.0f} KB in total")


if __name__ == "__main__":
    main(*(sys.argv[1:2] or ["site"]))
