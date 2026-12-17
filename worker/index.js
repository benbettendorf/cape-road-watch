// Cape Road Watch Worker: serves the static site, and runs disruption alerts (Web Push).
//
// Static files come from ./site (env.ASSETS). Only /api/* reaches this code first.
// Alerts:
//   GET  /api/push/key          -> the public VAPID key (made on first use, kept in KV)
//   POST /api/push/subscribe    -> {subscription, zones, minLevel, time}  saves or updates a phone
//   POST /api/push/unsubscribe  -> {endpoint}
//   POST /api/push/test         -> {endpoint}  sends a test notification (once a minute at most)
//   cron every 30 minutes       -> at each alert time, sends the next day's (or that morning's) big disruptions
// Stored per phone: its push address and keys, chosen areas, level and time. No names, emails or locations.

import { sendPush, newVapidKeys } from "./webpush.js";

const SITE = "https://caperoadwatch.co.za";
const ZONES = ["cbd", "greenpoint", "atlantic", "southern", "northern", "flats", "farsouth", "westcoast", "helderberg", "winelands", "regional"];
const LEVELS = { 3: "Medium", 4: "High", 5: "Extreme" };
const TIMES = ["06:00", "06:30", "07:00", "17:00", "18:00", "19:00", "20:00", "21:00"];
// Only real browser push services, so this can never be used to send requests elsewhere.
const PUSH_HOSTS = /^(fcm\.googleapis\.com|android\.googleapis\.com|updates\.push\.services\.mozilla\.com|push\.services\.mozilla\.com|web\.push\.apple\.com|[a-z0-9.-]+\.notify\.windows\.com|[a-z0-9.-]+\.push\.apple\.com)$/i;
const BATCH = 8;

const json = (data, status = 200) => new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } });

async function sha(text) {
  const d = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)));
  return [...d].map(b => b.toString(16).padStart(2, "0")).join("").slice(0, 32);
}
async function vapidKeys(env) {
  let v = await env.ALERTS.get("vapid:v1", "json");
  if (!v) { v = await newVapidKeys(); await env.ALERTS.put("vapid:v1", JSON.stringify(v)); }
  return v;
}
async function internalToken(env) {
  let t = await env.ALERTS.get("internal:token");
  if (!t) { t = crypto.randomUUID() + crypto.randomUUID(); await env.ALERTS.put("internal:token", t); }
  return t;
}
function cleanSub(s) {
  if (!s || typeof s !== "object" || typeof s.endpoint !== "string" || !s.keys) return null;
  let u; try { u = new URL(s.endpoint); } catch { return null; }
  if (u.protocol !== "https:" || !PUSH_HOSTS.test(u.hostname) || s.endpoint.length > 1000) return null;
  const { p256dh, auth } = s.keys;
  if (typeof p256dh !== "string" || typeof auth !== "string" || p256dh.length > 200 || auth.length > 100) return null;
  return { endpoint: s.endpoint, keys: { p256dh, auth } };
}
function cleanPrefs(b) {
  const zones = Array.isArray(b.zones) ? [...new Set(b.zones.filter(z => ZONES.includes(z)))] : [];
  const minLevel = [3, 4, 5].includes(Number(b.minLevel)) ? Number(b.minLevel) : 4;
  const time = TIMES.includes(b.time) ? b.time : "18:00";
  return { zones, minLevel, time };
}

// ---------- which events to send ----------
const SAST = 2 * 3600e3;
const dayKey = (ms) => new Date(ms + SAST).toISOString().slice(0, 10);
const hm = (ms) => new Date(ms + SAST).toISOString().slice(11, 16);
const WD = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

export function pickEvents(feed, target, prefs) {
  return feed.filter(e => {
    if (e.impact < prefs.minLevel) return false;
    if (prefs.zones.length && !prefs.zones.includes(e.zone) && e.zone !== "citywide") return false;
    return dayKey(e.ds) === target; // first day of the disruption only, so a 3-day event alerts once
  }).sort((a, b) => b.impact - a.impact || a.ds - b.ds);
}
export function buildMessage(events, when) {
  const one = events.length === 1;
  const lead = when === "tomorrow" ? "Tomorrow" : "Today";
  const line = (e) => {
    const t = e.allDay ? "All day" : hm(e.s);
    const roads = e.roadsFrom ? " · roads closed from " + hm(e.roadsFrom) : "";
    return t + " " + e.title + (e.venue && !e.title.includes(e.venue) ? ", " + e.venue : "") + " (" + (LEVELS[e.impact] || "High") + ")" + roads;
  };
  const title = one ? lead + ": " + events[0].title : lead + ": " + events.length + " big disruptions";
  const shown = events.slice(0, 3).map(line);
  if (events.length > 3) shown.push("+" + (events.length - 3) + " more in the app");
  return {
    title,
    body: one ? line(events[0]) : shown.join("\n"),
    url: one ? "/e/" + events[0].id : "/",
    tag: "rw-" + events.map(e => e.id).join(",").slice(0, 60),
  };
}

async function loadFeed(env) {
  const res = await env.ASSETS.fetch(new Request(SITE + "/alert-feed.json"));
  if (!res.ok) return [];
  const data = await res.json();
  return Array.isArray(data.events) ? data.events : [];
}

async function sendBatch(env, items, vapid) {
  let sent = 0, gone = 0, failed = 0;
  for (const it of items) {
    try {
      const status = await sendPush(it.sub, it.msg, vapid, { topic: "rw-daily" });
      if (status === 404 || status === 410) { await env.ALERTS.delete(it.key); gone++; }
      else if (status >= 200 && status < 300) sent++;
      else failed++;
    } catch { failed++; }
  }
  return { sent, gone, failed };
}

async function runSlot(env, nowMs) {
  // The slot this run belongs to (cron can be a little late)
  const t = new Date(nowMs + SAST);
  const slot = String(t.getUTCHours()).padStart(2, "0") + ":" + (t.getUTCMinutes() < 30 ? "00" : "30");
  if (!TIMES.includes(slot)) return { slot, skipped: "not an alert time" };
  const today = dayKey(nowMs);
  const marker = "ran:" + today + "@" + slot;
  if (await env.ALERTS.get(marker)) return { slot, skipped: "already ran" };
  await env.ALERTS.put(marker, "1", { expirationTtl: 3 * 86400 });

  const evening = Number(slot.slice(0, 2)) >= 12;
  const target = evening ? dayKey(nowMs + 86400e3) : today;
  const feed = await loadFeed(env);
  if (!feed.length) return { slot, target, sent: 0 };

  // Find the phones that chose this time (their settings are kept in the key's metadata, so no reads are needed)
  const items = [];
  let cursor;
  do {
    const page = await env.ALERTS.list({ prefix: "sub:", cursor });
    for (const k of page.keys) {
      const m = k.metadata || {};
      if (m.t !== slot) continue;
      const events = pickEvents(feed, target, { zones: m.z || [], minLevel: m.l || 4 });
      if (!events.length) continue;
      items.push({ key: k.name, msg: buildMessage(events, evening ? "tomorrow" : "today") });
    }
    cursor = page.list_complete ? null : page.cursor;
  } while (cursor);
  if (!items.length) return { slot, target, sent: 0 };

  // Read the subscriptions, then send in small batches (each batch is its own request, to stay within CPU limits)
  for (const it of items) it.sub = (await env.ALERTS.get(it.key, "json"))?.sub;
  const ready = items.filter(i => i.sub);
  const vapid = await vapidKeys(env);
  if (ready.length <= BATCH || !env.SELF) return { slot, target, ...(await sendBatch(env, ready, vapid)) };
  const token = await internalToken(env);
  const totals = { sent: 0, gone: 0, failed: 0 };
  for (let i = 0; i < ready.length; i += BATCH) {
    const r = await env.SELF.fetch(SITE + "/api/push/batch", { method: "POST", headers: { "Content-Type": "application/json", "X-Internal": token }, body: JSON.stringify(ready.slice(i, i + BATCH)) });
    if (r.ok) { const d = await r.json(); totals.sent += d.sent; totals.gone += d.gone; totals.failed += d.failed; } else totals.failed += BATCH;
  }
  return { slot, target, ...totals };
}

async function api(request, env, url) {
  if (!env.ALERTS) return json({ error: "Alerts are not switched on yet." }, 503);
  const p = url.pathname;
  if (p === "/api/push/key" && request.method === "GET") return json({ key: (await vapidKeys(env)).publicKey });
  if (request.method !== "POST") return json({ error: "Not found" }, 404);
  const len = Number(request.headers.get("content-length") || 0);
  if (len > 8000) return json({ error: "Too large" }, 413);
  let body; try { body = await request.json(); } catch { return json({ error: "Bad request" }, 400); }

  if (p === "/api/push/batch") {
    if (request.headers.get("X-Internal") !== (await internalToken(env)) || !Array.isArray(body)) return json({ error: "Not found" }, 404);
    return json(await sendBatch(env, body.slice(0, BATCH), await vapidKeys(env)));
  }
  if (p === "/api/push/subscribe") {
    const sub = cleanSub(body.subscription);
    if (!sub) return json({ error: "Not a valid push subscription" }, 400);
    const prefs = cleanPrefs(body);
    const key = "sub:" + (await sha(sub.endpoint));
    await env.ALERTS.put(key, JSON.stringify({ sub, ...prefs, updated: new Date().toISOString() }), { metadata: { t: prefs.time, l: prefs.minLevel, z: prefs.zones } });
    return json({ ok: true, ...prefs });
  }
  if (p === "/api/push/unsubscribe") {
    if (typeof body.endpoint !== "string") return json({ error: "Bad request" }, 400);
    await env.ALERTS.delete("sub:" + (await sha(body.endpoint)));
    return json({ ok: true });
  }
  if (p === "/api/push/test") {
    if (typeof body.endpoint !== "string") return json({ error: "Bad request" }, 400);
    const key = "sub:" + (await sha(body.endpoint));
    const rec = await env.ALERTS.get(key, "json");
    if (!rec) return json({ error: "Turn alerts on first" }, 404);
    const limit = "test:" + key;
    if (await env.ALERTS.get(limit)) return json({ error: "Wait a minute before sending another test" }, 429);
    await env.ALERTS.put(limit, "1", { expirationTtl: 60 });
    const when = Number(rec.time.slice(0, 2)) >= 12 ? "the evening before (" + rec.time + ")" : "on the morning (" + rec.time + ")";
    const status = await sendPush(rec.sub, { title: "Cape Road Watch alerts are on", body: (LEVELS[rec.minLevel] || "High") + (rec.minLevel < 5 ? " and up" : " only") + ", sent " + when + ". You'll only hear from us when something big is coming.", url: "/", tag: "rw-test" }, await vapidKeys(env));
    if (status === 404 || status === 410) { await env.ALERTS.delete(key); return json({ error: "This device's alerts have expired. Turn them off and on again." }, 410); }
    return json({ ok: status >= 200 && status < 300, status });
  }
  return json({ error: "Not found" }, 404);
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (url.pathname.startsWith("/api/")) {
      try { return await api(request, env, url); }
      catch (err) { return json({ error: "Something went wrong" }, 500); }
    }
    return env.ASSETS.fetch(request);
  },
  async scheduled(event, env, ctx) {
    if (!env.ALERTS) return;
    ctx.waitUntil(runSlot(env, event.scheduledTime || Date.now()).then(r => console.log(JSON.stringify(r))).catch(e => console.log("alert run failed", String(e))));
  },
};
export { runSlot };
