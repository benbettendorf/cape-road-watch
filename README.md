# Cape Road Watch

Event road closures, traffic and crowd warnings for Cape Town and 80 km around it.

## What's here

| Path | What it is |
|---|---|
| `events.json` | The public event list. Updated every morning by the daily check. The public page reads this file. |
| `films.json` | City Centre film shoots (within 1.5 km of a central point) for the next 10 days, from the City's film permit bookings. Updated every morning by a GitHub job. |
| `site/` (not committed) | The caperoadwatch.co.za app, built by `tools/build_site.py`. Cloudflare runs the build and deploy on every push to main. |
| `pwa/` | The app's own files: fonts, icons, manifest, service worker, security headers (`_headers`), share image. |
| `web/roadwatch.html` | Retired: the old website page (removed 1 Dec 2026). `tools/build_public.py` is still used by the site build. |
| `app/claude-version.html` | Source of the Claude version of the app (where events are added and corrected). |
| `tools/export_events.py` | Turns the app database export into `events.json`. |
| `tools/build_public.py` | Builds `web/roadwatch.html` from `app/claude-version.html` (and the shared page body for the site). |
| `tools/build_site.py` | Builds `site/` for caperoadwatch.co.za. Cloudflare (Workers): build command `python3 tools/build_site.py`, deploy command `npx wrangler deploy`; settings in `wrangler.jsonc`. |
| `tools/fetch_films.py` | Fetches the City's film permit bookings and street names, and writes `films.json`. |
| `tools/films_to_db.py` | Splits `films.json` into one file per day for the Claude app's database. |
| `.github/workflows/films.yml` | The GitHub job that runs `fetch_films.py` at about 03:15 every morning. |

## How data flows

1. The daily check (a Claude scheduled task) finds events and writes them to the Claude app's database.
2. It then exports the database with `tools/export_events.py` and commits `events.json` here.
3. The public page loads `events.json` from this repository each time it opens, and every 30 minutes while open.
4. Film shoots: at about 03:15 a GitHub job runs `tools/fetch_films.py` and commits `films.json` (Claude's cloud can't reach the City's servers, GitHub can). The public page reads it directly; the daily check copies it into the Claude app's database (collection `films`).

Manual corrections made in the Claude version are applied in the export; dismissed and cancelled events are left out.

## Making changes to the page

On caperoadwatch.co.za, changes go live automatically: edit `app/claude-version.html` (with a `CHANGELOG` entry), republish the Claude version, commit and push. Cloudflare rebuilds the site. The steps below were for the old website page, which was removed on 1 Dec 2026.


1. Edit `app/claude-version.html` and add a dated entry at the top of `CHANGELOG` (shown under "What's new" in the header).
2. Republish the Claude version from that file.
3. Run `python3 tools/build_public.py app/claude-version.html web/roadwatch.html`, commit and push.
4. Re-paste `web/roadwatch.html` into the Elementor HTML widget on the old website (use "Copy raw file" on GitHub).
