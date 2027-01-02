"""One system: clefs, keys, notes with their stems, rests and bars."""
from __future__ import annotations

import collections
import re
from fractions import Fraction as F

from .model import CLEF_BOTTOM, DUR, FLAT_ORDER, SEMITONES, SHARP_ORDER, Event, Measure, Note, Score, Staff, System
from .order import read_order
from .page import PageData
from .staves import find_barlines, find_staves, group_systems, staff_of
from .words import read_ties, read_words

JUMPS = re.compile(r"\bD\.? ?C\.?\b|\bD\.? ?S\.?\b|\bal Fine\b|\bal Coda\b|\bCoda\b|\bFine\b")
ALTER = {"sharp": 1, "flat": -1, "natural": 0, "dsharp": 2, "dflat": -2}


def read_page(score: Score, pd: PageData, pno: int, page_width: float, state: dict) -> list[System]:
    """`state` carries the key and the clef of each staff from one line, and one page, to the next."""
    staves = find_staves(pd, pno, page_width)
    systems = group_systems(pd, staves, pno)
    by_staff, alone = collections.defaultdict(list), []
    for g in pd.glyphs:
        _, st = staff_of(systems, g.x, g.y)
        if st is not None: by_staff[id(st)].append(g)
        elif g.kind.startswith("head"): alone.append(g)
    if len(alone) > 2:  # notes, and no staff under them: music that was not read. One or two may be an explanation.
        ys = sorted(g.y for g in alone)
        score.unread[pno + 1] = 1 + sum(b - a > 1.5 * alone[0].size for a, b in zip(ys, ys[1:]))
    heads = [g for g in pd.glyphs if g.kind.startswith("head")]
    for sy in systems: find_barlines(pd, sy, heads)
    state["head_w"] = head_width(pd, staves, by_staff, ("head_black", "head_half")) or state.get("head_w", 1.25)
    state["cross_w"] = head_width(pd, staves, by_staff, ("head_x", "head_xhalf")) or state.get("cross_w")
    if JUMPS.search(" ".join(t.text for t in pd.tokens)) or any(g.kind in ("segno", "coda") for g in pd.glyphs): score.flags.add("jumps")
    if any(g.kind in ("head_x", "head_xhalf") for g in pd.glyphs): score.flags.add("cross-heads")
    for before, sy, next_ in zip([None] + systems, systems, systems[1:] + [None]):
        if before: sy.after = max(before.staves[-1].bottom, before.staves[-1].words_y)
        if next_: sy.until = next_.staves[0].top
        read_system(score, pd, sy, by_staff, state)
        read_order(score, pd, sy, before)
    return systems


def head_width(pd: PageData, staves, by_staff, kinds) -> float | None:
    """How far right of a notehead's left edge an up-stem sits, in staff spaces, measured on this page."""
    offs = collections.Counter()
    for st in staves:
        for h in by_staff[id(st)]:
            if h.kind not in kinds: continue
            for s in pd.v:
                if s.y1 - s.y0 < 2 * st.sp or s.w > 0.5 * st.sp: continue
                if abs(s.y1 - h.y) < 0.6 * st.sp or abs(s.y0 - h.y) < 0.6 * st.sp:
                    d = (s.x0 - h.x) / st.sp
                    if 0.6 < d < 2.0: offs[round(d * 20) / 20] += 1
    return offs.most_common(1)[0][0] if offs else None


def read_system(score: Score, pd: PageData, sy: System, by_staff, state: dict):
    head_w = state["head_w"]
    edges, kinds = bar_edges(sy, by_staff)
    sy.measures = []
    left, sp0 = sy.longest.x0, sy.staves[0].sp
    for t in pd.tokens:  # the bar number printed at the start of the line
        if re.fullmatch(r"\d{1,3}", t.text) and left - 4 * sp0 < t.x0 < left + 5 * sp0 and sy.staves[0].top - 6 * sp0 < t.y < sy.staves[0].top - 0.5 * sp0:
            sy.printed_number = int(t.text)
    for st in sy.staves:
        near = [t for t in pd.tokens if t.x1 < st.x0 + 1 and st.top - 2 * st.sp < t.y < st.bottom + 3 * st.sp and t.x0 > st.x0 - 140]
        st.label = " ".join(t.text for t in sorted(near, key=lambda t: (round(t.y / 4), t.x0)))
    for si, st in enumerate(sy.staves):
        glyphs = sorted(by_staff[id(st)], key=lambda g: g.x)
        ms = [Measure(edges[i], edges[i + 1], end_bar=kinds[i] if i < len(kinds) else "single") for i in range(len(edges) - 1)]
        read_staff(score, pd, sy, si, glyphs, ms, head_w, state)
        sy.measures.append(ms)
    if sy.repeats: score.flags.add("repeats")
    if any(re.fullmatch(r"[12]\.", t.text) and any(st.top - 6 * st.sp < t.y < st.top for st in sy.staves) for t in pd.tokens): score.flags.add("endings")
    read_words(score, pd, sy, head_w)
    read_ties(pd, sy, head_w)
    sy.tuplets = [(g.x, g.y) for g in pd.tuplets] + [((t.x0 + t.x1) / 2, t.y) for t in pd.tokens if t.text in ("3", "6") and t.size < 2.6 * sp0]
    sy.beams = pd.beams
    sy.level = [s for s in pd.h if s.x1 - s.x0 < 14 * sp0]


def bar_edges(sy: System, by_staff) -> tuple[list, list]:
    """Where each bar of the line begins and ends, and what kind of barline closes it."""
    left, right, sp = sy.longest.x0, sy.longest.x1, sy.staves[0].sp
    bars = [b for b in sy.bar_xs if b[0] > left + 2 * sp]
    edges = [left] + [b[0] for b in bars]
    if not bars or right - edges[-1] > 4 * sp: edges.append(right)  # the line ends without a barline
    kinds = [b[3] for b in bars] + ["open"]
    if len(edges) > 2 and edges[1] - edges[0] < 14 * sp:  # a first barline right after the clef: no bar before it
        within = [(g, st) for st in sy.staves for g in by_staff[id(st)] if edges[0] < g.x < edges[1]]
        music = any(g.kind.startswith(("head", "rest")) and g.x < edges[1] - 0.2 * sp for g, _ in within)
        counted = any(g.kind.startswith("digit") and g.y < st.top - 0.3 * st.sp for g, st in within)
        if not music and not counted: edges.pop(0); kinds.pop(0)
    return edges, kinds


def read_staff(score: Score, pd: PageData, sy: System, si: int, glyphs: list, ms: list[Measure], head_w: float, state: dict):
    st = sy.staves[si]
    me = (len(sy.staves), si)
    where = f"p{sy.page + 1} staff {si + 1}"
    st.times = read_times(st, glyphs)
    glyphs = without_range(st, glyphs, ms)
    clefs = [g for g in glyphs if g.kind.startswith("clef")]
    first = next((g for g in clefs if g.x < st.x0 + 6 * st.sp), None)
    kinds = [(g.x, clef_of(pd, st, g, glyphs)) for g in clefs]
    pitched = [kind for _, kind in kinds if kind != "clef_none"]
    spoken = lambda x: any(a - 0.5 * st.sp < x < b for a, b in st.single) or next((kind for at, kind in reversed(kinds) if at < x), None) == "clef_none"
    if first is not None and first.kind != "clef_none": st.clef = kinds[clefs.index(first)][1]
    elif first is not None and pitched: st.clef = pitched[0]  # it begins without a pitch: the clef it goes on with
    else: st.clef = state.setdefault("clef", {}).get(me)
    if st.clef is None and first is None: score.problem("no-clef", where)
    st.clef = st.clef or "clef_g"
    state.setdefault("clef", {})[me] = st.clef
    keys = state.setdefault("key", {})
    accs = [g for g in glyphs if g.kind in ("sharp", "flat", "natural")]
    heads = [g for g in glyphs if g.kind.startswith("head")]
    st.key = read_key(st, first, accs, heads) if first is not None and first.kind != "clef_none" else keys.get(me, 0)
    keys[me] = st.key
    dots = [g for g in glyphs if g.kind == "dot"]
    # Repeat signs: two dots beside a barline that is not a plain one, in the two middle spaces. They lengthen no note.
    level = lambda d: round(st.pos(d.y)) if abs(st.pos(d.y) - round(st.pos(d.y))) < 0.25 else None
    beside = [d for d in dots if level(d) in (3, 5) and any(abs(d.x - b[0]) < 2.2 * st.sp and b[3] not in ("single", "between") for b in sy.bar_xs)]
    repeats = [d for d in beside if any(abs(d.x - o.x) < 0.2 * st.sp and level(o) != level(d) for o in beside)]
    sy.repeats += len(repeats)
    dots = [d for d in dots if d not in repeats]
    events = notes_of(pd, sy, st, glyphs, heads, dots, head_w, state["cross_w"] or head_w)
    for g in glyphs:
        if not g.kind.startswith("rest"): continue
        nd = sum(1 for d in dots if not d.used and 0 < d.x - (g.x + 0.6 * st.sp) < 1.8 * st.sp and abs(d.y - g.y) < 1.3 * st.sp)
        events.append(Event(x=g.x, dur=DUR[g.kind] * (F(3, 2) if nd == 1 else 1), kind=g.kind, dots=nd, y=g.y))
    for m in ms:  # slashes, one for each beat: the singer improvises. Among notes nobody knows how long they are.
        slashes = [g for g in glyphs if g.kind == "slash" and m.x0 <= g.x < m.x1 and st.top - st.sp < g.y < st.bottom + st.sp]
        if any(m.x0 <= e.x < m.x1 for e in events): m.unknown += [("slash", g.x, g.y) for g in slashes]
        elif len(slashes) > 1: events.append(Event(x=(m.x0 + m.x1) / 2, dur=DUR["rest_1"], kind="rest_1", y=(st.top + st.bottom) / 2, improvise=True))
    for e in events: e.spoken = spoken(e.x)
    for m in ms: m.spoken = spoken(m.x0 + 0.5 * (m.x1 - m.x0)) and all(e.spoken for e in events if m.x0 <= e.x < m.x1)
    signs = [g for g in accs if not g.used] + [g for g in glyphs if g.kind in ("dsharp", "dflat")]
    changes = key_changes(st, ms, signs, [e.x for e in events], heads)
    if changes:
        score.flags.add("key-change")
        keys[me] = changes[-1][1]
    pitches(score, st, ms, events, signs, changes, [(x, kind) for (x, kind), g in zip(kinds, clefs) if g is not first and kind != "clef_none"], where)
    above = [g for g in glyphs if g.kind.startswith("digit") and g.y < st.top - 0.3 * st.sp]
    for m in ms:  # a rest of several bars: a number over a thick bar
        number = sorted([g for g in above if m.x0 < g.x < m.x1], key=lambda g: g.x) if not m.events else []
        if number: m.multirest = int("".join(g.kind[5:] for g in number))
        elif not m.events and (m.x0 > st.x1 - st.sp or m.x1 < st.x0 + st.sp): m.multirest = 1  # no staff here: the voice rests
    # A sharp, flat or natural that no note took: often an editor's suggestion printed above the note. Never guess.
    for a in signs:
        if a.used or not (ms and ms[0].x0 < a.x < ms[-1].x1): continue
        score.stats["loose_accidentals"] = score.stats.get("loose_accidentals", 0) + 1
        for m in ms:
            if m.x0 <= a.x < m.x1: m.loose.append((a.kind, a.x, a.y))
    for code, x, y in pd.unknown:
        if st.top - 0.5 * st.sp <= y <= st.bottom + 0.5 * st.sp:
            for m in ms:
                if m.x0 <= x < m.x1: m.unknown.append((code, x, y))
    for g in glyphs:
        if g.kind == "fermata":
            e = min((e for e in events if abs(e.x - g.x) < 2.5 * st.sp), key=lambda e: abs(e.x - g.x), default=None)
            if e: e.fermata = True
        elif g.kind == "breath":
            e = max((e for e in events if e.x < g.x), key=lambda e: e.x, default=None)
            if e: e.breath = True
    for d in dots:  # as before, beside a barline drawn like any other
        if not d.used and level(d) in (3, 5) and any(abs(d.x - b[0]) < 2.2 * st.sp for b in sy.bar_xs): sy.repeats += 1


def without_range(st: Staff, glyphs: list, ms: list[Measure]) -> list:
    """Notes printed before the first time signature show how high and low the voice goes: they and their signs are not sung."""
    start = next((x for x, _ in st.times if ms and x < ms[0].x1), None)
    heads = [g for g in glyphs if g.kind.startswith("head")]
    if start is None or not any(start < g.x < ms[0].x1 for g in glyphs if g.kind.startswith(("head", "rest"))): return glyphs
    shown = [h for h in heads if h.x < start]
    return [g for g in glyphs if g not in shown and not (g.kind in ("sharp", "flat", "natural") and any(0 < h.x - g.x < 2.5 * st.sp and abs(h.y - g.y) < 0.3 * st.sp for h in shown))]


def clef_of(pd: PageData, st: Staff, clef, glyphs) -> str:
    """The clef at the start of the line, and its little 8."""
    clef.used = True
    if clef.kind != "clef_g": return clef.kind
    below = lambda x, y: abs(x - clef.x - 0.8 * st.sp) < 2.2 * st.sp and st.bottom + 0.3 * st.sp < y < st.bottom + 4.5 * st.sp
    eight = (any(below(g.x, g.y) for g in pd.special) or any(t.text == "8" and below(t.x0, t.y) for t in pd.tokens)
             or any(g.kind == "digit8" and below(g.x, g.y) for g in glyphs))
    return "clef_g8" if eight else "clef_g"


def read_key(st: Staff, clef, accs, heads) -> int:
    """The run of sharps or flats straight after the clef, in the order every key follows."""
    sp, run, last = st.sp, [], clef.x + 2.2 * st.sp
    for g in accs:
        if g.x <= clef.x: continue
        if g.x - last > 2.6 * sp or g.kind == "natural" or (run and g.kind != run[0].kind): break
        run.append(g)
        last = g.x
    order = SHARP_ORDER if run and run[0].kind == "sharp" else FLAT_ORDER
    good = []
    for k, g in enumerate(run):
        if k < 7 and (CLEF_BOTTOM[st.clef] + round(st.pos(g.y))) % 7 == order[k]: good.append(g)
        else: break
    while good:  # the last may be the first note's own sign
        g = good[-1]
        if any(0 < h.x - g.x < 2.2 * sp and round(st.pos(h.y)) == round(st.pos(g.y)) for h in heads): good.pop()
        else: break
    for g in good: g.used = True
    return len(good) * (1 if good and good[0].kind == "sharp" else -1)


def _once(heads: list, sp: float) -> list:
    """From the top, and one that is printed twice in the same place, for two voices, only once."""
    out: list = []
    for h in sorted(heads, key=lambda g: g.y):
        if not any(abs(h.y - o.y) < 0.25 * sp and abs(h.x - o.x) < 0.5 * sp for o in out): out.append(h)
    return out


def notes_of(pd: PageData, sy: System, st: Staff, glyphs, heads, dots, head_w: float, cross_w: float) -> list[Event]:
    """Every notehead with its stem, flags, beams and dots; the heads on one stem are one event."""
    sp = st.sp
    wide = lambda h: cross_w if h.kind.startswith("head_x") else head_w
    stems = [s for s in pd.v if st.top - 9 * sp <= s.y1 and s.y0 <= st.bottom + 9 * sp and s.y1 - s.y0 > 1.8 * sp and s.w < 0.5 * sp]
    flags = [g for g in glyphs if g.kind.startswith("flag")]
    chords, loose = {}, []
    for h in heads:
        found = {}
        for s in stems if h.kind != "head_whole" else ():
            if not (s.y0 - 0.6 * sp <= h.y <= s.y1 + 0.6 * sp): continue
            dl = abs(s.x0 - h.x) / sp
            dr = abs(s.x0 - (h.x + wide(h) * sp)) / sp
            if min(dl, dr) > 0.22: continue
            if abs(s.y0 - st.top) < 0.2 * sp and abs(s.y1 - st.bottom) < 0.2 * sp and any(abs(s.x0 - b[0]) < 0.3 for b in sy.bar_xs): continue
            side = 1 if dr < dl else -1
            if side not in found or min(dl, dr) < found[side][0]: found[side] = (min(dl, dr), s)
        if not found: loose.append(h)
        # A stem on each side going opposite ways: two voices on one note, kept once for each.
        for side, (_, s) in found.items(): chords.setdefault(id(s), (s, []))[1].append((h, side))
    out: list[Event] = []
    up = {k: sum(h.y - s.y0 - (s.y1 - h.y) for h, _ in hs) > 0 for k, (s, hs) in chords.items()}
    own = {id(h): k for k, (_, hs) in chords.items() for h, side in hs if (side == 1) == up[k]}  # a stem up is at the right of its head
    for k, (s, hs) in chords.items():
        # The heads of quick notes touch, and the stem between two of them is at the edge of both. Across the stem from the rest
        # of its chord is only a head that has no stem of its own.
        hs = _once([h for h, side in hs if (side == 1) == up[k] or own.get(id(h), k) == k] or [h for h, _ in hs], sp)
        mean = sum(h.y for h in hs) / len(hs)
        stem = 1 if up[k] else -1
        tip = s.y0 if stem == 1 else s.y1
        dur, beams = DUR[hs[0].kind], 0
        if hs[0].kind in ("head_black", "head_x"):
            beams = max(flags_at(flags, s, tip, sp), beams_at(pd, s, tip, stem, hs, sp))
            dur = F(1, 2 ** beams)
        e = Event(x=s.x0 - wide(hs[0]) * sp if stem == 1 else s.x0, dur=dur, stem=stem, kind=hs[0].kind, beams=beams, y=mean, stem_x=s.x0, tip=tip)
        e.heads = hs
        out.append(e)
    whole, same = None, False  # two voices when only one of them has a dot
    for h in sorted(loose, key=lambda g: g.x):  # without a stem: those at one place are one chord
        dotted = any(0 < d.x - (h.x + head_w * sp) < 2.0 * sp and abs(d.y - h.y) < 0.75 * sp for d in dots)
        beside = whole is not None and h.kind == "head_whole" and h.x - whole.x < 2.3 * sp and any(abs(h.y - o.y) < 0.75 * sp for o in whole.heads)
        if whole is not None and (abs(whole.x - h.x) < 0.5 * sp or beside) and whole.kind == h.kind and same == dotted: whole.heads.append(h)
        else:
            whole = Event(x=h.x, dur=DUR[h.kind], kind=h.kind, y=h.y)
            whole.heads, same = [h], dotted
            out.append(whole)
    for e in out:
        e.heads = _once(e.heads, sp)
        e.y = sum(h.y for h in e.heads) / len(e.heads)
    for d in dots:
        # A dot right above or below a note makes it short; it does not lengthen the note before.
        if any(abs(d.x - h.x - 0.5 * head_w * sp) < 0.3 * sp and 0.8 * sp < abs(d.y - h.y) < 1.9 * sp and not any(0.3 * sp < h.x - o.x < (1.9 if o.kind == "head_whole" else head_w + 0.25) * sp for o in heads) for h in heads): continue
        near = []  # the notes it may belong to: how far off its height, and where they end
        for e in out:
            right = max(h.x for h in e.heads) + head_w * sp
            off = min(abs(d.y - h.y) for h in e.heads)
            # two voices a step apart stand side by side, and the dots of both come after them
            past = max((o.x + head_w * sp for o in heads if 0.5 * sp < o.x + head_w * sp - right < 1.9 * sp and abs(o.y - e.y) < 2.2 * sp), default=right)
            if off < 0.75 * sp and 0 < d.x - right and d.x - past < 2.0 * sp: near.append((off, right, e))
        near = [n for n in near if n[0] < min(near, key=lambda n: n[0])[0] + 0.2 * sp]
        for off, right, e in near:
            if right > max(n[1] for n in near) - 0.5 * sp:
                e.dots = max(e.dots, 1 + sum(1 for o in dots if o is not d and 0 < o.x - d.x < 1.2 * sp and abs(o.y - d.y) < 0.2 * sp))
                d.used = True
    for e in out:
        e.dur *= F(3, 2) if e.dots == 1 else F(7, 4) if e.dots >= 2 else 1
    return out


def flags_at(flags, stem, tip: float, sp: float) -> int:
    n = 0
    for f in flags:
        if abs(f.x - stem.x0) < 0.5 * sp and abs(f.y - tip) < 1.6 * sp:
            n = max(n, 2 if "16" in f.kind else 1)
            f.used = True
    return n


def beams_at(pd: PageData, stem, tip: float, up: int, heads, sp: float) -> int:
    n = 0
    lo, hi = (tip - 0.8 * sp, tip + 2.6 * sp) if up == 1 else (tip - 2.6 * sp, tip + 0.8 * sp)
    for (x0, x1, y0, y1, _) in pd.beams:
        if not (x0 - 0.25 * sp <= stem.x0 <= x1 + 0.25 * sp): continue
        t = 0 if x1 == x0 else min(1, max(0, (stem.x0 - x0) / (x1 - x0)))
        y = y0 + (y1 - y0) * t
        if lo <= y <= hi and not (heads[0].y - 0.4 * sp < y < heads[-1].y + 0.4 * sp): n += 1
    return n


def read_times(st: Staff, glyphs) -> list:
    """Time signatures: two numbers one above the other, or the C signs."""
    digits = sorted([g for g in glyphs if g.kind.startswith("digit") and st.top - 0.5 * st.sp <= g.y <= st.bottom + 0.5 * st.sp], key=lambda g: g.x)
    times, columns = [], []
    for g in digits:
        if columns and abs(g.x - columns[-1][0].x) < 2.4 * st.sp: columns[-1].append(g)
        else: columns.append([g])
    for c in columns:
        upper = sorted([g for g in c if st.pos(g.y) > 4], key=lambda g: g.x)
        lower = sorted([g for g in c if st.pos(g.y) <= 4], key=lambda g: g.x)
        if not (upper and lower): continue
        num, den = (int("".join(g.kind[5:] for g in part)) for part in (upper, lower))
        if den in (1, 2, 4, 8, 16) and 0 < num <= 32: times.append((c[0].x, (num, den)))
    for g in glyphs:
        if g.kind in ("common", "cut") and st.top <= g.y <= st.bottom: times.append((g.x, (4, 4) if g.kind == "common" else (2, 2)))
    return sorted(times)


def key_changes(st: Staff, ms: list[Measure], signs, xs: list[float], heads) -> list[tuple[float, int]]:
    """A new key in the middle of a line: sharps, flats or naturals straight after a barline, before any note, in the
    order every key follows (the old key's naturals first). At the end of a line it announces the next one."""
    sp, out, now = st.sp, [], st.key
    for m in ms[1:] + ([Measure(ms[-1].x1, st.x1 + 1)] if ms else []):
        first = min([x for x in xs if x > m.x0 - 0.2 * sp] + [m.x1])
        run = sorted([a for a in signs if not a.used and a.kind in ("sharp", "flat", "natural") and m.x0 - 0.5 * sp < a.x < min(first - 0.3 * sp, m.x0 + 16 * sp)
                      and -1 <= st.pos(a.y) <= 10], key=lambda a: a.x)
        if not run or run[0].x - m.x0 > 5 * sp: continue
        old = [a for a in run if a.kind == "natural"]
        new = [a for a in run if a.kind != "natural"]
        if len({a.kind for a in new}) > 1: continue
        order = SHARP_ORDER if new and new[0].kind == "sharp" else FLAT_ORDER
        if not all(k < 7 and (CLEF_BOTTOM[st.clef] + round(st.pos(a.y))) % 7 == order[k] for k, a in enumerate(new)): continue
        if not new and len(old) != abs(now): continue
        if all(any(0 < h.x - a.x < 3.6 * sp and abs(st.pos(h.y) - st.pos(a.y)) < 0.6 for h in heads) for a in run): continue  # each belongs to a note
        now = len(new) * (1 if new and new[0].kind == "sharp" else -1)
        out.append((m.x0 - 0.5 * sp, now))
        for a in run: a.used = True
    return out


def in_key(letter: int, key: int) -> int:
    if key > 0: return 1 if letter in SHARP_ORDER[:key] else 0
    return -1 if key < 0 and letter in FLAT_ORDER[:-key] else 0


def pitches(score: Score, st: Staff, ms: list[Measure], events: list[Event], signs, changes, clefs, where: str):
    """Puts the events into their bars, and gives each head its pitch: from the clef, the key and the signs so far in the bar."""
    sp = st.sp
    for m in ms:
        m.events = sorted([e for e in events if m.x0 - 0.2 * sp <= e.x < m.x1 - 0.2 * sp], key=lambda e: (e.x, e.y))
        m.key = st.key
        for x, k in changes:
            if x <= m.x0 + 0.1: m.key = k
        carried: dict[int, int] = {}
        for e in m.events:
            clef = st.clef
            for x, kind in clefs:
                if x < e.x: clef = kind
            if e.spoken and e.heads:  # as if on the middle line, whatever is printed
                step, h = CLEF_BOTTOM[st.clef] + 4, e.heads[0]
                e.notes.append(Note(step, 0, 12 * (step // 7 + 1) + SEMITONES[step % 7], h.x, h.y))
                continue
            for h in e.heads:
                exact = st.pos(h.y)
                place = round(exact)
                if abs(exact - place) > 0.3: score.problem("head-off-line", where, f"{exact:.2f}")
                step = CLEF_BOTTOM.get(clef, 30) + place
                letter = step % 7
                acc = None
                for a in signs:
                    if 0 < h.x - a.x < 3.6 * sp and abs(st.pos(a.y) - exact) < 0.6 and m.x0 <= a.x and (acc is None or a.x > acc.x): acc = a
                if acc is not None:
                    acc.used = True
                    carried[step] = ALTER[acc.kind]
                alter = carried.get(step, in_key(letter, m.key))
                e.notes.append(Note(step, alter, 12 * (step // 7 + 1) + SEMITONES[letter] + alter, h.x, h.y, acc.kind if acc else None))
