#!/usr/bin/env python3
"""
Publishes the product photos and drawings cut from the TDS PDFs (by tools/make-drawings.py) for the app's
"Photos & drawings" view, locked like the data sheets:
- img/<name>.json: one sealed file per data sheet with its pictures (kind "img"); the name is a fingerprint of the
  record id, so the public repository shows no ids;
- a new changes/<stamp>.json with { published, records: {}, pics } added to manifest.json, where pics lists which data
  sheets have pictures and the file and fingerprint of each, so phones and computers know what to download (only when
  a data sheet is shown in that view) and when a file changed.

  python tools/publish-drawings.py <folder made by make-drawings.py>

Then commit and push this repository. Run it again after cutting the pictures again (for example when TDS changed);
files that did not change keep their fingerprint, so devices do not download them again.
Needs only Python 3 (standard library) and tools/public-key.txt, which can lock data but never open it.
For a test build: --repo <folder> --public-key <file> write to another folder with another key.
"""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here))
import tdsseal  # noqa: E402

ap = argparse.ArgumentParser(usage=__doc__)
ap.add_argument("folder")
ap.add_argument("--repo", default=str(here.parent))
ap.add_argument("--public-key", default=str(here / "public-key.txt"))
a = ap.parse_args()
src, repo = Path(a.folder), Path(a.repo)
public_key = Path(a.public_key).read_text(encoding="utf-8").strip()
index = json.loads((src / "index.json").read_text(encoding="utf-8"))

manifest_p = repo / "manifest.json"
manifest = json.loads(manifest_p.read_text(encoding="utf-8")) if manifest_p.exists() else {"v": 2, "files": []}
if manifest.get("v") != 2 or not isinstance(manifest.get("files"), list):
    sys.exit("manifest.json is not in the expected format (v 2)")
# devices tell the data files apart by their version (time stamp), so this one must be newer than every other one
latest = max([f.get("version", "") for f in manifest["files"]] + [manifest.get("version", "")])
stamp = datetime.now(timezone.utc).replace(microsecond=0)
while stamp.strftime("%Y-%m-%dT%H:%M:%SZ") <= latest:
    stamp = stamp + timedelta(seconds=1)
now = stamp.strftime("%Y-%m-%dT%H:%M:%SZ")

# what was published before: a picture file is sealed again only when its content changed
old = {}
pics_p = here / "pics-published.json"
if pics_p.exists() and repo.resolve() == here.parent.resolve():
    old = json.loads(pics_p.read_text(encoding="utf-8"))

(repo / "img").mkdir(exist_ok=True)
files, sealed_now, kept, total = {}, 0, 0, 0
for rid, info in index.items():
    if not info.get("n"):
        files[rid] = {"n": 0}
        continue
    raw = (src / (rid + ".json")).read_bytes()
    obj = json.loads(raw)
    assert obj["id"] == rid, rid
    content = hashlib.sha256(json.dumps(obj["figs"], sort_keys=True).encode("utf-8")).hexdigest()
    path = f"img/{hashlib.sha256(('tds-img|' + rid).encode('utf-8')).hexdigest()[:24]}.json"
    prev = old.get(path)
    if prev and prev.get("content") == content and (repo / path).exists():
        h = prev["h"]
        kept += 1
    else:
        env = tdsseal.seal(public_key, "img", now, obj)
        text = json.dumps(env, separators=(",", ":")) + "\n"
        (repo / path).write_text(text, encoding="utf-8", newline="\n")
        h = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        sealed_now += 1
    total += (repo / path).stat().st_size
    files[rid] = {"f": path, "h": h, "n": info["n"], "v": obj.get("version", ""), "content": content}

pics = {"made": now, "files": {k: {x: y for x, y in v.items() if x != "content"} for k, v in files.items()}}
name, n = "", 0
while not name or (repo / name).exists():
    name = f"changes/{now.replace(':', '-')}{'-' + str(n) if n else ''}.json"
    n += 1
(repo / "changes").mkdir(exist_ok=True)
env = tdsseal.seal(public_key, "changes", now, {"published": now, "records": {}, "pics": pics})
(repo / name).write_text(json.dumps(env) + "\n", encoding="utf-8", newline="\n")
manifest["files"].append({"file": name, "version": now, "records": 0})
manifest["version"] = now
manifest["published"] = now
manifest_p.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8", newline="\n")
if repo.resolve() == here.parent.resolve():
    pics_p.write_text(json.dumps({v["f"]: {"h": v["h"], "content": v["content"]} for v in files.values() if v.get("n")}, indent=0) + "\n",
                      encoding="utf-8", newline="\n")
with_pics = sum(1 for v in files.values() if v.get("n"))
print(f"{with_pics} data sheets with pictures ({sum(v.get('n', 0) for v in files.values())} pictures), {len(files) - with_pics} without;"
      f" {sealed_now} files locked now, {kept} unchanged; img/ holds {round(total / 1e6, 1)} MB. List in {name}.")
