"""One web page per event, at caperoadwatch.co.za/e/<event id>.

Built by build_site.py on every deploy from events.json, so there is nothing to maintain:
new events get a page the next morning, corrections show up the same way, and events drop out
14 days after they end (export_events.py leaves them out of events.json).

Each page is plain HTML that Google can read, with a link preview for WhatsApp and the like,
the road closures and advice, buttons for tickets / calendar / directions / share, and the other
events on the same day.
"""
import html
import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlencode

SAST = timezone(timedelta(hours=2))
SITE_URL = "https://caperoadwatch.co.za/"
SUPPORT_EMAIL = "hello@caperoadwatch.co.za"

LEVELS = ["Clear", "Minor", "Low", "Medium", "High", "Extreme"]
CATS = {
    "sport": "Sport", "stadium": "Sport", "concert": "Concert or show", "venue": "Event", "race": "Race or ride",
    "festival": "Festival", "government": "Government", "conference": "Conference", "outoftown": "Out of town",
    "filming": "Filming", "surge": "Traffic surge", "protest": "Protest", "strike": "Strike", "roadworks": "Roadworks",
}
ZONES = {
    "cbd": "City Centre & Foreshore", "greenpoint": "Green Point & Waterfront", "atlantic": "Atlantic Seaboard",
    "southern": "Southern Suburbs", "northern": "Northern Suburbs", "flats": "Cape Flats & N2", "farsouth": "Far South",
    "westcoast": "Blouberg & West Coast", "helderberg": "Helderberg", "winelands": "Winelands", "regional": "Routes into town", "citywide": "All of Cape Town",
}
# Real events get schema.org Event markup; roadworks, traffic surges, protests and strikes don't.
EVENT_SCHEMA_CATS = {"sport", "stadium", "concert", "venue", "race", "festival", "conference", "government", "outoftown"}
TICKET_HOSTS = re.compile(r"(^|\.)(quicket|webtickets|ticketmaster|howler|computicket|tixsa|ticketpros?|plankton|itickets|tickethub|ticketsa|yesplay|seatgeek)\.", re.I)

WD = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
WD_LONG = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MON_LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]

esc = lambda s: html.escape(str(s or ""), quote=True)


def parse(value):
    if not value:
        return None
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=SAST)).astimezone(SAST)
    except ValueError:
        return None


def d_long(d):
    return f"{WD_LONG[d.weekday()]} {d.day} {MON_LONG[d.month - 1]} {d.year}"


def d_short(d):
    return f"{WD[d.weekday()]} {d.day} {MON[d.month - 1]}"


def hm(d):
    return f"{d:%H:%M}"


def safe_url(u):
    u = str(u or "").strip()
    return u if re.match(r"^https?://[^\s\"'<>]+$", u) else ""


def link_kind(ev):
    url = safe_url(ev.get("eventUrl"))
    if not url:
        return None, None
    kind = ev.get("eventUrlKind")
    if kind not in ("tickets", "website"):
        host = re.sub(r"^https?://", "", url).split("/")[0]
        kind = "tickets" if TICKET_HOSTS.search(host + ".") or "/tickets" in url.lower() else "website"
    return url, kind


def times(ev):
    """Start/end of the event and of the road impact, in SAST."""
    s, e = parse(ev.get("start")), parse(ev.get("end"))
    if s and not e:
        e = s + (timedelta(hours=23, minutes=59) if ev.get("allDay") else timedelta(hours=3))
    ds, de = parse(ev.get("disruptStart")) or s, parse(ev.get("disruptEnd")) or e
    if ds and s and ds > s:
        ds = s
    if de and e and de < e:
        de = e
    return s, e, ds, de


def when_line(ev, s, e):
    if not s:
        return "Date to be confirmed"
    multi = e and e.date() != s.date() and (ev.get("allDay") or e - s >= timedelta(hours=24))
    if multi:
        if e.year == s.year and e.month == s.month:
            return f"{WD_LONG[s.weekday()]} {s.day} to {WD_LONG[e.weekday()]} {e.day} {MON_LONG[e.month - 1]} {e.year}"
        return f"{d_long(s)} to {d_long(e)}"
    return d_long(s)


def time_line(ev, s, e):
    if not s or ev.get("allDay"):
        return "All day"
    out = hm(s)
    if e and e.date() == s.date() and e > s:
        out += " to " + hm(e)
    return out


def closure_window(ev, ds, de):
    cl = [c for c in ev.get("closures") or [] if c.get("road")]
    fs = [parse(c.get("from")) for c in cl]
    ts = [parse(c.get("to")) for c in cl]
    fs, ts = [x for x in fs if x], [x for x in ts if x]
    a, b = (min(fs), max(ts)) if fs and ts else (ds, de)
    if not a or not b or ev.get("allDay") and not (fs and ts):
        return None
    if a.date() == b.date() or (b - a <= timedelta(days=1) and hm(b) == "00:00"):
        return f"{hm(a)} to {hm(b)}"
    return f"{d_short(a)} {hm(a)} to {d_short(b)} {hm(b)}"


def google_cal(ev, title, ds, de, url):
    if not ds:
        return None
    if ev.get("allDay"):
        dates = f"{ds:%Y%m%d}/{(de + timedelta(days=1)):%Y%m%d}"
    else:
        u = lambda d: d.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        dates = u(ds) + "/" + u(de or ds + timedelta(hours=3))
    q = {"action": "TEMPLATE", "text": title, "dates": dates, "ctz": "Africa/Johannesburg",
         "details": (ev.get("advice") or "") + "\n\nLatest: " + url,
         "location": ev.get("venue") or ZONES.get(ev.get("zone"), "Cape Town")}
    return "https://calendar.google.com/calendar/render?" + urlencode(q, quote_via=quote)


CAR = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 11l1.6-4.2A2 2 0 0 1 8.5 5.5h7a2 2 0 0 1 1.9 1.3L19 11" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><rect x="3" y="10.5" width="18" height="6.5" rx="2" fill="currentColor"/><circle cx="7.5" cy="13.8" r="1.3" fill="var(--surface)"/><circle cx="16.5" cy="13.8" r="1.3" fill="var(--surface)"/><rect x="5" y="16.5" width="3" height="2.5" rx="1" fill="currentColor"/><rect x="16" y="16.5" width="3" height="2.5" rx="1" fill="currentColor"/></svg>'
ARROW = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 17 17 7M9 7h8v8" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>'

CSS = r'''
:root { color-scheme: light dark; --bg: #eceff2; --surface: #fff; --surface-2: #f5f7f9; --fg: #15191e; --muted: #5a6470; --line: #d3d8de; --sign: #f4c300; --ink: #111;
  --lv0: #3d8fd6; --lv0-bg: #e3eff9; --lv0-ink: #22659f; --lv1: #2e9b55; --lv1-bg: #e0f2e6; --lv1-ink: #1f7a40; --lv2: #e3b505; --lv2-bg: #fbf2c8; --lv2-ink: #7d6200;
  --lv3: #ef7a1f; --lv3-bg: #fde4cf; --lv3-ink: #b05310; --lv4: #d9302a; --lv4-bg: #fadad7; --lv4-ink: #b0211b; --lv5: #8a46c9; --lv5-bg: #ede1f8; --lv5-ink: #6c2fa6;
  --link: #0a58a8; --danger: #bf2a1c; }
@media (prefers-color-scheme: dark) { :root { --bg: #111418; --surface: #1a1e23; --surface-2: #20252b; --fg: #e8ebee; --muted: #9ba5af; --line: #2d343c; --link: #7db8ff; --danger: #f2594c;
  --lv0: #5aa7e6; --lv0-bg: #13263a; --lv0-ink: #8cc3f0; --lv1: #4cc277; --lv1-bg: #132d1d; --lv1-ink: #86dca4; --lv2: #f0c93a; --lv2-bg: #322a0b; --lv2-ink: #f3d977;
  --lv3: #ff8d3a; --lv3-bg: #3a230f; --lv3-ink: #ffb27a; --lv4: #ff5247; --lv4-bg: #3e1614; --lv4-ink: #ff8b83; --lv5: #b583f0; --lv5-bg: #2a1940; --lv5-ink: #d0b2f7; } }
[data-l="0"] { --c: var(--lv0); --cbg: var(--lv0-bg); --cink: var(--lv0-ink); } [data-l="1"] { --c: var(--lv1); --cbg: var(--lv1-bg); --cink: var(--lv1-ink); }
[data-l="2"] { --c: var(--lv2); --cbg: var(--lv2-bg); --cink: var(--lv2-ink); } [data-l="3"] { --c: var(--lv3); --cbg: var(--lv3-bg); --cink: var(--lv3-ink); }
[data-l="4"] { --c: var(--lv4); --cbg: var(--lv4-bg); --cink: var(--lv4-ink); } [data-l="5"] { --c: var(--lv5); --cbg: var(--lv5-bg); --cink: var(--lv5-ink); }
* { box-sizing: border-box; min-width: 0; }
html, body { margin: 0; }
body { background: var(--bg); color: var(--fg); font: 17px/1.5 "Source Sans 3", "Segoe UI", system-ui, -apple-system, sans-serif; overflow-x: clip; -webkit-font-smoothing: antialiased; }
a { color: var(--link); text-underline-offset: 2px; }
.pad { padding-left: max(16px, 4vw, env(safe-area-inset-left, 0px)); padding-right: max(16px, 4vw, env(safe-area-inset-right, 0px)); }
.band { background: var(--sign); color: var(--ink); border-bottom: 3px solid var(--ink); padding-top: calc(env(safe-area-inset-top, 0px) + 12px); padding-bottom: 12px; }
.band .in { max-width: 720px; margin: 0 auto; display: flex; align-items: center; gap: 10px; }
.band .logo img { width: 34px; height: 34px; border-radius: 9px; display: block; }
.band .name { font: 800 clamp(16px, 4.6vw, 20px)/1 Overpass, "Arial Narrow", sans-serif; text-transform: uppercase; letter-spacing: 0.01em; color: inherit; text-decoration: none; white-space: nowrap; }
.band .open { margin-left: auto; flex: none; font: 600 15px/1 "Source Sans 3", sans-serif; color: var(--sign); background: var(--ink); border-radius: 999px; padding: 0 16px; min-height: 40px; display: inline-flex; align-items: center; text-decoration: none; }
main { max-width: 720px; margin: 0 auto; padding-top: 18px; padding-bottom: 48px; display: grid; gap: 14px; }
.crumb { font-size: 0.9rem; color: var(--muted); }
.crumb a { color: inherit; }
.hero { position: relative; background: var(--surface); border: 1px solid var(--line); border-radius: 20px; padding: 22px 20px 20px 26px; overflow: hidden; }
.hero::before { content: ""; position: absolute; inset: 0 auto 0 0; width: 8px; background: var(--c); }
.kicker { display: flex; flex-wrap: wrap; gap: 6px 10px; align-items: center; font: 600 13px/1.2 Overpass, sans-serif; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); }
.kicker .dot { width: 4px; height: 4px; border-radius: 50%; background: currentColor; }
.kicker .ic { width: 18px; height: 18px; color: var(--fg); display: inline-block; vertical-align: -4px; margin-right: 4px; }
.kicker .ic svg { width: 100%; height: 100%; display: block; }
h1 { font: 800 clamp(30px, 7.4vw, 46px)/1.04 Overpass, "Arial Narrow", sans-serif; letter-spacing: -0.02em; margin: 10px 0 16px; text-wrap: balance; }
.when { display: flex; gap: 14px; align-items: center; }
.tile { flex: none; width: 64px; border-radius: 14px; overflow: hidden; text-align: center; border: 1.5px solid var(--fg); background: var(--surface); }
.tile span { display: block; font: 800 12px/1 Overpass, sans-serif; letter-spacing: 0.08em; text-transform: uppercase; padding: 5px 0 4px; background: var(--fg); color: var(--surface); }
.tile b { display: block; font: 800 28px/1 Overpass, sans-serif; padding: 7px 0 6px; }
.when .txt { display: grid; gap: 2px; }
.when .txt b { font: 800 clamp(17px, 4.4vw, 20px)/1.2 Overpass, sans-serif; }
.when .txt span { color: var(--muted); }
.meter { margin-top: 18px; display: flex; flex-wrap: wrap; gap: 10px 14px; align-items: center; }
.sev { display: inline-flex; align-items: center; gap: 8px; font-weight: 600; color: var(--cink); background: var(--cbg); border-radius: 999px; padding: 6px 14px 6px 10px; }
.bars { display: inline-flex; gap: 3px; }
.bars i { width: 14px; height: 10px; border-radius: 3px; background: var(--line); }
.bars i.on { background: var(--c); }
.chip { font-size: 0.9rem; font-weight: 600; border-radius: 999px; padding: 4px 12px; border: 1px solid var(--line); color: var(--muted); }
.chip.warn { border-color: transparent; background: var(--lv2-bg); color: var(--lv2-ink); }
.chip.bad { border-color: transparent; background: var(--lv4-bg); color: var(--lv4-ink); }
.chip.now { border-color: transparent; background: var(--fg); color: var(--surface); }
.notice { border-radius: 14px; padding: 12px 16px; font-weight: 600; background: var(--surface-2); border: 1px solid var(--line); }
.notice.bad { background: var(--lv4-bg); color: var(--lv4-ink); border-color: transparent; }
.acts { display: flex; flex-wrap: wrap; gap: 8px; }
.btn { display: inline-flex; align-items: center; gap: 8px; min-height: 46px; padding: 0 18px; border-radius: 999px; border: 1.5px solid var(--fg); background: var(--surface); color: var(--fg); font: 600 16px/1 "Source Sans 3", sans-serif; text-decoration: none; cursor: pointer; }
.btn svg { width: 18px; height: 18px; }
.btn.main { background: var(--sign); color: var(--ink); border-color: var(--ink); }
details.cal { position: relative; }
details.cal summary { list-style: none; }
details.cal summary::-webkit-details-marker { display: none; }
details.cal[open] summary { background: var(--surface-2); }
.cal-menu { position: absolute; z-index: 2; top: calc(100% + 6px); left: 0; display: grid; gap: 6px; background: var(--surface); border: 1px solid var(--line); border-radius: 14px; padding: 8px; box-shadow: 0 12px 30px rgba(0,0,0,.18); min-width: 220px; }
.cal-menu a { display: block; padding: 10px 12px; border-radius: 10px; color: var(--fg); text-decoration: none; font-weight: 600; }
.cal-menu a:hover { background: var(--surface-2); }
.card { background: var(--surface); border: 1px solid var(--line); border-radius: 20px; padding: 18px 20px; }
h2 { font: 800 13px/1.2 Overpass, sans-serif; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); margin: 0 0 10px; }
.advice { font-size: 1.15rem; line-height: 1.45; margin: 0; }
.window { margin-top: 14px; display: flex; gap: 10px; align-items: baseline; flex-wrap: wrap; padding-top: 14px; border-top: 1px dashed var(--line); }
.window b { font: 600 18px/1 "Overpass Mono", ui-monospace, monospace; }
.window span { color: var(--muted); }
.note { color: var(--muted); font-size: 0.95rem; margin: -2px 0 12px; }
.roads { list-style: none; margin: 0; padding: 0; display: grid; gap: 8px; }
.roads li { display: grid; grid-template-columns: auto 1fr auto; gap: 4px 12px; align-items: center; padding: 10px 12px; border-radius: 12px; background: var(--surface-2); }
.roads .k { font: 800 11px/1 Overpass, sans-serif; letter-spacing: 0.06em; text-transform: uppercase; padding: 5px 7px 4px; border-radius: 6px; background: var(--fg); color: var(--surface); }
.roads .k.partial { background: var(--lv3); color: #111; }
.roads .k.restricted { background: var(--lv2); color: #111; }
.roads b { display: block; }
.roads small { display: block; color: var(--muted); font-size: 0.9rem; }
.roads time { font: 600 14px/1.2 "Overpass Mono", ui-monospace, monospace; color: var(--muted); text-align: right; }
ul.plain { margin: 0; padding-left: 1.15em; }
ul.plain li { margin: 4px 0; }
dl { margin: 0; display: grid; grid-template-columns: max-content 1fr; gap: 8px 16px; }
dt { color: var(--muted); }
dd { margin: 0; }
.same { list-style: none; margin: 0; padding: 0; display: grid; gap: 6px; }
.same a { display: flex; align-items: center; gap: 10px; padding: 10px 12px; border-radius: 12px; background: var(--surface-2); color: var(--fg); text-decoration: none; }
.same a:hover { outline: 1.5px solid var(--line); }
.same i { flex: none; width: 10px; height: 10px; border-radius: 50%; background: var(--c); }
.same b { font-weight: 600; flex: 1; }
.same span { color: var(--muted); font-size: 0.9rem; white-space: nowrap; }
.promo { background: var(--ink); color: #f2f2f2; border-radius: 20px; padding: 22px 20px; display: grid; gap: 12px; }
.promo strong { font: 800 clamp(20px, 5vw, 24px)/1.15 Overpass, sans-serif; color: var(--sign); }
.promo p { margin: 0; color: #c9ccd1; }
.promo .btn { justify-self: start; }
.foot { font-size: 0.92rem; color: var(--muted); display: grid; gap: 8px; }
.foot ul { margin: 0; padding-left: 1.1em; }
.foot a { color: inherit; }
.toast { position: fixed; left: 50%; bottom: calc(env(safe-area-inset-bottom, 0px) + 20px); transform: translateX(-50%); background: var(--fg); color: var(--surface); padding: 10px 16px; border-radius: 999px; font-weight: 600; opacity: 0; transition: opacity .2s; pointer-events: none; }
.toast.on { opacity: 1; }
@media (max-width: 520px) { dl { grid-template-columns: 1fr; gap: 2px; } dd { margin-bottom: 10px; } dd:last-child { margin-bottom: 0; } }
@media (max-width: 420px) { .roads li { grid-template-columns: auto 1fr; } .roads time { grid-column: 2; text-align: left; } .hero { padding: 18px 16px 18px 22px; } .card { padding: 16px; } }
'''

import hashlib  # noqa: E402


def stylesheet(font_css):
    """The shared stylesheet for all event pages (fonts plus page styles)."""
    return font_css + "\n" + CSS


CSS_VERSION = hashlib.sha256(CSS.encode()).hexdigest()[:10]

SHARE_JS = r'''<script>
(function () {
  var b = document.getElementById("shareBtn"); if (!b) return;
  function toast(t) { var el = document.getElementById("toast"); el.textContent = t; el.classList.add("on"); setTimeout(function () { el.classList.remove("on"); }, 2200); }
  b.addEventListener("click", function () {
    var data = { title: b.dataset.title, text: b.dataset.text, url: location.href.split("#")[0] };
    if (navigator.share) { navigator.share(data).catch(function () {}); return; }
    var t = data.text + "\n" + data.url;
    if (navigator.clipboard) navigator.clipboard.writeText(t).then(function () { toast("Link copied"); }, function () { window.prompt("Copy this link:", data.url); });
    else window.prompt("Copy this link:", data.url);
  });
})();
</script>'''


def event_page(eid, ev, all_events, now, font_css):
    title = ev.get("title") or "Event"
    cat = ev.get("category") or ""
    lvl = max(1, min(5, int(ev.get("impact") or 1)))
    s, e, ds, de = times(ev)
    surge = cat == "surge"
    venue = (ev.get("venue") or "").strip()
    place = venue or ZONES.get(ev.get("zone"), "Cape Town")
    zone = ZONES.get(ev.get("zone"), "")
    url = SITE_URL + "e/" + eid
    finished = de and de < now
    cancelled = ev.get("status") == "cancelled"
    live = ds and de and ds <= now <= de

    when_txt = when_line(ev, s, e)
    window = closure_window(ev, ds, de)
    roads = []
    for c in ev.get("closures") or []:
        r = (c.get("road") or "").strip()
        if r and r not in roads:
            roads.append(r)

    # Head: title, description, preview
    date_short = (d_short(s) + f" {s.year}") if s else ""
    page_title = f"{title}: {'traffic' if surge or not roads else 'road closures and traffic'}, {date_short} | Cape Road Watch"
    desc_bits = [f"{LEVELS[lvl]} disruption" + (f" at {venue.split(',')[0]}" if venue and not surge else "")]
    if roads:
        desc_bits.append(", ".join(roads[:3]) + (" and more" if len(roads) > 3 else "") + (" closed" if any((c.get("kind") or "full") == "full" for c in ev.get("closures") or []) else " affected") + (f" {window}" if window else ""))
    desc = (when_txt + ". " + "; ".join(desc_bits) + ". " + (ev.get("advice") or "")).strip()
    if len(desc) > 300:
        desc = desc[:297].rsplit(" ", 1)[0] + "…"
    og_desc = f"{when_txt} · {place.split(',')[0]} · {LEVELS[lvl]} disruption" + (f" · roads closed {window}" if roads and window else "")

    # Status chips
    chips = []
    if surge:
        chips.append('<span class="chip warn">Expected traffic surge</span>')
    elif cancelled:
        chips.append('<span class="chip bad">Cancelled</span>')
    elif ev.get("status") == "reported":
        chips.append('<span class="chip warn">Reported, unconfirmed</span>')
    elif ev.get("status") == "expected" or (ev.get("origin") == "predicted" and ev.get("status") != "confirmed"):
        chips.append('<span class="chip warn">Not yet confirmed</span>')
    else:
        chips.append('<span class="chip">Confirmed</span>')
    if live and not cancelled:
        chips.insert(0, '<span class="chip now">Happening now</span>')

    notice = ""
    if cancelled:
        notice = '<div class="notice bad">This event has been cancelled.</div>'
    elif finished:
        notice = f'<div class="notice">This event has finished. <a href="/">See what\'s coming up</a>.</div>'

    # Actions
    acts = []
    ext, kind = link_kind(ev)
    if ext and not finished:
        acts.append(f'<a class="btn main" href="{esc(ext)}" target="_blank" rel="noopener">{"Tickets" if kind == "tickets" else "Event website"} {ARROW}</a>')
    if ds and not finished:
        g = google_cal(ev, title, ds, de, url)
        acts.append(f'<details class="cal"><summary class="btn">Add to calendar</summary><div class="cal-menu">'
                    f'<a href="/cal/{esc(eid)}.ics">Apple or Outlook</a><a href="{esc(g)}" target="_blank" rel="noopener">Google Calendar</a></div></details>')
    if ev.get("lat") is not None and ev.get("lng") is not None:
        acts.append(f'<a class="btn" href="https://www.google.com/maps/dir/?api=1&amp;destination={float(ev["lat"]):.5f},{float(ev["lng"]):.5f}" target="_blank" rel="noopener">Directions</a>')
    share_text = f"{title}, {date_short}: {LEVELS[lvl]} disruption" + (f", roads closed {window}" if roads and window else "")
    acts.append(f'<button class="btn" type="button" id="shareBtn" data-title="{esc(title)}" data-text="{esc(share_text)}">Share</button>')

    # Sections
    secs = []
    if ev.get("advice") or window:
        w = ""
        if window:
            w = f'<div class="window"><span>{"Roads affected" if roads else "Busiest"}</span><b>{esc(window)}</b></div>'
        secs.append(f'<section class="card"><h2>What to expect</h2><p class="advice">{esc(ev.get("advice"))}</p>{w}</section>')
    cl = [c for c in ev.get("closures") or [] if c.get("road")]
    cs = ev.get("closuresStatus")
    if cl or cs == "pending":
        note = {"official": "Official list from the City of Cape Town.",
                "typical": "The roads usually closed for this kind of event. The City normally confirms the list a few days before.",
                "pending": "The official list hasn't been published yet. It usually appears a few days before."}.get(cs, "")
        items = []
        for c in cl:
            f, t = parse(c.get("from")), parse(c.get("to"))
            if f and t:
                same = f.date() == t.date() or (t - f <= timedelta(days=1) and hm(t) == "00:00")
                tw = f"{hm(f)}–{hm(t)}" if same else f"{d_short(f)} {hm(f)} – {d_short(t)} {hm(t)}"
            else:
                tw = ""
            k = c.get("kind") or "full"
            kl = {"partial": "Partial", "restricted": "Limited"}.get(k, "Closed")
            items.append(f'<li><span class="k {esc(k)}">{kl}</span><div><b>{esc(c["road"])}</b>'
                         + (f'<small>{esc(c.get("section"))}</small>' if c.get("section") else "")
                         + f'</div>{f"<time>{esc(tw)}</time>" if tw else ""}</li>')
        secs.append('<section class="card"><h2>Road closures</h2>' + (f'<p class="note">{esc(note)}</p>' if note else "")
                    + (f'<ul class="roads">{"".join(items)}</ul>' if items else "") + '</section>')
    if ev.get("transport"):
        secs.append('<section class="card"><h2>Getting there</h2><ul class="plain">' + "".join(f"<li>{esc(t)}</li>" for t in ev["transport"]) + "</ul></section>")
    facts = []
    if ev.get("dateNote"):
        facts.append(("Times", ev["dateNote"]))
    if ev.get("crowd"):
        try:
            facts.append(("Expected crowd", f"{int(ev['crowd']):,}".replace(",", " ")))
        except (TypeError, ValueError):
            pass
    if ev.get("areas"):
        facts.append(("Areas", ", ".join(ev["areas"])))
    if facts:
        secs.append('<section class="card"><h2>Details</h2><dl>' + "".join(f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k, v in facts) + "</dl></section>")

    # Other events on the same day
    if s and not finished:
        same = []
        for oid, o in all_events:
            if oid == eid:
                continue
            os_, oe, ods, ode = times(o)
            if not ods or not ode or (ode - ods) > timedelta(days=7):
                continue
            if ods.date() <= s.date() <= ode.date():
                same.append((-(int(o.get("impact") or 1)), ods, oid, o))
        same.sort(key=lambda x: (x[0], x[1]))
        if same:
            li = []
            for _, ods, oid, o in same[:6]:
                ol = max(1, min(5, int(o.get("impact") or 1)))
                li.append(f'<li><a href="/e/{esc(oid)}" data-l="{ol}"><i></i><b>{esc(o.get("title"))}</b><span>{esc(LEVELS[ol])}</span></a></li>')
            secs.append(f'<section class="card"><h2>Also on {esc(d_short(s))}</h2><ul class="same">{"".join(li)}</ul></section>')

    srcs = [x for x in ev.get("sources") or [] if safe_url(x.get("url"))]
    src_html = ""
    if srcs:
        src_html = "<div>Sources: " + ", ".join(f'<a href="{esc(x["url"])}" target="_blank" rel="noopener nofollow">{esc(x.get("name") or "link")}</a>' for x in srcs[:6]) + "</div>"
    upd = parse(ev.get("updatedAt"))
    report = "mailto:" + SUPPORT_EMAIL + "?subject=" + quote("Correction: " + title) + "&body=" + quote(f"Event: {title}\nLink: {url}\n\nWhat's wrong or changed:\n")

    # Structured data
    ld = {"@context": "https://schema.org", "@type": "WebPage", "name": page_title, "url": url, "description": desc,
          "isPartOf": {"@type": "WebSite", "name": "Cape Road Watch", "url": SITE_URL}}
    lds = [ld]
    if cat in EVENT_SCHEMA_CATS and s and venue:
        loc = {"@type": "Place", "name": venue.split(",")[0],
               "address": {"@type": "PostalAddress", "streetAddress": venue, "addressLocality": (ev.get("areas") or ["Cape Town"])[0],
                           "addressRegion": "Western Cape", "addressCountry": "ZA"}}
        if ev.get("lat") is not None and ev.get("lng") is not None:
            loc["geo"] = {"@type": "GeoCoordinates", "latitude": ev["lat"], "longitude": ev["lng"]}
        evld = {"@context": "https://schema.org", "@type": "Event", "name": title, "startDate": s.isoformat(),
                "eventStatus": "https://schema.org/EventCancelled" if cancelled else "https://schema.org/EventScheduled",
                "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode", "location": loc,
                "description": ev.get("advice") or desc}
        if e:
            evld["endDate"] = e.isoformat()
        if ext:
            evld["url"] = ext
        lds.append(evld)
    ld_html = "".join('<script type="application/ld+json">' + json.dumps(x, ensure_ascii=False).replace("</", "<\\/") + "</script>" for x in lds)

    tile = (f'<div class="tile" aria-hidden="true"><span>{WD[s.weekday()]}</span><b>{s.day}</b><span>{MON[s.month - 1]}</span></div>' if s else "")
    sub = " · ".join(x for x in [time_line(ev, s, e) if s else "", place] if x)
    kicker_ic = f'<span class="ic">{CAR}</span>' if surge else ""
    bars = "".join(f'<i class="{"on" if i <= lvl else ""}"></i>' for i in range(1, 6))
    robots = "noindex, follow" if finished or cancelled else "index, follow"

    return f'''<!doctype html>
<html lang="en-ZA">
<head>
<meta charset="utf-8">
<script>if (location.hostname.indexOf("www.") === 0) location.replace("https://caperoadwatch.co.za" + location.pathname + location.search + location.hash);</script>
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{esc(page_title)}</title>
<meta name="description" content="{esc(desc)}">
<meta name="robots" content="{robots}">
<meta name="theme-color" content="#f4c300">
<link rel="canonical" href="{esc(url)}">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" href="/icons/favicon.svg" type="image/svg+xml" media="(prefers-color-scheme: light)">
<link rel="icon" href="/icons/favicon-dark.svg" type="image/svg+xml" media="(prefers-color-scheme: dark)">
<link rel="icon" href="/icons/favicon-32.png" sizes="32x32" type="image/png">
<link rel="apple-touch-icon" href="/icons/apple-touch-icon.png">
<meta property="og:type" content="article">
<meta property="og:site_name" content="Cape Road Watch">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(og_desc)}">
<meta property="og:url" content="{esc(url)}">
<meta property="og:image" content="{SITE_URL}share.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:locale" content="en_ZA">
<meta name="twitter:card" content="summary_large_image">
{ld_html}
<link rel="preload" href="/fonts/overpass-latin-800-normal.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/event-page.css?v={CSS_VERSION}">
</head>
<body>
<header class="band pad"><div class="in">
  <a class="logo" href="/" aria-label="Cape Road Watch home"><img src="/icons/icon-192.png" alt=""></a>
  <a class="name" href="/">Cape Road Watch</a>
  <a class="open" href="/#e/{esc(eid)}">Open in the app</a>
</div></header>
<main class="pad">
  <article class="hero" data-l="{lvl}">
    <div class="kicker">{kicker_ic}<span>{esc(CATS.get(cat, "Event"))}</span>{f'<span class="dot" aria-hidden="true"></span><span>{esc(zone)}</span>' if zone else ""}</div>
    <h1>{esc(title)}</h1>
    <div class="when">{tile}<div class="txt"><b>{esc(when_txt)}</b><span>{esc(sub)}</span></div></div>
    <div class="meter"><span class="sev" data-l="{lvl}"><span class="bars" aria-hidden="true">{bars}</span>{LEVELS[lvl]} disruption</span>{"".join(chips)}</div>
  </article>
  {notice}
  <div class="acts">{"".join(acts)}</div>
  {"".join(secs)}
  <aside class="promo">
    <strong>Every road closure in Cape Town, checked every morning.</strong>
    <p>Stadium days, road races, marches, roadworks and traffic surges on one calendar. Free, no sign-up.</p>
    <a class="btn main" href="/">Open Cape Road Watch</a>
  </aside>
  <div class="foot">
    {src_html}
    <div>{f"Updated {esc(d_short(upd))} {upd.year}, {hm(upd)}. " if upd else ""}Something wrong or changed? <a href="{esc(report)}">Let us know</a>.</div>
    <div><a href="/about">About and privacy</a> · Cape Road Watch is a guide, not an official service.</div>
  </div>
</main>
<div class="toast" id="toast" role="status" aria-live="polite"></div>
{SHARE_JS}
</body>
</html>
'''


NOT_FOUND = '''<!doctype html>
<html lang="en-ZA"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Not found | Cape Road Watch</title><meta name="robots" content="noindex">
<script>
// An event page that isn't built yet (added today) or has been removed: show it in the app if it's there.
var m = location.pathname.match(/^\\/e\\/([a-z0-9-]+)\\/?$/);
location.replace(m ? "/#e/" + m[1] : "/");
</script>
<style>body{font:17px/1.5 system-ui,sans-serif;margin:0;padding:40px 20px;text-align:center;background:#f4c300;color:#111}a{color:#111}</style>
</head><body><p>This page isn't here any more. <a href="/">Go to Cape Road Watch</a>.</p></body></html>
'''
