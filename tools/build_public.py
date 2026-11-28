#!/usr/bin/env python3
"""Build the public Cape Road Watch page from the Claude version of the app.

The public page:
- reads events.json from this repository instead of the Claude database (no sign-in),
- saves "My areas" on the visitor's device only,
- has no editing (Add event, Correct details, Dismiss stay in the Claude version),
- is wrapped in <div id="rw"> with every style scoped to it, so it can be pasted into a
  WordPress / Elementor HTML widget without the site's theme restyling it.

Usage: python3 tools/build_public.py app/claude-version.html web/roadwatch.html
"""
import re
import sys

DATA_URL = "https://raw.githubusercontent.com/benbettendorf/cape-road-watch/main/events.json"
FILMS_URL = "https://raw.githubusercontent.com/benbettendorf/cape-road-watch/main/films.json"


def rep(s, old, new, count=1):
    n = s.count(old)
    if n != count:
        raise SystemExit(f"Expected {count} match(es), found {n}: {old[:80]!r}")
    return s.replace(old, new)


# ---------- CSS scoping ----------
def split_blocks(css):
    """Yield (prelude, body) for top-level blocks; body is the text inside the braces."""
    i, n = 0, len(css)
    while i < n:
        j = css.find("{", i)
        if j < 0:
            break
        prelude = css[i:j].strip()
        depth, k = 1, j + 1
        while k < n and depth:
            if css[k] == "{":
                depth += 1
            elif css[k] == "}":
                depth -= 1
            k += 1
        yield prelude, css[j + 1:k - 1]
        i = k


def strip_comments(css):
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def scope_selector(sel):
    sel = sel.strip()
    if sel.startswith(":root"):
        return sel
    if sel == "*":
        return "#rw, #rw *"
    if sel == "body":
        return "#rw"
    if sel == "body::before":
        return None
    return "#rw " + sel


def scope_css(css):
    out = []
    for prelude, body in split_blocks(strip_comments(css)):
        if prelude.startswith("@keyframes"):
            out.append(f"{prelude} {{{body}}}")
        elif prelude.startswith("@media") or prelude.startswith("@supports"):
            out.append(f"{prelude} {{\n{scope_css(body)}\n}}")
        else:
            sels = [scope_selector(s) for s in prelude.split(",")]
            sels = [s for s in sels if s]
            if sels:
                out.append(f"{', '.join(sels)} {{{body}}}")
    return "\n".join(out)


def main(src_path, out_path):
    s = open(src_path, encoding="utf-8").read()

    # Head-only bits that don't belong inside a WordPress page body
    s = rep(s, "<title>Cape Road Watch</title>\n", "")
    s = rep(s, '<meta name="claude:viewport-fit-sides" content="cover">\n', "")

    # Scope the page's own stylesheet to #rw
    m = re.search(r"<style>\n(.*?)</style>", s, flags=re.S)
    scoped = scope_css(m.group(1))
    scoped += """
/* Public page additions */
#rw [hidden] { display: none !important; }
#rw { background: var(--bg); color: var(--fg); font-family: var(--font-body); font-size: 16px; line-height: 1.45; text-align: left; min-height: 100vh; }
#rw h1, #rw h2, #rw h3, #rw h4 { letter-spacing: normal; text-transform: none; color: inherit; font-family: var(--font-display); }
#rw input, #rw select, #rw textarea { text-transform: none; letter-spacing: normal; font-family: var(--font-body); color: var(--fg); }
#rw input::placeholder, #rw textarea::placeholder { text-transform: none; letter-spacing: normal; }
#rw th, #rw td { border: 0; border-bottom: 1px solid var(--line); padding: 6px 8px; background: none; }
#rw p { letter-spacing: normal; }
#rw .brand h1, #rw section > h2, #rw .ongo-head, #rw .sev { text-transform: uppercase; }
#rw button { text-transform: none; letter-spacing: normal; box-shadow: none; min-height: 0; white-space: normal; text-align: left; font-weight: inherit; transition: none; }
#rw .viewtabs button, #rw .seg button, #rw .btn { text-align: center; }
#rw .rw-credit { color: var(--muted); }
body:has(#rw) { background: var(--bg); margin: 0; }
"""
    s = s[:m.start()] + "<style>\n" + scoped + "\n</style>" + s[m.end():]

    # Wrap everything visible in #rw (header through the last dialog)
    s = rep(s, '<header class="band">', '<div id="rw">\n<header class="band">')
    s = rep(s, "\n<script>\n(() => {", "\n</div>\n\n<script>\n(() => {")
    s = rep(s, "<main>", '<main class="rw-main">')
    s = s.replace("#rw main {", "#rw .rw-main {").replace("#rw main > section", "#rw .rw-main > section")

    # The editor (add, correct, dismiss, AI fill-in) only works in the Claude version: leave it out.
    s, n1 = re.subn(r"/\* EDITOR START[^*]*\*/.*?/\* EDITOR END \*/\n?", "", s, flags=re.S)
    s, n2 = re.subn(r"<!-- EDITOR START -->.*?<!-- EDITOR END -->\n?", "", s, flags=re.S)
    if n1 != 4 or n2 != 2:
        raise SystemExit(f"Expected 4 editor script blocks and 2 markup blocks, found {n1} and {n2}")

    # Wording for the public version
    s = rep(s, "Your choice is saved to your account, so it follows you to other devices.",
            "Your choice is saved on this phone or computer.")
    s = rep(s, '  if (m.origin === "manual") return h("span", { class: "chip you" }, "Added by you");\n', "")
    s = rep(s, "document.body.append(el);", 'document.getElementById("rw").append(el);')

    # Replace the Claude start-up code with a fetch of events.json
    a = s.index("(async () => {\n  if (!window.claude")
    b = s.index("})();\n})();\n</script>")
    loader = f'''const DATA_URL = "{DATA_URL}";
const FILMS_URL = "{FILMS_URL}";
async function loadFilms() {{
  try {{
    const r = await fetch(FILMS_URL + "?v=" + Math.floor(Date.now() / 600000), {{ cache: "no-store" }});
    if (!r.ok) return;
    const j = await r.json();
    if (j && j.days) {{ films = {{ days: j.days, generatedAt: j.generatedAt }}; if (raw.length) render(); }}
  }} catch (err) {{ /* film shoots are optional */ }}
}}
async function loadEvents(first) {{
  loadFilms();
  try {{
    const r = await fetch(DATA_URL + "?v=" + Math.floor(Date.now() / 600000), {{ cache: "no-store" }});
    if (!r.ok) throw new Error("HTTP " + r.status);
    const j = await r.json();
    raw = Array.isArray(j.events) ? j.events : [];
    meta = j.meta || null;
    render();
  }} catch (err) {{
    if (first || !raw.length) {{ $("status").hidden = false; $("status").textContent = "Couldn't load the latest events. Check your connection and reload the page."; }}
  }}
}}
loadEvents(true);
setInterval(() => loadEvents(false), 30 * 60e3);
'''
    s = s[:a] + loader + s[b + len("})();\n"):]

    banner = "<!-- Cape Road Watch (public page). Generated by tools/build_public.py from app/claude-version.html. Paste into an Elementor HTML widget. -->\n"
    open(out_path, "w", encoding="utf-8").write(banner + s)
    print(f"Wrote {out_path} ({len(s):,} characters)")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
