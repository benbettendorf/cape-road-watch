#!/usr/bin/env python3
"""Build events.json for the public Cape Road Watch page.

Input: a folder of event documents exported from the Cape Road Watch app database
(one JSON file per event, as saved by ArtifactData list with out_dir), plus the
meta/discovery document.

Output: events.json with
  {"generatedAt": ISO time, "meta": {"lastRun", "summary"}, "events": [{"id", "data"}, ...]}

Rules:
- Manual corrections (the "override" field) are applied, then the field is dropped.
- Dismissed events (override.hidden) and cancelled events are left out.
- Events that ended more than 60 days ago are left out to keep the file small.
- Internal bookkeeping fields are dropped.

Usage: python3 tools/export_events.py EVENTS_DIR META_JSON OUTPUT_JSON
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

SAST = timezone(timedelta(hours=2))
DROP = {"override", "updatedBy", "hidden"}
KEEP_DAYS_AFTER_END = 60


def load(path):
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    # Files may hold the document fields directly, or wrapped as {"id", "data"}.
    return doc.get("data", doc) if isinstance(doc, dict) else {}


def parse_time(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def main(events_dir, meta_path, out_path):
    now = datetime.now(SAST)
    cutoff = now - timedelta(days=KEEP_DAYS_AFTER_END)
    events = []
    for name in sorted(os.listdir(events_dir)):
        if not name.endswith(".json"):
            continue
        data = load(os.path.join(events_dir, name))
        if not isinstance(data, dict) or not data.get("title"):
            continue
        override = data.get("override") if isinstance(data.get("override"), dict) else {}
        merged = {**data, **override}
        if override.get("hidden") or merged.get("status") == "cancelled":
            continue
        end = parse_time(merged.get("disruptEnd")) or parse_time(merged.get("end")) or parse_time(merged.get("start"))
        if end and end.tzinfo and end < cutoff:
            continue
        clean = {k: v for k, v in merged.items() if k not in DROP and v is not None}
        events.append({"id": name[:-5], "data": clean})

    meta = {}
    if meta_path and os.path.exists(meta_path):
        m = load(meta_path)
        meta = {k: m.get(k) for k in ("lastRun", "summary") if m.get(k)}

    out = {"generatedAt": now.isoformat(timespec="seconds"), "meta": meta, "events": events}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")
    print(f"Wrote {len(events)} events to {out_path}")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
