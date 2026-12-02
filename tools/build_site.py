#!/usr/bin/env python3
"""Build the caperoadwatch.co.za site (an installable web app) into site/.

Cloudflare Pages runs this on every push to main:
  Build command:     python3 tools/build_site.py
  Output directory:  site

The site is the same app as the Obi page (built from app/claude-version.html), plus:
- a full HTML page with its own title, link preview, icons and manifest, so phones can install it,
- the Liquid Glass look (frosted header and floating tab bar),
- self-hosted fonts (no Google requests), security headers (pwa/_headers),
- a service worker so it opens offline with the last events it loaded,
- the event and film data served from the same address (copied from events.json and films.json).

Usage: python3 tools/build_site.py [OUTPUT_DIR]   (default: site)
"""
import hashlib
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_public as bp  # noqa: E402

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
  #rw #catSeg, #rw #rangeSeg { flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; margin-inline: -16px; padding-inline: 16px; }
  #rw #catSeg::-webkit-scrollbar, #rw #rangeSeg::-webkit-scrollbar { display: none; }
  #rw .seg button { flex: none; min-height: 40px; padding: 6px 14px; }
}
#rw .install-tip { display: flex; gap: 10px 14px; align-items: center; flex-wrap: wrap; background: var(--surface); border: 1px solid var(--line); padding: 12px 14px; }
#rw .install-tip img { width: 40px; height: 40px; border-radius: 10px; flex: none; }
#rw .install-tip p { margin: 0; flex: 1 1 200px; min-width: 0; font-size: 0.92rem; }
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
// Install prompts. Phones get a one-time card; "Install the app" at the bottom brings it back.
const STANDALONE = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
const UA = navigator.userAgent;
const IOS = /iphone|ipad|ipod/i.test(UA) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
// Built-in browsers of other apps (Facebook, Instagram, WhatsApp, TikTok and similar) can't add to the home screen.
const IN_APP = /FBAN|FBAV|FB_IAB|FBIOS|Instagram|WhatsApp|Messenger|LinkedInApp|Snapchat|TikTok|musical_ly|Line\\/|MicroMessenger|; wv\\)/i.test(UA);
const PHONE = matchMedia("(max-width: 820px) and (pointer: coarse)").matches;
let deferredPrompt = null;
function installText() {
  if (IN_APP) return IOS
    ? "To add Cape Road Watch to your home screen, open this page in Safari first: use this app's menu (often \\u2022\\u2022\\u2022), then \\u201cOpen in Safari\\u201d or \\u201cOpen in browser\\u201d."
    : "To add Cape Road Watch to your home screen, open this page in Chrome first: use this app's menu (\\u22ee), then \\u201cOpen in Chrome\\u201d or \\u201cOpen in browser\\u201d.";
  if (IOS) return "Add Cape Road Watch to your home screen: tap the Share button, then \\u201cAdd to Home Screen\\u201d.";
  if (deferredPrompt) return "Add Cape Road Watch to your home screen for quick access, even with no signal.";
  return "Add Cape Road Watch to your home screen: open your browser's menu (\\u22ee), then \\u201cAdd to Home screen\\u201d or \\u201cInstall app\\u201d.";
}
function tipDone() { try { localStorage.setItem("rw.installTip", "done"); } catch (e) {} }
async function runPrompt() {
  const e = deferredPrompt; if (!e) return;
  deferredPrompt = null;
  e.prompt(); try { await e.userChoice; } catch (err) {}
}
function showTip(scroll) {
  const old = document.querySelector(".install-tip"); if (old) old.remove();
  const el = document.createElement("section");
  el.className = "install-tip"; el.setAttribute("aria-label", "Add to home screen");
  const img = document.createElement("img"); img.src = ICONS[iconChoice()].img; img.alt = "";
  const p = document.createElement("p"); p.textContent = installText();
  el.append(img, p, iconPicker());
  if (deferredPrompt && !IN_APP) {
    const b = document.createElement("button"); b.type = "button"; b.className = "btn btn-sign"; b.textContent = "Install";
    b.onclick = async () => { await runPrompt(); tipDone(); el.remove(); };
    el.append(b);
  }
  const x = document.createElement("button"); x.type = "button"; x.className = "btn btn-quiet"; x.textContent = "Not now";
  x.onclick = () => { tipDone(); el.remove(); }; el.append(x);
  const main = document.querySelector("#rw main, #rw .rw-main"); if (!main) return;
  main.prepend(el);
  if (scroll) el.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
}
function addPicker() {
  if (STANDALONE || document.querySelector(".icon-pick-wrap")) return;
  const foot = document.getElementById("foot"); if (!foot || !foot.parentNode) return;
  const wrap = document.createElement("div"); wrap.className = "wrap icon-pick-wrap";
  const inst = document.createElement("button"); inst.type = "button"; inst.className = "btn btn-quiet install-link"; inst.id = "installLink";
  inst.textContent = "Install the app"; inst.hidden = !PHONE;
  inst.onclick = () => { if (deferredPrompt && !IN_APP) runPrompt(); else showTip(true); };
  wrap.append(inst, iconPicker());
  foot.parentNode.after(wrap);
}
addPicker();
(() => {
  if ("serviceWorker" in navigator) window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
  if (STANDALONE) return;
  let done = false; try { done = localStorage.getItem("rw.installTip") === "done"; } catch (e) {}
  const auto = PHONE && !done;
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault(); deferredPrompt = e;
    const link = document.getElementById("installLink"); if (link) link.hidden = false;
    if (auto && !IN_APP) showTip(false);
  });
  window.addEventListener("appinstalled", () => {
    tipDone(); deferredPrompt = null;
    document.querySelectorAll(".install-tip, #installLink").forEach((n) => n.remove());
  });
  if (auto && (IOS || IN_APP)) showTip(false);
})();
</script>
'''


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


def main(out_dir="site"):
    out = os.path.join(ROOT, out_dir) if not os.path.isabs(out_dir) else out_dir
    if os.path.exists(out):
        shutil.rmtree(out)
    os.makedirs(out)

    src = open(os.path.join(ROOT, "app", "claude-version.html"), encoding="utf-8").read()
    for link in GOOGLE_FONT_LINKS:
        src = bp.rep(src, link, "")
    body = bp.build(src, SITE_LOADER)
    body = bp.rep(body, '$("lastRun").textContent = "Sources checked " + (d ? fStamp.format(d) : "recently");',
                  '$("lastRun").textContent = "Sources checked " + (d ? fStamp.format(d) : "recently") + (window.__rwOffline ? " · offline, showing saved events" : "");')

    font_css = "\n".join(
        f'@font-face {{ font-family: "{fam}"; font-style: normal; font-weight: {w}; font-display: swap; src: url(/fonts/{f}) format("woff2"); }}'
        for fam, w, f in FONTS)
    page = head(font_css) + body + "\n<style>" + GLASS_CSS + "</style>\n" + APP_SCRIPT + "</body>\n</html>\n"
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

    # Sitemap (one page), dated by the latest event data
    lastmod = None
    try:
        with open(os.path.join(ROOT, "events.json"), encoding="utf-8") as f:
            lastmod = (json.load(f).get("generatedAt") or "")[:10] or None
    except (OSError, ValueError):
        pass
    with open(os.path.join(out, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                f'  <url><loc>{SITE_URL}</loc>' + (f'<lastmod>{lastmod}</lastmod>' if lastmod else '') + '<changefreq>daily</changefreq></url>\n</urlset>\n')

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
    print(f"Built {out}: index.html {len(page):,} characters, {total / 1024:.0f} KB in total")


if __name__ == "__main__":
    main(*(sys.argv[1:2] or ["site"]))
