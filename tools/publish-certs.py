#!/usr/bin/env python3
"""
Publishes the plant certificates and the app settings for TDS Expert (phone app and computer version), locked like
the data sheets: a new changes/<stamp>.json holding { published, records: {}, certs, config }, added to manifest.json.
The daily sync keeps it (it only ever adds files); the app uses the newest certificates and settings it finds.

  python tools/publish-certs.py ../tds-expert-app/source/data/certs.json --config-only   (only the settings; the
      certificates already published stay as they are)
  python tools/publish-certs.py ../tds-expert-app/source/data/certs.json --force   (the certificates too)

Since 17 Dec 2026 the daily update (TDS Expert sync) checks the certificate folders on SharePoint every weekday and
publishes the certificates itself (meta/certs in the TDS Expert database), so this file's list goes out of date. Publishing
it would put its older list back on every phone and computer: that is why the certificates need --force.

The input stays in the private tds-expert-app repository and is never copied here unlocked. Its format:
  { "certs": { "updated": "YYYY-MM-DD", "plants": { "<company>|<plant>": [ { "type", "name", "number", "body",
      "issued": "YYYY-MM-DD", "until": "YYYY-MM-DD" or null, "url", "kind": "certificate"|"scorecard"|"annex" } ] } },
    "config": { "reportTo": "<email address that gets problem reports>",
                "qualityTo": "<email address that gets Ask Quality emails about expired certificates (1.3.4)>" } }
Run it with --config-only when an email address changes; then commit and push this repository.
Needs only Python 3 (standard library) and tools/public-key.txt, which can lock data but never open it.
"""
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here))
import tdsseal  # noqa: E402

if len(sys.argv) != 3 or sys.argv[2] not in ("--config-only", "--force"):
    sys.exit(__doc__)
config_only = sys.argv[2] == "--config-only"
data = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
certs, config = data.get("certs"), data.get("config", {})

DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
problems = []
if config_only:
    pass
elif not isinstance(certs, dict) or not isinstance(certs.get("plants"), dict):
    problems.append('"certs.plants" is missing')
else:
    for plant, items in certs["plants"].items():
        if "|" not in plant or not isinstance(items, list):
            problems.append(f"{plant}: not a plant list")
            continue
        for c in items:
            where = f'{plant} / {c.get("name") or c.get("file") or "?"}'
            if not c.get("name") or not c.get("type"):
                problems.append(f"{where}: name and type are needed")
            for k in ("issued", "until"):
                if c.get(k) is not None and not DATE.match(str(c[k])):
                    problems.append(f"{where}: {k} must be YYYY-MM-DD")
            if c.get("url") and not str(c["url"]).startswith("https://thrace.sharepoint.com/"):
                problems.append(f"{where}: the link must be a thrace.sharepoint.com link")
for key in ("reportTo", "qualityTo"):
    if config.get(key) and not re.match(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", config[key], re.I):
        problems.append(f"config.{key} is not an email address")
if config_only and not config:
    problems.append('"config" is missing')
if problems:
    sys.exit("Not published:\n- " + "\n- ".join(problems))

repo = here.parent
manifest = json.loads((repo / "manifest.json").read_text(encoding="utf-8"))
if manifest.get("v") != 2 or not isinstance(manifest.get("files"), list):
    sys.exit("manifest.json is not in the expected format (v 2)")
now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
name, n = "", 0
while not name or (repo / name).exists():
    name = f"changes/{now.replace(':', '-')}{'-' + str(n) if n else ''}.json"
    n += 1
public_key = (here / "public-key.txt").read_text(encoding="utf-8").strip()
payload = {"published": now, "records": {}, "config": config} if config_only else {"published": now, "records": {}, "certs": certs, "config": config}
env = tdsseal.seal(public_key, "changes", now, payload)
(repo / "changes").mkdir(exist_ok=True)
(repo / name).write_text(json.dumps(env) + "\n", encoding="utf-8", newline="\n")
manifest["files"].append({"file": name, "version": now, "records": 0})
manifest["version"] = now
manifest["published"] = now
(repo / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8", newline="\n")
if config_only:
    print(f"Published the settings ({', '.join(sorted(config))}) in {name}; the certificates stay as published.")
else:
    count = sum(len(v) for v in certs["plants"].values())
    print(f"Published {count} certificates of {len(certs['plants'])} plants (list of {certs.get('updated', '?')}) in {name}.")
