#!/usr/bin/env python3
"""Fetch City Centre film shoot bookings from the City of Cape Town film viewer.

Source: https://web1.capetown.gov.za/web1/filmviewerjs/ (the map page), which reads
FilmPermittingService.svc/GetBookingLocationsWithBookingInfo with the date (yyyy/MM/dd)
as the request body. Street names come from the City's property layer.

Usage: python3 tools/fetch_films.py DAYS [OUTPUT_JSON]
  DAYS         number of days to fetch, starting today (Cape Town time)
  OUTPUT_JSON  optional; without it, only a summary is printed

Kept: bookings within RADIUS_M of CENTRE (a central point; any corner of the
outline inside the circle), excluding micro shoots, cancelled and rejected bookings.
The City officer's name that the service returns is never kept.

Output:
  {"generatedAt", "area": {"lat", "lng", "radiusM"}, "days": {"YYYY-MM-DD": [booking, ...]},
   "failedDays": [...]}
  booking = {"id", "company", "production", "status" ("permit" | "pending"), "hours": [from, to],
             "streets": [...], "suburb", "lengthM", "lat", "lng"}
"""
import json
import math
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

URL = "https://web1.capetown.gov.za/web1/filmviewerjs/FilmPermittingService.svc/GetBookingLocationsWithBookingInfo"
STREETS_URL = "https://citymaps.capetown.gov.za/agsext/rest/services/Search_Layers/SL_RGDB_PRTY_TM/MapServer/0/query"
UA = "CapeRoadWatch/1.0 (+https://github.com/benbettendorf/cape-road-watch)"
SAST = timezone(timedelta(hours=2))
CENTRE = (-33.919612, 18.42201)  # City Centre reference point
RADIUS_M = 1500
PERMITTED = {2, 6}   # Approved, Permit
PENDING = {1, 3}     # None, Pending  (4 Cancelled and 5 Rejected are dropped)
SMALL_WORDS = {"da", "de", "van", "der", "du", "le", "la"}


def to_latlng(x, y):
    """City coordinates (transverse Mercator, WGS84, central meridian 19E) to lat/lng."""
    a, f = 6378137.0, 1 / 298.257223563
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    lon0 = math.radians(19)
    mu = y / (a * (1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256))
    e1 = (1 - math.sqrt(1 - e2)) / (1 + math.sqrt(1 - e2))
    p1 = (mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * math.sin(2 * mu)
          + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * math.sin(4 * mu)
          + (151 * e1 ** 3 / 96) * math.sin(6 * mu))
    c1 = ep2 * math.cos(p1) ** 2
    t1 = math.tan(p1) ** 2
    n1 = a / math.sqrt(1 - e2 * math.sin(p1) ** 2)
    r1 = a * (1 - e2) / (1 - e2 * math.sin(p1) ** 2) ** 1.5
    d = x / n1
    lat = p1 - (n1 * math.tan(p1) / r1) * (d ** 2 / 2 - (5 + 3 * t1 + 10 * c1 - 4 * c1 ** 2 - 9 * ep2) * d ** 4 / 24)
    lon = lon0 + (d - (1 + 2 * t1 + c1) * d ** 3 / 6) / math.cos(p1)
    return math.degrees(lat), math.degrees(lon)


def distance_m(a, b):
    r = math.pi / 180
    h = (math.sin((b[0] - a[0]) * r / 2) ** 2
         + math.cos(a[0] * r) * math.cos(b[0] * r) * math.sin((b[1] - a[1]) * r / 2) ** 2)
    return 2 * 6371000 * math.asin(math.sqrt(h))


def booked_hours(s):
    """'0_1_2_3_4_5-6-...' -> [first, last + 1] of the booked hours (a '-' after an hour digit marks it booked)."""
    hrs = [h for h in range(24) if len(s) > 2 * h + 1 and s[2 * h + 1] == "-"]
    return [hrs[0], hrs[-1] + 1] if hrs else None


def nice(name):
    words = (name or "").strip().lower().split()
    out = []
    for i, w in enumerate(words):
        if i and w in SMALL_WORDS:
            out.append(w)
        elif len(w) == 1:
            out.append(w.upper())
        else:
            out.append(w[0].upper() + w[1:])
    return " ".join(out)


def post_day(day):
    req = urllib.request.Request(URL, data=day.strftime("%Y/%m/%d").encode(), method="POST", headers={
        "Content-Type": "application/json; charset=utf-8", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=180) as r:
        data = json.loads(r.read().decode("utf-8"))
    return json.loads(data) if isinstance(data, str) else data


def street_lookup(xy):
    """Streets and suburb within 25 m of a point in City coordinates."""
    q = urllib.parse.urlencode({
        "geometry": f"{xy[0]:.1f},{xy[1]:.1f}", "geometryType": "esriGeometryPoint", "inSR": "20482",
        "distance": "25", "units": "esriSRUnit_Meter", "spatialRel": "esriSpatialRelIntersects",
        "outFields": "STR_NAME,OFC_SBRB_NAME", "returnGeometry": "false", "f": "json"})
    for attempt in range(2):
        try:
            req = urllib.request.Request(STREETS_URL + "?" + q, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                feats = json.loads(r.read().decode("utf-8")).get("features") or []
            streets = Counter(nice(f["attributes"].get("STR_NAME")) for f in feats if f["attributes"].get("STR_NAME"))
            subs = Counter(nice(f["attributes"].get("OFC_SBRB_NAME")) for f in feats if f["attributes"].get("OFC_SBRB_NAME"))
            return [s for s, _ in streets.most_common(2)], (subs.most_common(1)[0][0] if subs else None)
        except Exception:
            if attempt:
                return [], None
            time.sleep(2)


def simplify(b):
    pts = b.get("PolygonXYs") or []
    if not pts:
        return None
    ll = [to_latlng(p["X"], p["Y"]) for p in pts]
    if min(distance_m(CENTRE, p) for p in ll) > RADIUS_M:
        return None
    if b.get("IsMicroshootBooking"):
        return None
    st = b.get("ActiveBookingStatus")
    if st not in PERMITTED and st not in PENDING:
        return None
    xs, ys = [p["X"] for p in pts], [p["Y"] for p in pts]
    cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
    lat, lng = to_latlng(cx, cy)
    return {
        "id": str(b.get("BookingID")),
        "company": (b.get("Company_Name") or "").strip(),
        "production": (b.get("ProductionType") or "").replace("*", "").strip(),
        "status": "permit" if st in PERMITTED else "pending",
        "hours": booked_hours(b.get("ActiveBookingRequestedHours") or ""),
        "lengthM": round(max(max(xs) - min(xs), max(ys) - min(ys))),
        "lat": round(lat, 5),
        "lng": round(lng, 5),
        "_xy": (cx, cy),
    }


def main(days, out_path=None):
    today = datetime.now(SAST).date()
    out_days, failed = {}, []
    for i in range(days):
        day = today + timedelta(days=i)
        t0 = time.time()
        raw = None
        for attempt in range(2):
            try:
                raw = post_day(day)
                break
            except Exception as e:
                print(f"{day}: attempt {attempt + 1} failed after {time.time() - t0:.0f}s: {type(e).__name__}: {e}")
                time.sleep(5)
        if raw is None:
            failed.append(day.isoformat())
            continue
        rows = [r for r in (simplify(b) for b in raw) if r]
        out_days[day.isoformat()] = rows
        st = Counter(r["status"] for r in rows)
        print(f"{day}: {len(rows)} City Centre bookings of {len(raw)} citywide ({time.time() - t0:.0f}s); {dict(st)}")

    # Street names, once per booking location
    cache = {}
    todo = {}
    for rows in out_days.values():
        for r in rows:
            key = (r["id"], round(r["_xy"][0]), round(r["_xy"][1]))
            todo.setdefault(key, r["_xy"])
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=4) as pool:
        for key, res in zip(todo, pool.map(street_lookup, todo.values())):
            cache[key] = res
    print(f"Street names for {len(todo)} locations ({time.time() - t0:.0f}s)")
    for rows in out_days.values():
        for r in rows:
            xy = r.pop("_xy")
            r["streets"], r["suburb"] = cache.get((r["id"], round(xy[0]), round(xy[1])), ([], None))

    if out_path and failed:
        # Keep the previous run's data for any day that failed this time
        try:
            with open(out_path, encoding="utf-8") as f:
                prev = json.load(f).get("days") or {}
            for d in failed:
                if d in prev:
                    out_days[d] = prev[d]
                    print(f"{d}: kept the previous run's {len(prev[d])} bookings")
            out_days = dict(sorted(out_days.items()))
        except (OSError, ValueError):
            pass
    if out_path:
        doc = {"generatedAt": datetime.now(SAST).isoformat(timespec="seconds"),
               "area": {"lat": CENTRE[0], "lng": CENTRE[1], "radiusM": RADIUS_M},
               "days": out_days, "failedDays": failed}
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
            f.write("\n")
        print(f"Wrote {sum(len(v) for v in out_days.values())} bookings for {len(out_days)} days to {out_path}")
    if not out_days:
        sys.exit("Every day failed.")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    main(int(sys.argv[1]), sys.argv[2] if len(sys.argv) == 3 else None)
