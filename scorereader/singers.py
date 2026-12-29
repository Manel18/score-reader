"""Who sings what on a staff: how many each voice of the print is, and which notes each of them has.

A staff carries one voice or two ("S. A."), and each of them can divide. `divide` counts the singers the piece needs so that
no printed note is left out, and `share` gives each of them their notes in a bar."""
from __future__ import annotations

import collections
from typing import NamedTuple

from .model import Event, Measure, Note
from .names import is_solo

MOST = {False: 3, True: 9}  # a voice of the choir, soloists


class Sung(NamedTuple):
    event: Event
    lower: bool = False  # with the lower of the two lines of the staff: the words under it are theirs
    head: Note | None = None  # none: a rest
    # Of three notes on one stem for two voices, the page does not say whose the middle one is. `head` is as if the second
    # singer of the upper voice had it, `other` as if it was for the first one of the lower voice.
    other: Note | None = None


def family(voice: str) -> str:
    return voice.rstrip("0123456789")


def names_on(who: str | None) -> list[str]:
    return who.split("+") if who else []


def _groups(names: list[str]) -> list[int]:
    """How many singers each voice on the staff has, the upper one first."""
    return list(collections.Counter(map(family, names)).values())


def _spread(heads: int, singers: int, low: bool) -> list[int]:
    """Which head each singer has. With fewer notes than singers those in the middle go with the lower ones, or the upper."""
    if heads >= singers: return [*range(singers - 1), heads - 1]
    down = [heads - 1 - (singers - 1 - k) * heads // singers for k in range(singers)]
    return down if low else [heads - 1 - at for at in reversed(down)]


def _split(heads: int, upper: int, lower: int) -> list[tuple[int, int]]:
    """How the heads on one stem go to two voices: the first way is as if a middle one was the upper voice's."""
    ways = [(heads - n, n) for n in range(1, lower + 1) if 1 <= heads - n <= upper]
    return [ways[0], ways[-1]][:len(ways)] if ways else [(min(upper, heads), min(lower, heads))]


def share(m: Measure, names: list[str], low: bool = True) -> list[list[Sung]]:
    """The notes and rests of a bar for each singer of the staff. `low`: where three have two lines, the second sings with the third."""
    size, evs = _groups(names), sorted(m.events, key=lambda e: e.x)
    n, out = len(names), [[] for _ in names]
    if n == 1:
        only_lower = all(e.is_rest for e in evs if 0 in e.voices) and any(e.notes for e in evs)
        return [[Sung(e, only_lower, e.notes[0] if e.notes else None) for e in evs if only_lower in e.voices]]
    if len(size) == 1:
        a, b = (max((len(e.notes) for e in evs if e.voices == (v,)), default=0) for v in (0, 1))
        up = n - max(b, 1) if a > b else max(a, 1) if b > a else n // 2 if low else n - n // 2
        up = min(max(up, 1), n - 1)
    else: up = size[0]
    for e in evs:
        if not e.voices: continue
        heads, first, last = e.notes, 0 if 0 in e.voices else up, n if 1 in e.voices else up
        who = range(first, last)
        if not heads:
            for i in who: out[i].append(Sung(e, i >= up))
        elif len(size) == 1 or len(e.voices) == 1 or len(heads) == 1:
            for i, at in zip(who, _spread(len(heads), len(who), low)): out[i].append(Sung(e, i >= up, heads[at]))
        else:
            ways = []
            for a, b in _split(len(heads), up, n - up):
                ways.append([heads[at] for at in _spread(a, up, True)] + [heads[len(heads) - b + at] for at in _spread(b, n - up, False)])
            for i in who: out[i].append(Sung(e, i >= up, ways[0][i], ways[1][i] if len(ways) > 1 and ways[1][i] is not ways[0][i] else None))
    return out


def _lost(m: Measure, sung: list[list[Sung]]) -> list[Event]:
    """The chords, and the notes of a line of their own, with a note nobody has."""
    key = lambda e, head: (e.at, e.dur, head.midi)
    got = {key(s.event, h) for line in sung for s in line for h in (s.head, s.other) if h}
    return [e for e in m.events if any(key(e, h) not in got for h in e.notes)]


def left_out(m: Measure, sung: list[list[Sung]]) -> bool:
    return bool(_lost(m, sung))


def _write_out(who: str, here: set, printed: dict, need: dict) -> list[str]:
    """The singers of a staff. A plain name stands for all that have no staff of their own beside it; those the print does not
    number go with the last it does."""
    out = []
    for v in names_on(who):
        fam = family(v)
        every = [f"{fam}{n + 1}" for n in range(need[fam])]
        if v == fam and need[fam] > 1: out += [x for x in every if x not in here] or [v]
        else: out += [v] + (every[printed[fam]:] if v == f"{fam}{printed[fam]}" else [])
    return out


def divide(systems: list) -> dict[str, bool]:
    """Writes out the singers of every staff, "soprano1+soprano2+alto" for "S. A.". A voice that divides anywhere (more notes at
    once than it has singers), or that some lines number, is as many people from the first bar to the last; where it does not
    divide they sing the same. The plain name stays where all its numbers have staves of their own beside it. Answers, for each
    staff so written, what `share` calls `low`."""
    named = [{v for who in row for v in names_on(who)} for _, row in systems]
    printed: dict[str, int] = {}  # the last number of each voice
    for v in {v for here in named for v in here}:
        n = int(v[len(family(v)):] or 1)
        printed[family(v)] = max(printed.get(family(v), 1), n if is_solo(v) or v == family(v) else max(n, 2))
    need = dict(printed)
    for (sy, row), here in zip(systems, named):
        for i, who in enumerate(row):
            if not who: continue
            both = [family(names_on(who)[0]), family(names_on(who)[-1])]
            most = 2 if both[0] != both[1] else MOST[is_solo(who)]
            for m in sy.measures[i]:
                while True:
                    now = _write_out(who, here, printed, need)
                    # "S. 1" is one person when there is an "S. 2": a chord there is asked about. And a bar that does not add up was
                    # read wrong somewhere: it may say that a voice divides, not that it does in three.
                    more = {both[v] for e in _lost(m, share(m, now)) for v in e.voices}
                    more = {fam for fam in more if need[fam] < (most if m.ok else 2) and (f"{fam}{need[fam]}" if need[fam] > 1 else fam) in now}
                    if not more: break
                    for fam in more: need[fam] += 1
    for (_, row), here in zip(systems, named): row[:] = ["+".join(_write_out(who, here, printed, need)) if who else who for who in row]
    pairs = collections.defaultdict(collections.Counter)
    for sy, row in systems:
        for who, ms in zip(row, sy.measures):
            if who: pairs[who].update(e.voices for m in ms for e in m.events if len(e.notes) > 1 and len(e.voices) == 1)
    return {who: seen[(1,)] >= seen[(0,)] for who, seen in pairs.items()}
