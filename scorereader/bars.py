"""The whole piece: bars in order, the metre in force, the voices of a staff, and whether each bar adds up."""
from __future__ import annotations

import collections
from fractions import Fraction as F

from .model import Measure, Score, Staff, System
from .words import carries_on


def voices_of(m: Measure, want: F | None, st: Staff):
    """Gives every note and rest of the bar its voice(s) and its place in time. Two voices only where two things stand at one
    place, told apart by stem direction (up: the upper voice) and by which of them is free."""
    sp = st.sp
    evs = m.events
    for e in evs: e.voices = (); e.at = None
    cols = []
    for e in evs:
        if cols and e.x - cols[-1][0].x < 0.75 * sp: cols[-1].append(e)
        else: cols.append([e])
    too_long = want is not None and sum((e.dur for e in evs), F(0)) > want
    # Side by side, a step apart, or a rest of the whole bar among notes. A bar that is only too long was read wrong.
    beside = any(b.x - a.x < 2.7 * sp and a.stem * b.stem < 1 and not (a.is_rest or b.is_rest) for a, b in zip(evs, evs[1:])) or any(e.kind == "rest_1" for e in evs)
    if all(len(c) == 1 for c in cols) and not (too_long and beside):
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


def fill_both(m: Measure, want: F, st: Staff) -> bool:
    """Shares the notes of a bar out again when `voices_of` left one of the two voices short: the one way in which both
    fill the bar and what stands further right sounds later. Most often a note printed once is for both, or the two
    voices stand side by side because they are a step apart. False, and nothing changed, when there is no such way."""
    sp, evs = st.sp, sorted(m.events, key=lambda e: e.x)
    whole = [e for e in evs if e.kind == "rest_1"]
    if len(whole) == 1 and len(evs) > 1 and sum((e.dur for e in evs if e is not whole[0]), F(0)) == want:
        # one voice is silent for the whole bar, and its rest stands in the middle of the other's notes
        rest, others, p = whole[0], [e for e in evs if e is not whole[0]], st.pos(whole[0].y)
        if all(b.x - a.x > 0.75 * sp for a, b in zip(others, others[1:])):
            silent = 1 if p < 5 else 0 if p > 7 else 1 if sum(e.stem for e in others) >= 0 else 0
            rest.dur, rest.at, rest.voices, rest.full_bar_rest, at = want, F(0), (silent,), True, F(0)
            for e in others: e.at, e.voices, at = at, (1 - silent,), at + e.dur
            m.total, m.totals, m.two = want, (want, want), True
            return True
    if len(evs) > 24: return False
    best: list = [None, 99.0]

    def odd(e, voices) -> float:
        """How unlikely it is that these voices sing it."""
        if len(voices) == 2: return 0.0 if len(e.notes) > 1 or not e.stem else 0.3
        if e.is_rest:
            p = st.pos(e.y)
            return 0.5 if 2.5 <= p <= 5.5 else 0.0 if (p > 5.5) == (voices[0] == 0) else 2.0
        return (0.2 if not e.stem else 0.0 if (e.stem == 1) == (voices[0] == 0) else 2.0) + 0.5 * (len(e.notes) > 1)

    def share(i: int, t: tuple, last: F, cost: float, given: list):
        if cost >= best[1]: return
        if i == len(evs):
            if t == (want, want): best[:] = [list(given), cost]
            return
        e, gap = evs[i], evs[i].x - evs[i - 1].x if i else 99.0
        for voices in ((0,), (1,), (0, 1)):
            at = t[voices[0]]
            if at != min(t) or (len(voices) == 2 and t[0] != t[1]) or at + e.dur > want: continue
            if at < last or (at > last and gap < 0.75 * sp): continue
            if at == last and gap > 0.75 * sp and (gap > 2.3 * sp or e.is_rest or evs[i - 1].is_rest or e.stem * evs[i - 1].stem > 0): continue
            now = tuple(t[v] + (e.dur if v in voices else 0) for v in (0, 1))
            share(i + 1, now, at, cost + odd(e, voices), given + [(at, voices)])

    share(0, (F(0), F(0)), F(-1), 0.0, [])
    if best[0] is None: return False
    for e, (at, voices) in zip(evs, best[0]): e.at, e.voices = at, voices
    m.total, m.totals, m.two = want, (want, want), any(len(voices) == 1 for _, voices in best[0])
    return True


def try_tuplets(sy: System, m: Measure, st: Staff, want: F, own: bool, fill: bool) -> bool:
    """A bar that is too long and has a small 3: the notes under that 3 take two thirds of their time. Kept only if
    the bar then adds up. `own`: of two voices, a 3 above the staff is the upper one's alone, and one below the lower one's.
    `fill`: the notes may be shared out again."""
    sp = st.sp
    off = lambda y: max(st.top - y, y - st.bottom)
    marks = [(x, y) for (x, y) in sy.tuplets if m.x0 < x < m.x1 and off(y) < 7 * sp]
    # of two on the same side one is the next staff's
    marks = [(x, y) for x, y in marks if not any(abs(x - x2) < 2 * sp and (y < st.top) == (y2 < st.top) and off(y2) < off(y) - 0.5 * sp for x2, y2 in marks)]
    if not marks: return False
    before = [(e, e.dur) for e in m.events]
    unclear = []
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
            others = False
            for (bx0, bx1, by0, by1, th) in sy.beams:
                if bx0 - sp <= x <= bx1 + sp and min(abs(y - by0), abs(y - by1)) < 3.5 * sp:
                    g = [e for e in m.events if e.stem_x is not None and bx0 - 0.3 * sp <= e.stem_x <= bx1 + 0.3 * sp and not e.tuplet
                         and min(abs(e.tip - by0), abs(e.tip - by1)) < 3 * sp]
                    if len(g) >= 2 and (group is None or len(g) < len(group)): group = g
                    others = others or not any(e.stem_x is not None and min(abs(e.tip - by0), abs(e.tip - by1)) < 3 * sp for e in m.events)
            if group is None and others: continue  # on a beam of the next staff
        if group is None: unclear.append((x, y))
        if group and own: group = [e for e in group if e.stem == (1 if y < (st.top + st.bottom) / 2 else -1)]
        if group:
            for e in group: e.tuplet = True; e.dur *= F(2, 3)
    for x, y in unclear:  # the notes on either side of it that make a whole beat, or half or two of them
        free = [e for e in m.events if not e.tuplet and (not own or not e.stem or e.stem == (1 if y < st.top else -1))]
        runs = [free[i:j] for i in range(len(free)) for j in range(i + 2, min(i + 7, len(free) + 1))]
        runs = [r for r in runs if sum(e.dur for e in r) in (F(3, 4), F(3, 2), F(3)) and abs((r[0].x + r[-1].x) / 2 + 0.6 * sp - x) < 2.5 * sp]
        for e in min(runs, key=lambda r: abs((r[0].x + r[-1].x) / 2 + 0.6 * sp - x), default=[]): e.tuplet = True; e.dur *= F(2, 3)
    voices_of(m, want, st)
    if all(t == want for t in m.totals) or (fill and m.two and fill_both(m, want, st)): return True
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
                if want is not None and any(t != want for t in m.totals) and sum((e.dur for e in m.events), F(0)) > want:
                    if not any(try_tuplets(sy, m, st, want, own, fill) for fill in (False, True) for own in (m.two, not m.two)) and m.two: fill_both(m, want, st)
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
            for prev in carry_tie.get(key, []) if evs else []:
                # Two voices may start the line together: the same note is the one it is held into.
                into = next((e for e in evs if e.x - evs[0].x < 0.75 * st.sp and any(q.midi == p.midi for q in e.notes for p in prev.notes)), None)
                if into is None: continue
                if into.syllable is not None: into.tie_or_word = True
                if into.syllable is None or carries_on(prev.syllable, into.syllable):
                    for p in prev.notes:
                        if any(q.midi == p.midi for q in into.notes): p.tie_to_next = True
            carry_tie[key] = st.open_ties
    score.stats.update(stats)
    score.stats["measures"] = number
