#!/usr/bin/env python3
"""
Publishes corrected data sheets for TDS Expert (phone app and computer version), locked like the daily sync's: a new
changes/<stamp>.json holding { published, records }, added to manifest.json. A later sync of the same data sheet
replaces it again (later files win).

  python tools/publish-records.py ../tds-expert-app/source/data/fixes-2026-12-01.json

The input ({ "records": { "<record id>": <whole data sheet record> } }) stays in the private tds-expert-app repository.
Every record must be complete (sections, files, facts), because it replaces the app's copy of that data sheet.
Needs only Python 3 and tools/public-key.txt (which can lock data but never open it).
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here))
import tdsseal  # noqa: E402

if len(sys.argv) != 2:
    sys.exit(__doc__)
records = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")).get("records")
if not isinstance(records, dict) or not records:
    sys.exit('No "records" in the input')
for rid, d in records.items():
    if not isinstance(d, dict) or d.get("id") != rid or not isinstance(d.get("sections"), list) or not d["sections"] or not d.get("files"):
        sys.exit(f"{rid}: not a complete data sheet record")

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
env = tdsseal.seal(public_key, "changes", now, {"published": now, "records": records})
(repo / name).write_text(json.dumps(env) + "\n", encoding="utf-8", newline="\n")
manifest["files"].append({"file": name, "version": now, "records": len(records)})
manifest["version"] = now
manifest["published"] = now
(repo / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8", newline="\n")
print(f"Published {len(records)} data sheet(s) in {name}.")
