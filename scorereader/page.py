"""Everything on one page of the PDF: signs, words, lines, beams and curves, each with its place in points."""
from __future__ import annotations

import re

from .glyphs import ANY_MUSIC, HYPHENS, QUIET, SMUFL, SPECIAL, SPECIALS, TABLES, TUPLET_FONT, norm_code, strip_subset
from .model import Glyph, Seg, Token


class PageData:
    def __init__(self):
        self.glyphs: list[Glyph] = []
        self.tokens: list[Token] = []
        self.h: list[Seg] = []
        self.v: list[Seg] = []
        self.strokes: list = []  # (xa, ya, xb, yb, width as the PDF says it)
        self.beams: list = []  # (x0, x1, y at x0, y at x1, thickness)
        self.curves: list = []  # (x0, y0, x1, y1, ymid)
        self.special: list[Glyph] = []
        self.tuplets: list[Glyph] = []
        self.beats: list = []  # (quarters, x, y) of each small note in a text, as in "q = 92"
        self.beat_text: list[Token] = []  # the rest of such a text, where it is all in one font
        self.unknown: list = []  # (code, x, y): characters of a music font that no table names


BEATS = {"h": 2.0, "q": 1.0, "e": 0.5, "\uf068": 2.0, "\uf071": 1.0, "\uf065": 0.5, "\ueca3": 2.0, "\ueca5": 1.0, "\ueca7": 0.5, "\ue1d5": 1.0}
ELISION = "\u203f"  # the small arc that joins two words sung on one note
ARCS = (ELISION, "\u035c", "\u0361")


def once(tokens: list[Token]) -> list[Token]:
    """Some programs print a word twice in the same place."""
    out: list[Token] = []
    seen: dict = {}
    for t in tokens:
        twins = seen.setdefault(t.text, [])
        if any(abs(o.x0 - t.x0) < 0.2 * t.size and abs(o.y - t.y) < 0.2 * t.size for o in twins): continue
        twins.append(t)
        out.append(t)
    return out


def join_elisions(tokens: list[Token]) -> list[Token]:
    """"cu", arc, "A" is one syllable: "cu\u203fA"."""
    gone = set()
    for arc in sorted([t for t in tokens if t.text in ARCS], key=lambda t: t.x0):
        near = [t for t in tokens if id(t) not in gone and t.text not in ARCS + HYPHENS and abs(t.y - arc.y) < 0.35 * arc.size]
        before = min((t for t in near if abs(arc.x0 - t.x1) < 0.5 * arc.size), key=lambda t: abs(arc.x0 - t.x1), default=None)
        after = min((t for t in near if t is not before and abs(t.x0 - arc.x1) < 0.6 * arc.size), key=lambda t: abs(t.x0 - arc.x1), default=None)
        if before is None or after is None: continue
        before.text += ELISION + after.text
        before.x1 = after.x1
        gone.add(id(after))
    return [t for t in tokens if id(t) not in gone and t.text not in ARCS]


def drawn_bow(pts) -> tuple | None:
    """Some versions of Finale draw a tie, or a dashed one, as a shape of many straight pieces. It is a curve when every
    corner lies on one bow; then these are its two ends and the height of its middle."""
    (x0, y0), (x1, y1) = min(pts), max(pts)
    width = x1 - x0
    middle = [y for x, y in pts if abs(x - (x0 + x1) / 2) < 0.15 * width]
    if width < 8 or not middle: return None
    bend = sum(middle) / len(middle) - (y0 + y1) / 2
    if not 0.8 < abs(bend) < 0.4 * width or abs(y1 - y0) > 0.3 * width: return None
    on_it = lambda x, y: abs(y0 + (y1 - y0) * (x - x0) / width + bend * 4 * (x - x0) * (x1 - x) / width ** 2 - y) < 0.35 * abs(bend) + 0.3
    return (x0, y0, x1, y1, sum(middle) / len(middle)) if all(on_it(*p) for p in pts) else None


def extract_page(page, plan) -> PageData:
    pd = PageData()
    width = page.rect.width
    raw = page.get_text("rawdict", flags=0)
    for b in raw["blocks"]:
        for l in b.get("lines", []):
            if abs(l.get("dir", (1, 0))[1]) > 0.1: continue  # rotated text
            for s in l["spans"]:
                if s["bbox"][2] < 0 or s["bbox"][0] > width: continue  # InDesign leaves what hangs off the page in the PDF
                fn = strip_subset(s["font"])
                table, mode, _ = plan.get(fn, (None, "latin", None))
                if table is not None or ANY_MUSIC.search(fn):
                    chars = s["chars"]
                    pd.beats += [(BEATS[c["c"]] * (1.5 if after and after["c"] == "." else 1), c["origin"][0], c["origin"][1])
                                 for c, after in zip(chars, chars[1:] + [None]) if c["c"] in BEATS]
                    if table is None and "text" in fn.lower():  # "q=112" whole in one of these fonts
                        pd.beat_text += [Token(c["c"], c["bbox"][0], c["bbox"][2], c["origin"][1], s["size"], fn) for c in chars if c["c"] in "=0123456789"]
                if table is not None and table != "special":
                    for c, after in zip(chars, chars[1:] + [None]):
                        code = norm_code(ord(c["c"]), mode)
                        if c["c"] == "f" and after and after["c"] == "i" and after["bbox"][0] == after["bbox"][2]: code = 0xDE  # one character "fi", taken apart on the way
                        if code == 0x20: continue
                        kind = TABLES[table].get(code)
                        bb = c["bbox"]
                        if kind: pd.glyphs.append(Glyph(kind, c["origin"][0], c["origin"][1], bb[2] - bb[0], s["size"]))
                        elif code not in QUIET[table]: pd.unknown.append((code, c["origin"][0], c["origin"][1]))
                elif table == "special" or SPECIAL.match(fn):
                    for c in s["chars"]:
                        code = norm_code(ord(c["c"]), mode)
                        bb = c["bbox"]
                        if code in SPECIALS: pd.glyphs.append(Glyph(SPECIALS[code], c["origin"][0], c["origin"][1], bb[2] - bb[0], s["size"]))
                        else: pd.special.append(Glyph("special%02x" % code, c["origin"][0], c["origin"][1], bb[2] - bb[0], s["size"]))
                elif TUPLET_FONT.match(fn):
                    for c in s["chars"]:
                        if c["c"] in "3567": pd.tuplets.append(Glyph("tuplet" + c["c"], (c["bbox"][0] + c["bbox"][2]) / 2, c["origin"][1], 0, s["size"]))
                        elif c["c"] == "$": pd.glyphs.append(Glyph("segno", c["origin"][0], c["origin"][1], c["bbox"][2] - c["bbox"][0], s["size"]))
                        elif c["c"] == "_": pd.tokens.append(Token(ELISION, c["bbox"][0], c["bbox"][2], c["origin"][1], s["size"], fn))
                elif ANY_MUSIC.search(fn):  # a music font there is no table for; MuseScore prints these two from its text font
                    for c in s["chars"]:
                        if (kind := SMUFL.get(ord(c["c"]))) in ("segno", "coda"): pd.glyphs.append(Glyph(kind, c["origin"][0], c["origin"][1], c["bbox"][2] - c["bbox"][0], s["size"]))
                else:
                    cur = None
                    for c in s["chars"]:
                        ch = c["c"]
                        bb = c["bbox"]
                        if ch.isspace() or ch == "\u00a0":
                            cur = None
                            continue
                        if cur is not None and bb[0] - cur.x1 < 0.25 * s["size"] and ch not in HYPHENS + ("_",) and cur.text not in HYPHENS:
                            cur.text += ch
                            cur.x1 = bb[2]
                        else:
                            cur = Token(ch, bb[0], bb[2], c["origin"][1], s["size"], fn)
                            pd.tokens.append(cur)
    for g in page.get_drawings():
        if g["rect"].x1 < 0 or g["rect"].x0 > width: continue
        w = g.get("width") or 0
        items = g["items"]
        kinds = "".join(i[0] for i in items)
        if g["type"] in ("s", "fs") and "c" not in kinds:
            for it in items:
                if it[0] == "l": pd.strokes.append((it[1].x, it[1].y, it[2].x, it[2].y, w))
                elif it[0] == "re":
                    r = it[1]
                    for seg in ((r.x0, r.y0, r.x1, r.y0), (r.x0, r.y1, r.x1, r.y1), (r.x0, r.y0, r.x0, r.y1), (r.x1, r.y0, r.x1, r.y1)):
                        pd.strokes.append(seg + (w,))
        if g["type"] in ("f", "fs") and "c" in kinds and len(items) <= 8:
            r = g["rect"]
            if r.width < 1.6 and r.height > 4 * r.width and r.height > 4:
                pd.strokes.append(((r.x0 + r.x1) / 2, r.y0, (r.x0 + r.x1) / 2, r.y1, -r.width)); continue
            if r.height < 1.2 and r.width > 4 * r.height and r.width > 4:
                pd.strokes.append((r.x0, (r.y0 + r.y1) / 2, r.x1, (r.y0 + r.y1) / 2, -r.height)); continue
        if g["type"] in ("f", "fs") and "c" not in kinds:
            # A filled shape with straight sides: a thin one is a line, a slanted or thicker one a beam.
            pts = []
            for it in items:
                if it[0] == "l": pts += [(it[1].x, it[1].y), (it[2].x, it[2].y)]
                elif it[0] == "re":
                    r = it[1]; pts += [(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1)]
                elif it[0] == "qu":
                    q = it[1]; pts += [(q.ul.x, q.ul.y), (q.ur.x, q.ur.y), (q.lr.x, q.lr.y), (q.ll.x, q.ll.y)]
            bow = drawn_bow(pts) if len(items) > 6 and set(kinds) == {"l"} else None
            if bow: pd.curves.append(bow)
            if len(pts) >= 4 and len(items) <= 6:
                xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
                x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
                left = [p[1] for p in pts if p[0] - x0 < 0.05]
                right = [p[1] for p in pts if x1 - p[0] < 0.05]
                if x1 - x0 < 1.6 and y1 - y0 > 3 * (x1 - x0):
                    pd.strokes.append(((x0 + x1) / 2, y0, (x0 + x1) / 2, y1, -(x1 - x0)))  # negative: already in points
                elif y1 - y0 < 1.2 and x1 - x0 > 3 * (y1 - y0) and max(left) - min(left) < 1.2:
                    pd.strokes.append((x0, (y0 + y1) / 2, x1, (y0 + y1) / 2, -(y1 - y0)))
                elif x1 - x0 > 2 and left and right:
                    th = max(max(left) - min(left), max(right) - min(right))
                    if 0.8 < th < 6: pd.beams.append((x0, x1, sum(left) / len(left), sum(right) / len(right), th))
        if "c" in kinds:
            pts = [(p.x, p.y) for it in items for p in it[1:] if hasattr(p, "x")]
            if pts:
                a = min(pts, key=lambda p: p[0]); b2 = max(pts, key=lambda p: p[0])
                ymid = sorted(p[1] for p in pts)[len(pts) // 2]
                if b2[0] - a[0] > 3: pd.curves.append((a[0], a[1], b2[0], b2[1], ymid))
    pd.tokens = join_elisions(once(pd.tokens))
    return pd


def printed_tempo(pd: PageData) -> int | None:
    """Quarters a minute from "q = 92" or "q. = 60": a small note, then the number on the same line of text."""
    for quarters, x, y in pd.beats:
        after = "".join(t.text for t in sorted((t for t in pd.tokens + pd.beat_text if abs(t.y - y) < 0.4 * t.size and x < t.x1 and t.x0 < x + 6 * t.size), key=lambda t: t.x0))
        m = re.match(r"^\D{0,2}?(\.?)=+(?:c\.?|ca\.?)?(\d{2,3})", after)
        dotted = bool(m) and (m[1] == "." or any(g.kind == "dot" and 0 < g.x - x < 12 and abs(g.y - y) < 4 for g in pd.glyphs))
        value = round(int(m[2]) * quarters * (1.5 if dotted else 1)) if m else 0
        if 30 <= value <= 260: return value
    return None


def sort_strokes(pd: PageData, factor: float, sp: float):
    """Lines and beams from the raw strokes. `factor` turns the PDF's stroke widths into points (Qt writes them unscaled)."""
    for (xa, ya, xb, yb, w) in pd.strokes:
        w = -w if w < 0 else w * factor
        if abs(ya - yb) < 0.35 and abs(xa - xb) > 0.8:
            pd.h.append(Seg(min(xa, xb), (ya + yb) / 2, max(xa, xb), (ya + yb) / 2, w))
            if w > 0.3 * sp: pd.beams.append((min(xa, xb), max(xa, xb), ya, yb, w))
        elif abs(xa - xb) < 0.35 and abs(ya - yb) > 0.8:
            pd.v.append(Seg((xa + xb) / 2, min(ya, yb), (xa + xb) / 2, max(ya, yb), w))
        elif w > 0.3 * sp and abs(xa - xb) > 2 and abs(ya - yb) < abs(xa - xb):  # a slanted thick stroke: a beam
            if xa > xb: xa, ya, xb, yb = xb, yb, xa, ya
            pd.beams.append((xa, xb, ya, yb, w))
