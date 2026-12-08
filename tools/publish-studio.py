#!/usr/bin/env python3
"""
Publishes the Thrace Group 3D Studio models and artworks for the app's 3D studio box, locked like the data sheets:
- studio/<fingerprint>.json: one sealed file per model (kind "studio": container, lid, handle and label surface, in
  millimetres) and one per artwork (kind "studioart": the picture in the product's label layout, WebP);
- a new changes/<stamp>.json with { published, records: {}, studio } added to manifest.json, where studio lists the
  models (with their family, shape and size, so the app can pick the closest model for a product that is not in the
  3D Studio) and their artworks.

  python tools/publish-studio.py <folder with <slug>.json and art/*.webp, made by the scratch build_studio.py>

Files that did not change keep their fingerprint, so devices do not download them again (tools/studio-published.json).
For a test build: --repo <folder> --public-key <file> write to another folder with another key.
"""
import argparse, base64, hashlib, json, sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here))
import tdsseal  # noqa: E402

def family(slug):
    if slug.startswith("paper-cup"): return "paper", "round"
    if slug.startswith("art"): return "thermo", "round"
    if slug.startswith(("icup", "tb")): return "round", "round"
    if slug.startswith("to"): return "oval", "oval"
    return "rect", "rect"

def seal_one(job):
    public_key, kind, now, obj, path = job
    env = tdsseal.seal(public_key, kind, now, obj)
    text = json.dumps(env, separators=(",", ":")) + "\n"
    Path(path).write_text(text, encoding="utf-8", newline="\n")
    return path, hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

def main():
    ap = argparse.ArgumentParser(usage=__doc__)
    ap.add_argument("folder")
    ap.add_argument("--repo", default=str(here.parent))
    ap.add_argument("--public-key", default=str(here / "public-key.txt"))
    a = ap.parse_args()
    src, repo = Path(a.folder), Path(a.repo)
    public_key = Path(a.public_key).read_text(encoding="utf-8").strip()
    manifest_p = repo / "manifest.json"
    manifest = json.loads(manifest_p.read_text(encoding="utf-8")) if manifest_p.exists() else {"v": 2, "files": []}
    latest = max([f.get("version", "") for f in manifest["files"]] + [manifest.get("version", "")])
    stamp = datetime.now(timezone.utc).replace(microsecond=0)
    while stamp.strftime("%Y-%m-%dT%H:%M:%SZ") <= latest: stamp += timedelta(seconds=1)
    now = stamp.strftime("%Y-%m-%dT%H:%M:%SZ")
    own = repo.resolve() == here.parent.resolve()
    pub_p = here / "studio-published.json"
    old = json.loads(pub_p.read_text(encoding="utf-8")) if own and pub_p.exists() else {}
    (repo / "studio").mkdir(exist_ok=True)
    jobs, assets, done = [], {}, {}
    fp = lambda key: "studio/" + hashlib.sha256(("tds-studio|" + key).encode("utf-8")).hexdigest()[:24] + ".json"
    def add(key, kind, obj, content):
        path = fp(key)
        prev = old.get(path)
        if prev and prev.get("content") == content and (repo / path).exists(): done[path] = prev["h"]
        else: jobs.append((public_key, kind, now, obj, str(repo / path)))
        return path, content
    contents = {}
    for f in sorted(src.glob("*.json")):
        if f.name == "index.json": continue
        m = json.loads(f.read_text())
        slug = m["slug"]
        fam, kind = family(slug)
        cont = [p for p in m["parts"] if p["role"] == "container"]
        # sizes from the model: container height, widths across x and z at its widest
        import struct
        H = 0.0; w = d = 0.0
        for p in cont:
            P = base64.b64decode(p["P"]); n = p["n"]; c = p["c"]; s = p["s"]
            vals = struct.unpack("<%dh" % (n * 3), P)
            for i in range(0, n * 3, 3):
                x, y, z = vals[i] * s + c[0], vals[i + 1] * s + c[1], vals[i + 2] * s + c[2]
                H = max(H, y); w = max(w, abs(x)); d = max(d, abs(z))
        model = {k: v for k, v in m.items() if k != "arts"}
        model["arts"] = [{"name": x["name"], "thumb": x["thumb"]} for x in m["arts"]]
        mc = hashlib.sha256(f.read_bytes()).hexdigest()
        path, _ = add("model|" + slug, "studio", model, mc)
        contents[path] = mc
        arts = []
        for k, x in enumerate(m["arts"]):
            raw = (src / "art" / x["file"]).read_bytes()
            ac = hashlib.sha256(raw).hexdigest()
            apath, _ = add("art|" + slug + "|" + str(k), "studioart", {"slug": slug, "name": x["name"], "img": base64.b64encode(raw).decode()}, ac)
            contents[apath] = ac
            arts.append({"name": x["name"], "f": apath})
        assets[slug] = {"f": path, "fam": fam, "kind": kind, "dims": {"w": round(2 * w, 1), "d": round(2 * d, 1), "h": round(H, 1)},
                        "lid": any(p["role"] == "lid" for p in m["parts"]), "bucket": slug.startswith("tb") and slug != "tbm019", "arts": arts}
    print(f"{len(assets)} models; sealing {len(jobs)} files, {len(done)} unchanged…", flush=True)
    with ProcessPoolExecutor() as ex:
        for path, h in ex.map(seal_one, jobs): done[str(Path(path).relative_to(repo)).replace("\\", "/")] = h
    for slug, x in assets.items():
        x["h"] = done[x["f"]]
        for y in x["arts"]: y["h"] = done[y["f"]]
    studio = {"made": now, "source": "thracegroup.webpackaging.com", "assets": assets}
    name, n = "", 0
    while not name or (repo / name).exists():
        name = f"changes/{now.replace(':', '-')}{'-' + str(n) if n else ''}.json"; n += 1
    (repo / "changes").mkdir(exist_ok=True)
    env = tdsseal.seal(public_key, "changes", now, {"published": now, "records": {}, "studio": studio})
    (repo / name).write_text(json.dumps(env) + "\n", encoding="utf-8", newline="\n")
    manifest["files"].append({"file": name, "version": now, "records": 0})
    manifest["version"] = now; manifest["published"] = now
    manifest_p.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8", newline="\n")
    if own:
        pub_p.write_text(json.dumps({p: {"h": done[p], "content": c} for p, c in contents.items()}, indent=0) + "\n", encoding="utf-8", newline="\n")
    total = sum((repo / p).stat().st_size for p in done)
    print(f"{len(assets)} models and {sum(len(x['arts']) for x in assets.values())} artworks; studio/ holds {round(total / 1e6, 1)} MB. List in {name}.")

if __name__ == "__main__":
    main()
