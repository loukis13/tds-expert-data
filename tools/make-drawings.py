"""Cuts the product photos and drawings out of the TDS PDFs, exactly as they are printed, for the app's
"Photos & drawings" view. Nothing is redrawn or edited: each picture is the PDF itself rendered at 216 dpi and cropped
to the box it sits in on the data sheet (the frame lines of the box and the white around it are left out).

usage: python make-drawings.py <pdf folder> <records.json> <out folder> [overrides.json]
  (by default the hand corrections in drawings-overrides.json next to this script)
  <pdf folder>  the English TDS PDFs, each named <SharePoint item id>.pdf (the "id" of the file in records.json)
  <out folder>  gets <record id>.json per data sheet (the pictures, not yet locked) and index.json
Then lock and publish them with publish-drawings.py. Needs PyMuPDF and Pillow (pip install pymupdf pillow).

Where the pictures are:
- data sheets with a row of picture boxes under the "PRODUCT:" line (Thrace Pack, Thrace Greiner, Thrace Ipoma cups):
  the area between that line (or the picture of it) and the first table heading (DECORATION / PRODUCT INFORMATION) or
  the captions PRODUCT PHOTO / PRODUCT DRAWING, split into its boxes at the box frames, or, with no frames, into the
  embedded photo and everything right of it; other pictures on such a page are logos and symbols and are left out;
- pages without that row (Ipoma crates on page 2, EC crates, Clara next to the dimensions table): each embedded
  picture of at least 50 x 50 pt between the page header and the quality / certification part, and line drawings
  (clusters of many slanted lines or curves; tables are only straight lines).
The table and box borders (thin filled rectangles) are left out, the white around a picture is cut off, but an embedded
photo is never cut into. Hand corrections: drawings-overrides.json. Review a new run before publishing it."""
import base64, io, json, re, sys
from datetime import datetime, timezone
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw

ZOOM = 3                     # 216 dpi
PAD = 10                     # white kept around a picture, in pixels
HEAD_END = 95                # page header (logo, "TECHNICAL DATA SHEET") ends about here, in points
TABLE_HEADS = re.compile(r"^(DECORATION|PRODUCT INFORMATION|PALLETI[SZ]ING|GENERAL INFORMATION|QUALITY CONTROL|CERTIFICATIONS)\b")
CAPTIONS = re.compile(r"^PRODUCT (PHOTO|DRAWING)")
LOGO_AREA = re.compile(r"^(QUALITY CONTROL|CERTIFICATIONS|CERTIFICATION)\b", re.I)


def lines_of(page):
    out = []
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            t = "".join(s["text"] for s in l["spans"]).strip()
            if t:
                out.append((t, pymupdf.Rect(l["bbox"])))
    return out


def segments(page):
    """thin straight horizontal and vertical lines drawn on the page: (kind, x0, y0, x1, y1)"""
    segs = []
    for p in page.get_drawings():
        stroked = "s" in (p.get("type") or "")
        for it in p["items"]:
            if it[0] == "l":
                a, b = it[1], it[2]
                if abs(a.y - b.y) < 1:
                    segs.append(("h", min(a.x, b.x), a.y, max(a.x, b.x), a.y))
                elif abs(a.x - b.x) < 1:
                    segs.append(("v", a.x, min(a.y, b.y), a.x, max(a.y, b.y)))
            elif it[0] in ("re", "qu"):
                r = it[1] if it[0] == "re" else it[1].rect
                if r.width < 2.5 and r.height > 5:
                    segs.append(("v", (r.x0 + r.x1) / 2, r.y0, (r.x0 + r.x1) / 2, r.y1))
                elif r.height < 2.5 and r.width > 5:
                    segs.append(("h", r.x0, (r.y0 + r.y1) / 2, r.x1, (r.y0 + r.y1) / 2))
                elif stroked:
                    segs += [("v", r.x0, r.y0, r.x0, r.y1), ("v", r.x1, r.y0, r.x1, r.y1),
                             ("h", r.x0, r.y0, r.x1, r.y0), ("h", r.x0, r.y1, r.x1, r.y1)]
    return segs


def render(page, rect, zoom=ZOOM):
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), clip=rect, alpha=False)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def profile(img, axis, thr):
    """per row (axis 0) or column (axis 1): share of pixels darker than thr, 0..1"""
    g = img.convert("L").point(lambda v: 255 if v < thr else 0)
    w, h = g.size
    p = g.resize((1, h), Image.BOX) if axis == 0 else g.resize((w, 1), Image.BOX)
    return [v / 255 for v in p.getdata()]


def frame_bounds(img):
    """pixel box of the crop without the thin lines that run along its edges (the frame of the box) and the white
    between them, or None"""
    x0, y0, x1, y1 = 0, 0, img.width, img.height
    for _ in range(3):
        changed = False
        for axis in (0, 1):
            sub = img.crop((x0, y0, x1, y1))
            prof = profile(sub, axis, 236)
            n = len(prof)
            lim = int(n * 0.35)
            for side in (0, 1):
                idx = list(range(n)) if side == 0 else list(range(n - 1, -1, -1))
                cut_at, i = None, 0
                while i < lim:
                    v = prof[idx[i]]
                    if v < 0.02:
                        i += 1
                        continue
                    if v > 0.7:
                        j = i
                        while j < lim and prof[idx[j]] > 0.45:
                            j += 1
                        if j - i <= 12:         # a thin line (frame), not a picture
                            cut_at = j
                            i = j
                            continue
                    break
                if cut_at:
                    changed = True
                    if axis == 0:
                        if side == 0:
                            y0 += cut_at
                        else:
                            y1 -= cut_at
                    else:
                        if side == 0:
                            x0 += cut_at
                        else:
                            x1 -= cut_at
            if x1 - x0 < 20 or y1 - y0 < 20:
                return None
        if not changed:
            break
    return x0, y0, x1, y1


def content_box(img):
    """pixel box of what is not white, or None: what is clearly not white (darker than 236), grown while the next row
    or column still has pale pixels (darker than 250), so a white lid on a white background keeps its top"""
    rows, cols = profile(img, 0, 236), profile(img, 1, 236)
    ys = [i for i, v in enumerate(rows) if v > 0.002]
    xs = [i for i, v in enumerate(cols) if v > 0.002]
    if not ys or not xs:
        return None
    x0, y0, x1, y1 = xs[0], ys[0], xs[-1] + 1, ys[-1] + 1
    g = img.convert("L").point(lambda v: 255 if v < 250 else 0)
    def pale(box):
        b = g.crop(box)
        return b.getbbox() is not None
    for _ in range(4000):
        grown = False
        if y0 > 0 and pale((x0, y0 - 1, x1, y0)):
            y0 -= 1; grown = True
        if y1 < img.height and pale((x0, y1, x1, y1 + 1)):
            y1 += 1; grown = True
        if x0 > 0 and pale((x0 - 1, y0, x0, y1)):
            x0 -= 1; grown = True
        if x1 < img.width and pale((x1, y0, x1 + 1, y1)):
            x1 += 1; grown = True
        if not grown:
            break
    return x0, y0, x1, y1


def frame_rects(page, rasters):
    """the table and box borders of the page: thin filled rectangles (that is how these TDS draw cell borders; the
    drawings themselves use stroked lines), without the parts hidden under an embedded picture"""
    out = []
    for d in page.get_drawings():
        if d.get("type") != "f" or len(d["items"]) != 1 or d["items"][0][0] != "re":
            continue
        r = pymupdf.Rect(d["items"][0][1])
        horiz = r.height < 2.6 and r.width > 15
        vert = r.width < 2.6 and r.height > 15
        if not (horiz or vert):
            continue
        parts = [r]
        for ras in rasters:
            nxt = []
            for q in parts:
                if not q.intersects(ras):
                    nxt.append(q)
                    continue
                if horiz:
                    if q.x0 < ras.x0:
                        nxt.append(pymupdf.Rect(q.x0, q.y0, ras.x0, q.y1))
                    if q.x1 > ras.x1:
                        nxt.append(pymupdf.Rect(ras.x1, q.y0, q.x1, q.y1))
                else:
                    if q.y0 < ras.y0:
                        nxt.append(pymupdf.Rect(q.x0, q.y0, q.x1, ras.y0))
                    if q.y1 > ras.y1:
                        nxt.append(pymupdf.Rect(q.x0, ras.y1, q.x1, q.y1))
            parts = nxt
        out += [q for q in parts if q.width > 0.2 and q.height > 0.2]
    return out


def cut(page, rect, rasters, masks=()):
    """the picture in rect: rendered, without the box and table borders and the white around it, but never cut into
    an embedded picture (a white product on a white background keeps its pale top); (image, page rect) or None"""
    img = render(page, rect)
    if masks:
        draw = ImageDraw.Draw(img)
        for m in masks:
            if m.intersects(rect):
                draw.rectangle([(m.x0 - rect.x0) * ZOOM - 1.5, (m.y0 - rect.y0) * ZOOM - 1.5, (m.x1 - rect.x0) * ZOOM + 1.5, (m.y1 - rect.y0) * ZOOM + 1.5], fill="white")
    fb = frame_bounds(img)
    if fb is None:
        return None
    fx0, fy0, fx1, fy1 = fb
    inner = img.crop(fb)
    box = content_box(inner)
    if box is None:
        return None
    x0, y0 = max(0, int(box[0]) - PAD), max(0, int(box[1]) - PAD)
    x1, y1 = min(inner.width, int(round(box[2])) + PAD), min(inner.height, int(round(box[3])) + PAD)
    if x1 - x0 < 60 or y1 - y0 < 60:
        return None
    out = inner.crop((x0, y0, x1, y1))
    pr = pymupdf.Rect(rect.x0 + (fx0 + x0) / ZOOM, rect.y0 + (fy0 + y0) / ZOOM, rect.x0 + (fx0 + x1) / ZOOM, rect.y0 + (fy0 + y1) / ZOOM)
    return out, pr


def stats(img):
    """share of white pixels and number of colours (a photo has many, line art on white few)"""
    small = img.convert("RGB").resize((96, max(1, round(96 * img.height / img.width))))
    px = list(small.getdata())
    white = sum(1 for p in px if min(p) > 238) / len(px)
    colours = len(set((r >> 3, g >> 3, b >> 3) for r, g, b in px))
    return round(white, 3), colours


def line_art(st):
    white, colours = st
    return white > 0.86 and colours < 160


def classify(f, captions, leftmost):
    """photo or drawing: a picture with no embedded photo in it is a drawing; under the caption PRODUCT PHOTO /
    PRODUCT DRAWING when the TDS has them; else the left box of the picture row is the photo; else by the picture"""
    if f["cover"] < 0.35:
        return "drawing"
    cx = (f["rect"][0] + f["rect"][2]) / 2
    if captions.get("DRAWING") is not None and captions.get("PHOTO") is not None:
        return "photo" if cx < captions["DRAWING"] else "drawing"
    if leftmost is not None:
        return "photo" if f is leftmost else "drawing"
    return "drawing" if line_art(f["stats"]) else "photo"


def white_gaps(img, min_gap):
    """splits a crop into side-by-side groups at white columns at least min_gap pixels wide
    (lines that run across the whole crop, like the frame of the title bar, are not counted)"""
    img = img.copy()
    rows = profile(img, 0, 236)
    draw = ImageDraw.Draw(img)
    for y, v in enumerate(rows):
        if v > 0.6:
            draw.line([(0, y), (img.width, y)], fill="white")
    cols = profile(img, 1, 236)
    groups, start, gap = [], None, 0
    for i, v in enumerate(cols):
        if v > 0.002:
            if start is None:
                start = i
            elif gap >= min_gap:
                groups.append((start, i - gap))
                start = i
            gap = 0
        elif start is not None:
            gap += 1
    if start is not None:
        groups.append((start, len(cols) - gap))
    return groups


def picture_zone(page, lines, rasters):
    """the band of picture boxes under the PRODUCT line, or None"""
    title = next((r for t, r in lines if t.upper().startswith("PRODUCT:") and r.y0 < page.rect.height * 0.45), None)
    heads = [r for t, r in lines if (TABLE_HEADS.match(t.upper()) or CAPTIONS.match(t.upper()))]
    if title is not None:
        top = title.y1
    elif any(CAPTIONS.match(t.upper()) and r.y0 < page.rect.height * 0.5 for t, r in lines):
        # the PRODUCT line is printed as a picture (a bar across the page): the zone starts under it
        bars = [r.y1 for r in rasters if r.width > 250 and r.height < 40 and r.y1 < page.rect.height * 0.3]
        tops = bars + [r.y1 for t, r in lines if r.y1 < 100]
        if not tops:
            return None
        top = max(tops)
    else:
        return None
    below = [r.y0 for r in heads if r.y0 > top + 20]
    if not below:
        return None
    zone = pymupdf.Rect(page.rect.x0 + 10, top + 0.8, page.rect.x1 - 10, min(below) - 0.8)
    return zone if zone.height > 40 else None


def cells_of(page, zone, segs):
    """the boxes of the zone, between box frames: vertical lines (joined when drawn in pieces) that run nearly the
    whole zone height; also the parts before the first and after the last frame (a box whose outer frame is missing)"""
    by_x = {}
    for s in segs:
        if s[0] != "v" or not (zone.x0 - 2 <= s[1] <= zone.x1 + 2):
            continue
        a, b = max(s[2], zone.y0), min(s[4], zone.y1)
        if b - a < 2:
            continue
        key = round(s[1] * 2) / 2
        by_x.setdefault(key, []).append((a, b))
    xs = []
    for x, spans in by_x.items():
        spans.sort()
        merged = [list(spans[0])]
        for a, b in spans[1:]:
            if a <= merged[-1][1] + 2.5:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        for a, b in merged:
            if b - a >= 0.8 * zone.height:
                xs.append(x)
                break
    if not xs:
        return None
    xs.sort()
    groups = []
    for x in xs:
        if groups and x - groups[-1][1] <= 6:
            groups[-1][1] = x
        else:
            groups.append([x, x])
    edges = [[zone.x0, zone.x0]] + groups + [[zone.x1, zone.x1]]
    cells = []
    for a, b in zip(edges, edges[1:]):
        if b[0] - a[1] > 30:
            cells.append(pymupdf.Rect(a[1] + 1.4, zone.y0, b[0] - 1.4, zone.y1))
    return cells or None


def raster_cover(rasters, rect):
    area = rect.width * rect.height
    if area <= 0:
        return 0
    return min(1.0, sum((r & rect).width * (r & rect).height for r in rasters if (r & rect).is_valid and not (r & rect).is_empty) / area)


def line_drawings(page, top, stop):
    """vector line drawings (many slanted lines or curves, unlike tables) between the page header and stop"""
    out = []
    paths = page.get_drawings()
    for c in page.cluster_drawings():
        if c.width < 60 or c.height < 60 or c.y0 < top or c.y1 > stop:
            continue
        slanted = 0
        for d in paths:
            if pymupdf.Rect(d["rect"]) in c + (-1, -1, 1, 1):
                for it in d["items"]:
                    if it[0] == "c" or (it[0] == "l" and abs(it[1].x - it[2].x) > 1 and abs(it[1].y - it[2].y) > 1):
                        slanted += 1
        if slanted >= 40:
            out.append(c)
    return out


def figures_of(pdf_path):
    doc = pymupdf.open(pdf_path)
    figs = []
    for pno, page in enumerate(doc):
        lines = lines_of(page)
        rasters = [pymupdf.Rect(i["bbox"]) & page.rect for i in page.get_image_info()]
        rasters = [r for r in rasters if not r.is_empty]
        captions = {}
        for t, r in lines:
            m = CAPTIONS.match(t.upper())
            if m and m.group(1) not in captions:
                captions[m.group(1)] = r.x0
        masks = frame_rects(page, rasters)
        zone = picture_zone(page, lines, rasters) if pno == 0 else None
        if zone:
            # all pictures of the TDS are in the band under the PRODUCT line; other pictures on the page are logos,
            # symbols and the like
            cells = cells_of(page, zone, segments(page))
            if not cells:
                pics = [r for r in rasters if (r & zone).width >= 40 and (r & zone).height >= 40]
                split = captions.get("DRAWING")
                photo = [r for r in pics if split is not None and (r.x0 + r.x1) / 2 < split]
                if not photo and pics:
                    first = min(pics, key=lambda r: r.x0)
                    got = cut(page, first & zone, [first])
                    if got and not line_art(stats(got[0])):
                        photo = [r for r in pics if r.x0 < first.x1 - 5]
                if photo:
                    pr = pymupdf.Rect(photo[0])
                    for r in photo[1:]:
                        pr |= r
                    pr = (pr + (-1, -1, 1, 1)) & zone
                    cells = [pr, pymupdf.Rect(pr.x1 + 0.5, zone.y0, zone.x1, zone.y1)]
                else:
                    whole = render(page, zone)
                    cells = [pymupdf.Rect(zone.x0 + g0 / ZOOM - 2, zone.y0, zone.x0 + g1 / ZOOM + 2, zone.y1) for g0, g1 in white_gaps(whole, 20 * ZOOM)]
                    if len(cells) > 2:
                        cells = [cells[0], pymupdf.Rect(cells[1].x0, zone.y0, cells[-1].x1, zone.y1)]
            mine = []
            for c in cells:
                got = cut(page, c, rasters, masks)
                if got is None:
                    continue
                img, pr = got
                mine.append({"page": pno, "rect": [round(v, 1) for v in pr], "cover": raster_cover(rasters, pr), "stats": stats(img), "img": img, "zone": True})
            leftmost = min(mine, key=lambda f: f["rect"][0]) if mine else None
            for f in mine:
                f["kind"] = classify(f, captions, leftmost)
            figs += mine
            stop = min([r.y0 for t, r in lines if LOGO_AREA.match(t)] + [page.rect.y1 - 60])
            extra = []
            for r in rasters:
                if r.width < 50 or r.height < 50 or r.y1 <= HEAD_END or r.y0 >= stop or max(r.width / r.height, r.height / r.width) > 3.5:
                    continue
                if any((r & pymupdf.Rect(f["rect"])).width * (r & pymupdf.Rect(f["rect"])).height > 0.2 * r.width * r.height for f in mine):
                    continue
                if (r & zone).width * (r & zone).height > 0.2 * r.width * r.height or any(r in e["_r"] for e in extra):
                    continue
                got = cut(page, r + (-1, -1, 1, 1), [r], masks)
                if got is None:
                    continue
                img, pr = got
                extra.append({"page": pno, "rect": [round(v, 1) for v in pr], "cover": 1.0, "stats": stats(img), "img": img, "_r": r})
            for f in extra:
                f["kind"] = "drawing" if line_art(f["stats"]) else "photo"
                f.pop("_r", None)
            figs += extra
            continue
        # pages without that band: every photo of a fair size between the header and the quality part, and line
        # drawings made of lines
        stop = min([r.y0 for t, r in lines if LOGO_AREA.match(t)] + [page.rect.y1 - 60])
        mine = []
        for r in rasters:
            if r.width < 50 or r.height < 50 or r.y1 <= HEAD_END or r.y0 >= stop:
                continue
            if any(r in m["_r"] for m in mine):
                continue
            got = cut(page, r + (-1, -1, 1, 1), [r])
            if got is None:
                continue
            img, pr = got
            mine.append({"page": pno, "rect": [round(v, 1) for v in pr], "cover": 1.0, "stats": stats(img), "img": img, "_r": r})
        for c in line_drawings(page, HEAD_END, stop):
            if any((c & m["_r"]).width * (c & m["_r"]).height > 0.3 * c.width * c.height for m in mine):
                continue
            got = cut(page, c + (-3, -3, 3, 3), [], masks)
            if got is None:
                continue
            img, pr = got
            mine.append({"page": pno, "rect": [round(v, 1) for v in pr], "cover": 0.0, "stats": stats(img), "img": img, "_r": c})
        for f in mine:
            f["kind"] = classify(f, captions, None)
            f.pop("_r", None)
        figs += mine
    return reading_order(figs)


def reading_order(figs):
    """top to bottom, and left to right for pictures side by side"""
    out = []
    for pno in sorted(set(f["page"] for f in figs)):
        rest = sorted((f for f in figs if f["page"] == pno), key=lambda f: f["rect"][1])
        while rest:
            row = [rest.pop(0)]
            y0, y1 = row[0]["rect"][1], row[0]["rect"][3]
            for f in list(rest):
                a, b = f["rect"][1], f["rect"][3]
                if min(b, y1) - max(a, y0) > 0.4 * min(b - a, y1 - y0):
                    row.append(f)
                    rest.remove(f)
            out += sorted(row, key=lambda f: f["rect"][0])
    return out


def encode(img, kind):
    buf = io.BytesIO()
    if kind == "photo":
        img.save(buf, "WEBP", quality=90, method=6)
    else:
        img.save(buf, "WEBP", lossless=True, quality=100, method=6)
    return buf.getvalue()


def main():
    pdf_dir, rec_path, out_dir = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    ov_path = Path(sys.argv[4]) if len(sys.argv) > 4 else Path(__file__).with_name("drawings-overrides.json")
    overrides = json.loads(ov_path.read_text(encoding="utf-8")) if ov_path.exists() else {}
    out_dir.mkdir(parents=True, exist_ok=True)
    recs = json.loads(rec_path.read_text(encoding="utf-8"))
    made = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    index = {}
    for r in recs:
        en = [f for f in r["files"] if f.get("lang") == "EN"]
        if not en:
            continue
        f = en[0]
        p = pdf_dir / (f["id"] + ".pdf")
        if not p.exists():
            print("missing PDF", r["code"], f["name"])
            continue
        ov = overrides.get(r["id"], {})
        figs = figures_of(p)
        for i, k in (ov.get("kind") or {}).items():
            figs[int(i)]["kind"] = k
        if "drop" in ov:
            figs = [x for i, x in enumerate(figs) if i not in ov["drop"]]
        items = []
        for x in figs:
            data = encode(x["img"], x["kind"])
            items.append({"kind": x["kind"], "w": x["img"].width, "h": x["img"].height, "type": "image/webp",
                          "page": x["page"] + 1, "data": base64.b64encode(data).decode("ascii")})
        obj = {"id": r["id"], "code": r["code"], "version": r.get("version", ""), "pdf": f["name"], "file": f["id"],
               "made": made, "figs": items}
        (out_dir / (r["id"] + ".json")).write_text(json.dumps(obj, separators=(",", ":")), encoding="utf-8")
        index[r["id"]] = {"code": r["code"], "n": len(items), "kinds": [x["kind"] for x in items],
                          "bytes": sum(len(x["data"]) * 3 // 4 for x in items), "sizes": [[x["w"], x["h"]] for x in items]}
        print(f'{r["code"]:<22} {len(items)} {" ".join(x["kind"][0] for x in items)}')
    (out_dir / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=0), encoding="utf-8")
    tot = sum(v["bytes"] for v in index.values())
    print(len(index), "data sheets,", sum(v["n"] for v in index.values()), "pictures,", round(tot / 1e6, 1), "MB")


if __name__ == "__main__":
    main()
