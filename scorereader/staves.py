"""Staves, the systems they form, and their barlines.

A staff has five lines, or one where nothing has a pitch: the choir speaks or claps, or it is somebody's percussion. Many
change from one to the other in the middle of a line. Such a staff has the height of five lines all the same, around the
one that is printed, so that everything else is measured in the same way (`Staff.single` says where)."""
from __future__ import annotations

import collections

from .model import Seg, Staff, System
from .page import PageData, sort_strokes


def find_staves(pd, pno, page_width):
    best = max((staves_by(pd, pno, page_width, near) for near in (False, True)), key=len)
    best = sorted(best + staves_of_one_line(pd, pno, best, page_width), key=lambda s: s.top)
    finish_strokes(pd, best, page_width)
    return best


def staves_by(pd: PageData, pno: int, page_width: float, near: bool) -> list[Staff]:
    long = [Seg(min(xa, xb), (ya + yb) / 2, max(xa, xb), (ya + yb) / 2, w) for (xa, ya, xb, yb, w) in pd.strokes
            if abs(ya - yb) < 0.35 and abs(xa - xb) > 0.04 * page_width]
    rows, run = {}, []
    if not near:
        for s in long: rows.setdefault(round(s.y0 * 4) / 4, []).append(s)
    for s in (sorted(long, key=lambda s: s.y0) + [None]) if near else []:
        if run and (s is None or s.y0 - run[-1].y0 > 0.12):
            rows[run[len(run) // 2].y0] = run; run = []
        if s is not None: run.append(s)
    lines = []
    for y in sorted(rows):  # some programs draw a staff line bar by bar: join the pieces
        segs = sorted(rows[y], key=lambda s: s.x0)
        cur = [segs[0].x0, segs[0].x1, abs(segs[0].w)]
        for s in segs[1:]:
            if s.x0 <= cur[1] + 2: cur[1] = max(cur[1], s.x1)
            else: lines.append((y, cur[0], cur[1], cur[2])); cur = [s.x0, s.x1, abs(s.w)]
        lines.append((y, cur[0], cur[1], cur[2]))
    lines = [l for l in lines if l[2] - l[1] > 0.2 * page_width]
    merged = []
    for l in sorted(lines):
        if merged and abs(merged[-1][0] - l[0]) < 0.3 and abs(merged[-1][1] - l[1]) < 3 and abs(merged[-1][2] - l[2]) < 3: continue
        merged.append(l)
    lines = merged
    staves, used = [], set()
    for i in range(len(lines)):
        if i in used: continue
        group = [i]
        for j in range(i + 1, len(lines)):
            if j in used: continue
            if abs(lines[j][1] - lines[i][1]) > 3 or abs(lines[j][2] - lines[i][2]) > 3: continue
            gap = lines[j][0] - lines[group[-1]][0]
            if len(group) == 1:
                if 1.8 <= gap <= 12: group.append(j)
                elif gap > 12: break
            else:
                first_gap = lines[group[1]][0] - lines[group[0]][0]
                if abs(gap - first_gap) < 0.08 * first_gap + 0.15: group.append(j)
                elif gap > first_gap * 1.3: break
            if len(group) == 5: break
        if len(group) == 5:
            used.update(group)
            ys = [lines[k][0] for k in group]
            staves.append(Staff(pno, ys, lines[i][1], lines[i][2], (ys[4] - ys[0]) / 4))
    staves.sort(key=lambda s: s.top)
    pd.found_lines = getattr(pd, 'found_lines', []) + lines
    return staves


def _joined(runs, gap: float) -> list[tuple[float, float]]:
    out: list = []
    for a, b in sorted(runs):
        if out and a <= out[-1][1] + gap: out[-1] = (out[-1][0], max(out[-1][1], b))
        else: out.append((a, b))
    return out


def _both(a, b) -> list[tuple[float, float]]:
    """Where two lists of stretches are both there."""
    return [(max(p, r), min(q, s)) for p, q in a for r, s in b if min(q, s) > max(p, r)]


def staves_of_one_line(pd: PageData, pno: int, staves: list[Staff], page_width: float) -> list[Staff]:
    """Staves with one line for some or all of the way, told by what stands around the line: the other four for a stretch of it,
    or, where there is nothing above or below, the clef of what has no pitch, or notes."""
    sizes = sorted(g.size for g in pd.glyphs if g.kind.startswith("head"))
    sp = sorted(st.sp for st in staves)[len(staves) // 2] if staves else sizes[len(sizes) // 2] / 4 if sizes else 0  # a music font is as big as a staff
    if not sp: return []
    flat = [((ya + yb) / 2, min(xa, xb), max(xa, xb)) for xa, ya, xb, yb, _ in pd.strokes if abs(ya - yb) < 0.35 and abs(xa - xb) > 1.5 * sp]
    at = lambda y: _joined([(a, b) for h, a, b in flat if abs(h - y) < 0.15 * sp], 2)
    length = lambda runs: sum(b - a for a, b in runs)
    out: list[Staff] = []
    for y in sorted({h for h, _, _ in flat}):
        for x0, x1 in at(y):
            inside = lambda st: st.top - 0.5 * sp < y < st.bottom + 0.5 * sp and st.x0 < x1 and x0 < st.x1
            if x1 - x0 < 0.2 * page_width or any(map(inside, staves + out)): continue
            around = [_both([(x0, x1)], at(y + k * sp)) for k in (-2, -1, 1, 2)]
            five = [(x0, x1)]
            for runs in around: five = [(a, b) for a, b in _both(five, runs) if b - a > 1.5 * sp]
            if max(length(around[1]), length(around[2])) > length(five) + 0.1 * (x1 - x0): continue  # not the middle one of five
            if not five and not _unpitched(pd, y, x0, x1, sp): continue
            edges = [x0] + [x for run in five for x in run] + [x1]
            single = [(a, b) for a, b in zip(edges[::2], edges[1::2]) if b - a > sp]
            out.append(Staff(pno, [y + k * sp for k in (-2, -1, 0, 1, 2)], x0, x1, sp, single=single))
    return out


def _unpitched(pd: PageData, y: float, x0: float, x1: float, sp: float) -> bool:
    on = [g for g in pd.glyphs if x0 - 1 < g.x < x1 + 1 and abs(g.y - y) < 1.3 * sp]
    return any(g.kind == "clef_none" and g.x < x0 + 6 * sp for g in on) or sum(g.kind.startswith("head") and abs(g.y - y) < 0.6 * sp for g in on) > 1


def whole_line(st: Staff) -> bool:
    """Nowhere on it are there five lines."""
    return sum(b - a for a, b in st.single) > st.x1 - st.x0 - 2 * st.sp


def finish_strokes(pd, staves, page_width):
    if not staves: return
    sp = sorted(st.sp for st in staves)[len(staves) // 2]
    ws = sorted(l[3] for l in pd.found_lines if any(abs(l[0] - y) < 0.3 for st in staves for y in st.lines))
    line_w = ws[len(ws) // 2] if ws else 0
    sort_strokes(pd, (0.1 * sp / line_w) if line_w > 0.22 * sp else 1.0, sp)


def group_systems(pd: PageData, staves: list[Staff], pno: int) -> list[System]:
    """Staves joined by a line down their left side belong together."""
    parent = list(range(len(staves)))
    def find(i):
        while parent[i] != i: i = parent[i]
        return i
    for i in range(len(staves) - 1):
        a, b = staves[i], staves[i + 1]
        if abs(a.x0 - b.x0) > 3 * a.sp and abs(a.x1 - b.x1) > 3 * a.sp: continue
        if any(s.y0 <= a.bottom + 0.3 * a.sp and s.y1 >= b.top - 0.3 * a.sp and a.x0 - 3 * a.sp <= s.x0 <= a.x1 + a.sp for s in pd.v):
            parent[find(i + 1)] = find(i)
    groups = collections.OrderedDict()
    for i, s in enumerate(staves): groups.setdefault(find(i), []).append(s)
    out = []
    for g in groups.values():
        for k, s in enumerate(g): s.index = k
        out.append(System(pno, g))
    return out


def _across(st: Staff, x: float) -> list[tuple[float, float]]:
    """From where to where a barline may go at x: from the top line to the bottom one, and a space to each side of a single line."""
    return [(st.top, st.bottom)] + ([(st.lines[1], st.lines[3])] if any(a - st.sp < x < b + st.sp for a, b in st.single) else [])


def find_barlines(pd: PageData, system: System, heads=()) -> None:
    """A barline is a line across a staff from its top line to its bottom line (it may run on to other staves), with no
    notehead at either end, on every staff of the system that goes so far. Old-music editions draw them between the staves instead."""
    per_staff = []
    for st in system.staves:
        tol = 0.2 * st.sp
        xs = []
        for s in pd.v:
            if not (st.x0 - 1 <= s.x0 <= st.x1 + 1) or not any(s.y0 <= top + tol and s.y1 >= bottom - tol for top, bottom in _across(st, s.x0)): continue
            ends = [end for o in system.staves for end in _across(o, s.x0)]
            on_top = any(abs(s.y0 - top) < tol for top, _ in ends)
            on_bottom = any(abs(s.y1 - bottom) < tol for _, bottom in ends)
            if not (on_top or on_bottom): continue
            if not (on_top and on_bottom) and any(-0.3 * st.sp < s.x0 - h.x < 1.7 * st.sp and min(abs(h.y - s.y0), abs(h.y - s.y1)) < 0.7 * st.sp for h in heads): continue
            xs.append((s.x0, s.w))
        per_staff.append((st, xs))
    base, sp = system.longest, system.staves[0].sp
    groups = []
    for x, w in sorted(next(xs for st, xs in per_staff if st is base)):
        if groups and x - groups[-1][-1][0] < 1.6 * sp: groups[-1].append((x, w))
        else: groups.append([(x, w)])
    bars = []
    for c in groups:
        xa, xb = c[0][0], c[-1][0]
        if all(any(xa - sp <= x <= xb + sp for x, _ in xs) for st, xs in per_staff if st is not base and st.x0 + sp < xb and xa < st.x1 - sp):
            thick = any(w > 0.25 * sp for _, w in c)
            n = len({round(x) for x, _ in c})
            bars.append(((xa + xb) / 2, xa, xb, "final" if thick and n >= 2 else "double" if n >= 2 else "single"))
    if len(system.staves) > 1:
        a, b = system.staves[0], system.staves[1]
        tol = 0.25 * sp
        between = sorted(s.x0 for s in pd.v if abs(s.y0 - a.bottom) < tol and abs(s.y1 - b.top) < tol)
        extra = [x for x in between if not any(abs(x - bar[0]) < 1.6 * sp for bar in bars)]
        if len(extra) >= 2:
            bars += [(x, x, x, "between") for x in extra]
            bars.sort()
    system.bar_xs = bars


def staff_of(systems: list[System], x: float, y: float, reach=5.5):
    """The staff a sign at (x, y) sits on: the nearest one, within `reach` spaces above or below it."""
    best = None
    for sy in systems:
        for st in sy.staves:
            if not (st.x0 - 2 * st.sp <= x <= st.x1 + 2 * st.sp): continue
            d = 0 if st.top <= y <= st.bottom else min(abs(y - st.top), abs(y - st.bottom))
            if d <= reach * st.sp and (best is None or d < best[0]): best = (d, sy, st)
    return (best[1], best[2]) if best else (None, None)
