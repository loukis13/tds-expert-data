#!/usr/bin/env python3
"""
Builds docs/preview/app.html: the phone app's screens (the same page the app shows, with the sealed data sheets and the
password box) plus tools/preview-shim.js, which stands in for the app's native side. docs/preview/index.html shows it
inside a phone frame on a computer.

Run after "Update packages and screens" in tds-expert-app, so the preview shows the latest screens:
  python tools/build-preview.py ../tds-expert-app/src/generated/webapp.ts 1.2.0
(the second argument is the app version shown in the preview). Data updates arrive in the preview by themselves.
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

shim = (here / "preview-shim.js").read_text(encoding="utf-8").replace("__VERSION__", version)
if "</script" in shim.lower():
    sys.exit("Unexpected </script> in the shim")
# phones show no scroll bars; the page is not for search engines
extra = ('\n<meta name="robots" content="noindex, nofollow">'
         '\n<style>html{scrollbar-width:none}*::-webkit-scrollbar{width:0;height:0;display:none}</style>'
         '\n<script>' + shim + '</script>\n')
at = html.find("<head>")
if at < 0:
    sys.exit("<head> not found")
html = html[:at + len("<head>")] + extra + html[at + len("<head>"):]

out = here.parent / "docs" / "preview" / "app.html"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(html, encoding="utf-8", newline="\n")
print(f"{out}: {len(html) // 1024} KB, version {version}")
