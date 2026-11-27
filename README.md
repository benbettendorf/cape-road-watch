# Cape Road Watch

Event road closures, traffic and crowd warnings for Cape Town and 80 km around it.

## What's here

| Path | What it is |
|---|---|
| `events.json` | The public event list. Updated every morning by the daily check. The public page reads this file. |
| `web/roadwatch.html` | The public page, ready to paste into an Elementor HTML widget on Obi's website. |
| `app/claude-version.html` | Source of the Claude version of the app (where events are added and corrected). |
| `tools/export_events.py` | Turns the app database export into `events.json`. |
| `tools/build_public.py` | Builds `web/roadwatch.html` from `app/claude-version.html`. |

## How data flows

1. The daily check (a Claude scheduled task) finds events and writes them to the Claude app's database.
2. It then exports the database with `tools/export_events.py` and commits `events.json` here.
3. The public page loads `events.json` from this repository each time it opens, and every 30 minutes while open.

Manual corrections made in the Claude version are applied in the export; dismissed and cancelled events are left out.
