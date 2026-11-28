#!/usr/bin/env python3
"""Fetch film shoot bookings from the City of Cape Town film viewer.

Source: https://web1.capetown.gov.za/web1/filmviewerjs/ (the map page), which reads
FilmPermittingService.svc/GetBookingLocationsWithBookingInfo with the date (yyyy/MM/dd)
as the request body.

Usage: python3 tools/fetch_films.py DAYS [OUTPUT_JSON]
  DAYS         number of days to fetch, starting today (Cape Town time)
  OUTPUT_JSON  optional; without it, only a summary is printed

Only bookings within RADIUS_M of CENTRE (Obi, 14 Long Street) are kept: a booking
counts if any corner of its outline is inside the circle.

The officer name the service returns is never kept.
"""
import json
import math
import sys
import time
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone

URL = "https://web1.capetown.gov.za/web1/filmviewerjs/FilmPermittingService.svc/GetBookingLocationsWithBookingInfo"
SAST = timezone(timedelta(hours=2))
TYPES = {1: "None", 2: "Firm", 3: "Standby", 4: "Pencil", 5: "Event"}
STATUSES = {1: "None", 2: "Approved", 3: "Pending", 4: "Cancelled", 5: "Rejected", 6: "Permit"}
CENTRE = (-33.919612, 18.42201)  # Obi, 14 Long Street
RADIUS_M = 1500


def distance_m(a, b):
    r = math.pi / 180
    h = (math.sin((b[0] - a[0]) * r / 2) ** 2
         + math.cos(a[0] * r) * math.cos(b[0] * r) * math.sin((b[1] - a[1]) * r / 2) ** 2)
    return 2 * 6371000 * math.asin(math.sqrt(h))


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
    return round(math.degrees(lat), 5), round(math.degrees(lon), 5)


def booked_hours(s):
    """'0_1_2_3_4_5-6-...' -> list of booked hours (a '-' after an hour digit marks it booked)."""
    return [h for h in range(24) if len(s) > 2 * h + 1 and s[2 * h + 1] == "-"]


def fetch_day(day):
    body = day.strftime("%Y/%m/%d").encode()
    req = urllib.request.Request(URL, data=body, method="POST", headers={
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": "CapeRoadWatch/1.0 (+https://github.com/benbettendorf/cape-road-watch)",
    })
    with urllib.request.urlopen(req, timeout=120) as r:
        data = json.loads(r.read().decode("utf-8"))
    if isinstance(data, str):
        data = json.loads(data)
    return data


def simplify(b, day):
    pts = b.get("PolygonXYs") or []
    ring = [to_latlng(p["X"], p["Y"]) for p in pts]
    lat = round(sum(p[0] for p in ring) / len(ring), 5) if ring else None
    lng = round(sum(p[1] for p in ring) / len(ring), 5) if ring else None
    hrs = booked_hours(b.get("ActiveBookingRequestedHours") or "")
    return {
        "date": day.strftime("%Y-%m-%d"),
        "bookingId": b.get("BookingID"),
        "company": b.get("Company_Name"),
        "production": b.get("ProductionType"),
        "type": TYPES.get(b.get("ActiveBookingType"), b.get("ActiveBookingType")),
        "status": STATUSES.get(b.get("ActiveBookingStatus"), b.get("ActiveBookingStatus")),
        "micro": bool(b.get("IsMicroshootBooking")),
        "hours": [hrs[0], hrs[-1] + 1] if hrs else None,
        "lat": lat,
        "lng": lng,
        "distanceM": round(min(distance_m(CENTRE, p) for p in ring)) if ring else None,
        "ring": ring,
    }


def main(days, out_path=None):
    today = datetime.now(SAST).date()
    rows, failures = [], 0
    for i in range(days):
        day = today + timedelta(days=i)
        t0 = time.time()
        try:
            raw = fetch_day(day)
        except Exception as e:  # report and carry on
            failures += 1
            print(f"{day}: FAILED after {time.time() - t0:.0f}s: {type(e).__name__}: {e}")
            continue
        day_rows = [simplify(b, day) for b in raw]
        near = [r for r in day_rows if r["distanceM"] is not None and r["distanceM"] <= RADIUS_M]
        rows.extend(near)
        status = Counter(r["status"] for r in near)
        print(f"{day}: {len(near)} of {len(day_rows)} locations within {RADIUS_M} m of Obi "
              f"({time.time() - t0:.0f}s); {dict(status)}; micro {sum(r['micro'] for r in near)}")
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump({"generatedAt": datetime.now(SAST).isoformat(timespec="seconds"), "bookings": rows},
                      f, ensure_ascii=False, separators=(",", ":"))
            f.write("\n")
        print(f"Wrote {len(rows)} bookings to {out_path}")
    if failures == days:
        sys.exit("Every request failed.")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    main(int(sys.argv[1]), sys.argv[2] if len(sys.argv) == 3 else None)
