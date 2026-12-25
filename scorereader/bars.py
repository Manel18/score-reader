"""The whole piece: bars in order, the metre in force, the voices of a staff, and whether each bar adds up."""
from __future__ import annotations

import collections
from fractions import Fraction as F

from .model import Measure, Score, Staff, System
from .words import carries_on


def voices_of(m: Measure, want: F | None, st: Staff):
    """Gives every note and rest of the bar its voice(s) and its place in time. One voice if the bar then adds up;
    otherwise two, told apart by stem direction (up: the upper voice) and by which of them is free."""
    sp = st.sp
    evs = m.events
    for e in evs: e.voices = (); e.at = None
    total = sum((e.dur for e in evs), F(0))
    cols = []
    for e in evs:
        if cols and e.x - cols[-1][0].x < 0.75 * sp: cols[-1].append(e)
        else: cols.append([e])
    crowded = any(len(c) > 1 for c in cols)
    if not crowded and (want is None or total <= want):
        at = F(0)
        for e in evs: e.at = at; e.voices = (0, 1); at += e.dur
        m.total, m.totals, m.two = at, (at, at), False
        return
    t = [F(0), F(0)]
    def give(e, v):
        e.at = t[v]; e.voices = (v,); t[v] += e.dur
    def both(e):
        e.at = t[0]; e.voices = (0, 1); t[0] += e.dur; t[1] += e.dur
    for c in cols:
        if len(c) == 1:
            e = c[0]
            if t[0] != t[1]: give(e, 0 if t[0] < t[1] else 1)  # whoever is free
            elif e.is_rest:
                p = st.pos(e.y)  # a rest for one voice sits high or low; in the middle it is for both
                if e.kind == "rest_1" or 2.5 <= p <= 5.5: both(e)
                else: give(e, 0 if p > 5.5 else 1)
            elif len(e.notes) >= 2 or not e.stem: both(e)
            else: give(e, 0 if e.stem == 1 else 1)
            continue
        ups = sorted([e for e in c if e.stem == 1], key=lambda e: e.y)
        downs = sorted([e for e in c if e.stem == -1], key=lambda e: e.y)
        taken = [ups[0] if ups else None, downs[-1] if downs else None]
        for e in sorted(c, key=lambda e: e.y):
            if e in taken: continue
            if taken[0] is None and (taken[1] is None or e.y < taken[1].y): taken[0] = e
            elif taken[1] is None: taken[1] = e
        for v in (0, 1):
            if taken[v] is not None: give(taken[v], v)
    m.totals = (t[0], t[1])
    m.total = max(t)
    m.two = True


def try_tuplets(sy: System, m: Measure, st: Staff, want: F) -> bool:
    """A bar that is too long and has a small 3: the notes under that 3 take two thirds of their time. Kept only if
    the bar then adds up."""
    sp = st.sp
    marks = [(x, y) for (x, y) in sy.tuplets if m.x0 < x < m.x1 and st.top - 7 * sp < y < st.bottom + 7 * sp]
    if not marks: return False
    before = [(e, e.dur) for e in m.events]
    for (x, y) in sorted(marks):
        group = None
        # under a bracket: the short level lines either side of the number
        side = [s for s in sy.level if abs(s.y0 - y + 0.4 * sp) < 1.3 * sp and s.x1 > x - 9 * sp and s.x0 < x + 9 * sp and s.x1 - s.x0 < 12 * sp
                and (s.x1 < x + 0.5 * sp or s.x0 > x - 0.5 * sp)]
        if any(s.x1 < x + 0.5 * sp for s in side) and any(s.x0 > x - 0.5 * sp for s in side):
            bx0 = min(s.x0 for s in side); bx1 = max(s.x1 for s in side)
            g = [e for e in m.events if bx0 - 0.6 * sp <= e.x <= bx1 + 0.3 * sp and not e.tuplet]
            if len(g) >= 2: group = g
        if group is None:  # on a beam
            for (bx0, bx1, by0, by1, th) in sy.beams:
                if bx0 - sp <= x <= bx1 + sp and min(abs(y - by0), abs(y - by1)) < 3.5 * sp:
                    g = [e for e in m.events if e.stem_x is not None and bx0 - 0.3 * sp <= e.stem_x <= bx1 + 0.3 * sp and not e.tuplet
                         and min(abs(e.tip - by0), abs(e.tip - by1)) < 3 * sp]
                    if len(g) >= 2 and (group is None or len(g) < len(group)): group = g
        if group is None:
            near = sorted([e for e in m.events if not e.tuplet], key=lambda e: abs(e.x + 0.6 * sp - x))[:3]
            if len(near) == 3: group = near
        if group:
            for e in group: e.tuplet = True; e.dur *= F(2, 3)
    voices_of(m, want, st)
    if all(t == want for t in m.totals): return True
    for e, d in before: e.dur = d; e.tuplet = False
    voices_of(m, want, st)
    return False


def finish(score: Score):
    """Bar numbers, the metre in force, the voices, whether each bar adds up and whether the staves agree."""
    time = None
    number = 0
    stats = collections.Counter()
    score.stats["staves_per_system"] = dict(collections.Counter(len(sy.staves) for sy in score.systems))
    carry_tie = {}
    last_printed = 0
    first_bar = True
    prev_end = "single"; prev_partial = None
    for sy in score.systems:
        if not sy.measures: continue
        nm = len(sy.measures[0])
        if sy.printed_number is not None and sy.printed_number > last_printed and abs(sy.printed_number - number - 1) < 40:
            stats["numbered_lines"] += 1
            if sy.printed_number != number + 1: stats["number_mismatch"] += 1; sy.number_off = sy.printed_number - number - 1
            number = sy.printed_number - 1  # trust the print: a wrong count must not run on
            last_printed = sy.printed_number
        for mi in range(nm):
            number += 1
            pending = None
            for si, st in enumerate(sy.staves):
                m = sy.measures[si][mi]
                for tx, t in st.times:
                    if m.x0 - 0.5 * st.sp <= tx < m.x1 - 0.5 * st.sp:
                        if tx <= min((e.x for e in m.events), default=m.x1): time = t; m.new_time = True
                        else: pending = t  # after the notes: it announces the next line
            want = F(time[0] * 4, time[1]) if time else None
            row = []
            for si, st in enumerate(sy.staves):
                m = sy.measures[si][mi]
                m.number = number
                m.time = time
                if len(m.events) == 1 and m.events[0].kind == "rest_1" and want:
                    m.events[0].dur = want; m.events[0].full_bar_rest = True
                voices_of(m, want, st)
                if want is not None and m.events and sum((e.dur for e in m.events), F(0)) > want and any(t != want for t in m.totals):
                    try_tuplets(sy, m, st, want)
                row.append(m)
            if any(m.multirest for m in row): number += max(m.multirest for m in row) - 1
            # A bar is right when every voice fills it. A short bar that every staff agrees on is an upbeat or a bar
            # split by a repeat or a line end: reported apart, not as an error.
            filled = [m for m in row if m.events]
            agreed = len({t for m in filled for t in m.totals}) == 1 if filled else False
            for si, m in enumerate(row):
                stats["bars"] += 1
                if not m.events:
                    if m.multirest: stats["multirest"] += 1; m.why = "multirest"
                    else: m.ok = False; m.why = "empty"; stats["empty"] += 1
                elif want is None:
                    m.ok = False; m.why = "no-time"; stats["no_time"] += 1
                elif all(t == want for t in m.totals):
                    stats["ok"] += 1
                elif agreed and m.totals[0] < want and (len(filled) > 1 or len(row) == 1) and (
                        first_bar or prev_end != "single" or m.end_bar not in ("single", "between") or (mi == nm - 1 and sy is score.systems[-1])
                        or prev_partial is not None):
                    m.why = "partial"; stats["partial"] += 1
                else:
                    m.ok = False
                    m.why = "short" if m.total < want else "long"
                    stats[m.why] += 1
                if m.two: stats["two_voice_bars"] += 1
                if any(len(e.notes) > 1 for e in m.events): stats["chord_bars"] += 1
                if any(len(e.notes) > 2 for e in m.events): stats["three_note_bars"] += 1
                if any(e.tuplet for e in m.events): stats["tuplet_bars"] += 1
            # Notes sounding together stand one above the other: the same moment must be the same place across staves.
            if want is not None and len(filled) > 1 and all(m.ok for m in filled):
                sp = sy.staves[0].sp
                by_t = collections.defaultdict(list)
                for m in filled:
                    for e in m.events:
                        if e.at is not None and not e.full_bar_rest: by_t[e.at].append(e.x)
                ts = sorted(by_t)
                bad = any(max(by_t[a]) > min(by_t[b]) + 0.3 * sp for a, b in zip(ts, ts[1:])) or any(max(xs) - min(xs) > 2.6 * sp for xs in by_t.values())
                stats["aligned_checked"] += len(filled)
                if bad:
                    stats["misaligned"] += len(filled)
                    for m in filled: m.why = m.why or "misaligned"
            if first_bar and filled and all(m.why == "partial" for m in filled): number = 0  # an upbeat is not bar 1
            if filled: first_bar = False
            # the bar after a short one may be its other half (a bar cut in two by a double bar or a repeat)
            was_partial = bool(filled) and all(m.why == "partial" for m in filled)
            prev_partial = filled[0].totals[0] if was_partial and prev_partial is None else None
            prev_end = row[0].end_bar
            if pending: time = pending
        # ties that run over the end of the line
        for si, st in enumerate(sy.staves):
            key = (len(sy.staves), si)
            evs = [e for m in sy.measures[si] for e in m.events if not e.is_rest]
            prev = carry_tie.get(key)
            if prev is not None and evs:
                same = [p for p in prev.notes if any(q.midi == p.midi for q in evs[0].notes)]
                if same and evs[0].syllable is not None: evs[0].tie_or_word = True
                if evs[0].syllable is None or carries_on(prev.syllable, evs[0].syllable):
                    for p in same: p.tie_to_next = True
            carry_tie[key] = evs[-1] if (st.open_tie and evs) else None
    score.stats.update(stats)
    score.stats["measures"] = number
