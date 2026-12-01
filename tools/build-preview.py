#!/usr/bin/env python3
"""
Builds the two computer versions of the phone app from the app's own screens (the same page the app shows, with the
sealed data sheets and the password box):

  docs/app/index.html      TDS Expert on a computer, full screen (tools/web-shim.js stands in for the app's native
                           side; it can be installed from the browser as an app and works offline after a first visit)
  docs/preview/app.html    the phone preview shown inside a phone frame by docs/preview/index.html (tools/preview-shim.js)

Run after "Update packages and screens" in tds-expert-app, so both show the latest screens:
  python tools/build-preview.py ../tds-expert-app/src/generated/webapp.ts 1.2.0
(the second argument is the app version they show). Data updates arrive in both by themselves.
"""
import json
import re
import sys
from pathlib import Path

webapp_ts, version = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "")
here = Path(__file__).resolve().parent
ts = Path(webapp_ts).read_text(encoding="utf-8")
m = re.search(r'export const WEBAPP_HTML = (".*?");\n', ts, re.S)
if not m:
    sys.exit("WEBAPP_HTML not found in " + webapp_ts)
html = json.loads(m.group(1))
at = html.find("<head>")
if at < 0:
    sys.exit("<head> not found")


def shim(name):
    s = (here / name).read_text(encoding="utf-8").replace("__VERSION__", version)
    if "</script" in s.lower():
        sys.exit("Unexpected </script> in " + name)
    return s


def write(rel, extra):
    page = html[:at + len("<head>")] + extra + html[at + len("<head>"):]
    out = here.parent / "docs" / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8", newline="\n")
    print(f"{out}: {len(page) // 1024} KB, version {version}")


# the computer version: full screen, installable, not for search engines
write("app/index.html",
      '\n<meta name="robots" content="noindex, nofollow">'
      '\n<link rel="manifest" href="manifest.webmanifest">'
      '\n<link rel="icon" type="image/png" href="icon-192.png">'
      '\n<link rel="apple-touch-icon" href="icon-192.png">'
      '\n<script>' + shim("web-shim.js") + '</script>\n')
# the phone preview: phones show no scroll bars
write("preview/app.html",
      '\n<meta name="robots" content="noindex, nofollow">'
      '\n<style>html{scrollbar-width:none}*::-webkit-scrollbar{width:0;height:0;display:none}</style>'
      '\n<script>' + shim("preview-shim.js") + '</script>\n')
