#!/usr/bin/env python3
"""Split films.json into one JSON file per day, ready to write into the Claude app's
database (collection "films", one document per day, id = the date).

Usage: python3 tools/films_to_db.py films.json OUT_DIR
Writes OUT_DIR/<YYYY-MM-DD>.json = {"date", "generatedAt", "bookings": [...]} and prints the dates.
"""
import json
import os
import sys


def main(src, out_dir):
    with open(src, encoding="utf-8") as f:
        doc = json.load(f)
    os.makedirs(out_dir, exist_ok=True)
    days = doc.get("days") or {}
    for day, bookings in sorted(days.items()):
        with open(os.path.join(out_dir, day + ".json"), "w", encoding="utf-8") as f:
            json.dump({"date": day, "generatedAt": doc.get("generatedAt"), "bookings": bookings}, f, ensure_ascii=False)
    print(" ".join(sorted(days)))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
