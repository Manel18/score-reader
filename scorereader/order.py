"""In which order the bars are sung: repeats, endings, and the jumps back and forward, each at its bar.

`read_order` finds the signs of one line and ties each to an edge between two bars (0: where the first bar of the line
begins). `settle` puts them on the bars of the whole piece, and says where they make no sense together."""
from __future__ import annotations

import collections
import re

from .model import Score, Sign, System
from .page import PageData

SEGNO, CODA = "\u00a7", "\u2295"  # how the two signs stand in a line of text
BACK = re.compile(rf"\W*(?:(?P<dc>D\.? ?C\b\.?|(?i:da capo)\b)|D\.? ?(?:S\b|{SEGNO})\.?|(?i:(?:dal|al|ao|do|to) (?:segno\b|{SEGNO})))[ .,]*(?P<rest>.*)")
TO_CODA = re.compile(rf"(?i)(?:.*[ ,])?(?:to|al|alla|a la|à|ao) ?(?:coda|{CODA})[ .)\]]*(?:coda|{CODA})?[ .)\]]*")
CODA_HERE = re.compile(rf"(?i)[ (\[]*(?:{CODA} ?)?coda(?: ?{CODA})?[ .:)\]]*")
FINE = re.compile(r"\W*(?:(?i:fine)|Fim|FIM)\W*")
TIMES = re.compile(r"[(\[]?\d(?!\d)[.:ªaº)]*(?:[-\u2013,&e/+]?\d(?!\d)[.:ªaº)]*)*")  # "1.", "1.2.", "1.-3.", "1, 2", "1ª e 2ª"


def times_of(text: str) -> tuple:
    """(1, 2, 3) from "1.-3." at the start of a text."""
    found = TIMES.match(text)
    out: list[int] = []
    for dash, n in re.findall(r"([-\u2013]?)(\d)", found[0]) if found else ():
        out += range(out[-1] + 1, int(n) + 1) if dash and out else [int(n)]
    return tuple(out) if 0 not in out and out == sorted(set(out)) else ()


def read_order(score: Score, pd: PageData, sy: System, before: System | None):
    edges = [m.x0 for m in sy.measures[0]] + [sy.measures[0][-1].x1]
    first = [min([e.x for ms in sy.measures for e in ms[k].events] + [x1]) for k, x1 in enumerate(edges[1:])]  # note or rest of each bar
    lines = phrases(pd, sy, before, edges)
    sy.signs = repeats(pd, sy, edges) + endings(pd, sy, edges, first, lines) + jumps(score, sy, edges, first, lines)
    kinds = {s.kind for s in sy.signs}
    if kinds & {"start", "end"}: score.flags.add("repeats")
    if "ending" in kinds: score.flags.add("endings")


def repeats(pd: PageData, sy: System, edges: list) -> list[Sign]:
    """Two dots in the middle spaces beside a barline: after it they open a repeat, before it they close one."""
    sp, beside, notes = sy.staves[0].sp, collections.defaultdict(set), collections.Counter()
    for i, st in enumerate(sy.staves):
        dots = [g for g in pd.glyphs if g.kind in ("dot", "repeat_dot") and st.x0 - sp < g.x < st.x1 + 3 * sp and st.top < g.y < st.bottom]
        upper, lower = ([d for d in dots if abs(st.pos(d.y) - space) < 0.4] for space in (5, 3))
        for d in upper:
            if not any(abs(d.x - o.x) < 0.2 * sp for o in lower): continue
            off = lambda b: max(b[1] - d.x, d.x - b[2])
            bar = min(sy.bar_xs, key=off, default=None)
            if bar is None or off(bar) > 2.2 * sp: bar = (min(x for x in edges + [d.x + sp] if x > d.x),) * 3 + ("",)  # a barline that was not found
            beside[bar, d.x > bar[0]].add(i)
            notes[bar, d.x > bar[0]] += any(h.kind.startswith("head") and 0 < d.x - h.x < 2.8 * sp and abs(h.y - d.y) < 0.8 * sp for h in pd.glyphs)
    out = []
    for (bar, after), staves in beside.items():
        half = 2 * len(staves) > len(sy.staves)
        if notes[bar, after] == len(staves) or not (half or bar[3] in ("double", "final")): continue  # two notes with a dot
        at = min(range(len(edges)), key=lambda k: abs(edges[k] - bar[0]))
        out.append(Sign("start" if after else "end", at, sure=half and bar[3] != ""))
    return out


def phrases(pd: PageData, sy: System, before: System | None, edges: list) -> list:
    """The text around the staves, line by line as it is read, with the segno and the coda in it: lists of tokens."""
    top, bottom, sp = sy.staves[0].top, sy.staves[-1].bottom, sy.staves[0].sp
    start = max(top - 12 * sp, (top + before.staves[-1].bottom) / 2 if before else 0)
    end = min(bottom + 14 * sp, (bottom + sy.until) / 2)
    signs = [(SEGNO if g.kind == "segno" else CODA, g.x, g.x + g.w, g.y, None) for g in pd.glyphs if g.kind in ("segno", "coda")]
    texts = [(t.text, t.x0, t.x1, t.y, (t.font, round(t.size))) for t in pd.tokens]
    out: list = []
    for t in sorted(signs + texts, key=lambda t: t[1]):
        if not (start < t[3] < end and sy.longest.x0 - 3 * sp < t[2] and t[1] < sy.longest.x1 + 3 * sp): continue
        for line in out:
            o = line[-1]
            size = (t[4] or o[4] or (0, 2 * sp))[1]
            if None in (t[4], o[4]) and any(o[2] - 0.5 * sp < x < t[1] + 0.5 * sp for x in edges): continue  # "D.S. al Coda" | the coda
            if -0.5 * size < t[1] - o[2] < 1.2 * size and abs(t[3] - o[3]) < (0.3 if t[4] and o[4] else 0.8) * size:
                line.append(t)
                break
        else: out.append([t])
    return out


def endings(pd: PageData, sy: System, edges: list, first: list, lines: list) -> list[Sign]:
    """A number under the left end of a level stroke over the top staff. The stroke says how far the ending goes."""
    st, sp = sy.staves[0], sy.staves[0].sp
    level = sorted([s for s in pd.h if st.top - 12 * sp < s.y0 < st.top - 0.8 * sp and s.x1 - s.x0 > 4 * sp and s.x0 > st.x0 - sp], key=lambda s: (s.x0, -s.x1))
    texts = [[t for t in line if t[4]] for line in lines]

    def number(s) -> tuple:
        """The times printed under its left end, or none."""
        for text in texts:
            for k, (_, x0, x1, y, _) in enumerate(text):
                if not (-0.5 * sp < x0 - s.x0 < 3 * sp and s.x1 > x1 + 0.7 * sp and 0.3 * sp < y - s.y0 < 3.4 * sp): continue
                if abs(x0 + x1 - s.x0 - s.x1) < 0.2 * (s.x1 - s.x0): continue  # the 3 of a triplet stands in the middle
                if any(abs(o.x0 - s.x0) < 0.5 * sp and abs(o.x1 - s.x1) < 0.5 * sp and y - 0.2 * sp < o.y0 < y + 2 * sp for o in pd.h): continue  # a box
                if times := times_of("".join(t[0] for t in text[k:])): return times
        return ()

    def reach(s) -> tuple:
        """The last edge under it, whether it stays open there (no little stroke down closes it), and whether the line ends there."""
        far = s.x1
        for o in level:  # Finale draws it bar by bar
            if abs(o.y0 - s.y0) < 0.3 * sp and s.x0 < o.x0 < far + 1.5 * sp and o.x1 > far and not numbers[id(o)]: far = o.x1
        last = max([k for k in range(1, len(edges)) if edges[k - 1] < far - 2.5 * sp] or [1])
        return last, not any(abs(v.x0 - far) < 0.6 * sp and abs(v.y0 - s.y0) < 0.4 * sp and v.y1 - v.y0 > 0.6 * sp for v in pd.v), far > sy.longest.x1 - 2 * sp

    numbers, out = {id(s): number(s) for s in level}, []
    bar = lambda x: max([k for k in range(len(edges) - 1) if edges[k] < x + 1.5 * sp] or [0])
    for s in level:
        at, times = bar(s.x0), numbers[id(s)]
        if times and all(o.at != at for o in out): out.append(Sign("ending", at, (times, *reach(s)), s.x0 < first[at] + sp))
    for text in texts:  # a number alone, without a stroke
        whole, at = "".join(t[0] for t in text), bar(text[0][1]) if text else 0
        if text and st.top - 8 * sp < text[0][3] < st.top and "." in whole and TIMES.fullmatch(whole) and times_of(whole) and text[0][1] < first[at] + sp and all(o.at != at for o in out):
            out.append(Sign("number", at, (times_of(whole),)))
    # A stroke without a number at the start of the line goes on from the line before; a box has another one under it.
    box = lambda s: any(abs(o.x0 - s.x0) < sp and abs(o.x1 - s.x1) < sp and 0.3 * sp < abs(o.y0 - s.y0) < 4 * sp for o in level)
    on = next((s for s in level if s.x0 < first[0] + sp and not numbers[id(s)] and not box(s)), None)
    return out + [Sign("goes_on", 0, reach(on))] if on else out


def jumps(score: Score, sy: System, edges: list, first: list, lines: list) -> list[Sign]:
    top, sp, out = sy.staves[0].top, sy.staves[0].sp, []

    def begins(x0: float, x1: float) -> tuple:
        """The edge a sign over the beginning of a bar stands at, and whether that is clear."""
        x = (x0 + x1) / 2
        if x < first[0]: return 0, True
        k = min(range(len(edges)), key=lambda k: abs(edges[k] - x))
        return k, abs(edges[k] - x) < 7 * sp

    def ends(x0: float, x1: float) -> tuple:
        """The edge at the end of the bar that a word like "Fine" closes: the word ends there, or stands across it."""
        k = min(range(1, len(edges)), key=lambda k: abs(edges[k] - x1))
        if x0 - 0.5 * sp < edges[k] < x1 + 4 * sp: return k, True
        k = max([k for k in range(len(edges) - 1) if edges[k] < (x0 + x1) / 2] or [0])
        return k + 1, (x0 + x1) / 2 > (first[k] + edges[k + 1]) / 2

    def add(kind: str, place, span: tuple, what: str | None = None, sure: bool = True):
        at, clear = place(*span)
        out.append(Sign(kind, at, what, sure and clear))

    for line in lines:
        text, span = " ".join(t[0] for t in line), (line[0][1], line[-1][2])
        sung = line[0][3] > top and any(t[4] in score.sung for t in line)
        if back := BACK.fullmatch(text):
            rest, what = back["rest"].lower(), "dc" if back["dc"] else "ds"
            to = "-fine" if re.search(r"\bfin[eo]?\b|\bfim\b", rest) else "-coda" if re.search(rf"\bcoda\b|{CODA}", rest) else ""
            if to or not rest or not back["rest"][0].isupper(): add("jump", ends, span, what + to, bool(to or not rest))  # not a name: "D. C. Smith"
        elif TO_CODA.fullmatch(text) and not sung: add("to_coda", ends, span)
        elif CODA_HERE.fullmatch(text) and not sung: add("coda" if CODA in text else "section", begins, span)
        elif FINE.fullmatch(text) and not sung: add("fine", ends, span)
        else:
            for t in line:
                if t[4] is None: add("segno" if t[0] == SEGNO else "coda", begins, t[1:3])
    return out


def settle(score: Score):
    """Puts the signs of every line on the bars they belong to: `order` has them as they are written out, `doubts` the
    fields a person should look at."""
    bars, signs = [], []
    for sy in score.systems:
        if not sy.measures: continue
        for s in sy.signs:
            what = (*s.what[:-3], s.what[-3] + len(bars), *s.what[-2:]) if s.kind == "ending" else (s.what[0] + len(bars), *s.what[1:]) if s.kind == "goes_on" else s.what
            signs.append(s._replace(at=s.at + len(bars), what=what))
        bars += sy.measures[0]
    if not bars: return
    of = lambda *kinds: sorted([s for s in signs if s.kind in kinds], key=lambda s: s.at)

    def put(i: int, field: str, value, sure=True):
        i = min(max(i, 0), len(bars) - 1)
        bars[i].order[field] = value
        if not sure: doubt(i, field)

    def doubt(i: int, field: str):
        if field not in bars[i].doubts: bars[i].doubts.append(field)

    for s in of("start"): put(s.at, "start", "repeat", s.sure and s.at < len(bars))
    for s in of("end"): put(s.at - 1, "end", "repeat", s.sure and s.at > 0)
    opened = [i for i, b in enumerate(bars) if "start" in b.order]
    closed = [i for i, b in enumerate(bars) if "end" in b.order]
    for i, after in zip(opened, opened[1:] + [len(bars)]):
        if not any(i <= k < after for k in closed): doubt(i, "start")
    settle_endings(bars, of("ending"), of("goes_on"), of("number"), closed, put, doubt)
    settle_jumps(bars, of, put, doubt)


def settle_endings(bars: list, printed: list, goes_on: list, numbers: list, closed: list, put, doubt):
    runs = []  # [first bar, last bar, times]
    more = {s.at: s.what for s in goes_on}
    starts = {s.at for s in printed + numbers}

    def closing(i: int) -> int | None:
        """The bar whose repeat closes an ending that begins at bar i, before anything else begins."""
        for k in range(i, len(bars)):
            if k > i and (k in starts or "start" in bars[k].order): return None
            if k in closed: return k
        return None

    for s in printed:
        times, last, open_, to_end = s.what
        while to_end and last - 1 not in closed and last in more: last, open_, to_end = more[last]
        end = closing(s.at)
        # An ending with another one after it goes to the repeat that closes it, though its stroke may stop short.
        if end is not None and end >= last and open_ and end + 1 in starts: last = end + 1
        runs.append([s.at, last - 1, times])
        if not s.sure: doubt(s.at, "ending")
    for s in sorted(numbers, key=lambda s: s.at):  # no stroke: only where a repeat and the ending next to it bear it out
        end, times = closing(s.at), s.what[0]
        if times[0] == 1 and end is not None and end + 1 in starts: runs.append([s.at, end, times])
        elif any(r[1] + 1 == s.at and r[2][-1] + 1 == times[0] for r in runs): runs.append([s.at, s.at, times])
    runs.sort()
    for before, run, after in zip([None] + runs, runs, runs[1:] + [None]):
        first, last, times = run
        for i in range(first, last + 1): put(i, "ending", list(times))
        follows = before is not None and before[1] + 1 == first and before[2][-1] + 1 == times[0]
        followed = after is not None and last + 1 == after[0] and times[-1] + 1 == after[2][0]
        shut = last in closed or "jump" in bars[last].order
        if (times[0] > 1 and not follows) or (times[0] == 1 and not followed) or (followed and not shut): doubt(first, "ending")


def settle_jumps(bars: list, of, put, doubt):
    back = of("jump")
    for s in back: put(s.at - 1, "jump", s.what, s.sure or s.at == len(bars))
    last = max([s.at for s in back], default=0)
    codas, words = of("coda"), of("section") if of("to_coda") or any(s.what.endswith("-coda") for s in back) else []
    for s in of("segno"): put(s.at, "sign", "segno", s.sure and any(b.what.startswith("ds") for b in back))
    for s in of("fine"): put(s.at - 1, "stop", "fine", s.sure and (bool(back) or s.at == len(bars)))
    for s in of("to_coda"): put(s.at - 1, "stop", "coda", s.sure and s.at > 0)
    for s in codas + words:  # before the jump one leaves there, after it one arrives there
        if s.kind == "coda" and s.at < last: put(s.at - 1, "stop", "coda", s.sure and s.at > 0)
        else: put(s.at, "sign", "coda", s.sure and bool(back))
    stop = lambda i, to: any(b.order.get("stop") == to for b in bars[:i + 1])
    here = lambda sign: [i for i, b in enumerate(bars) if b.order.get("sign") == sign]
    for i, b in enumerate(bars):
        jump = b.order.get("jump")
        if not jump: continue
        if "-" not in jump:  # "D.C." and a "Fine" on the way: that is where it ends
            jump += "-fine" if stop(i, "fine") else "-coda" if stop(i, "coda") and any(k > i for k in here("coda")) else ""
            b.order["jump"] = jump
        if ((jump.startswith("ds") and len([k for k in here("segno") if k <= i]) != 1) or (jump.endswith("fine") and not stop(i, "fine"))
                or (jump.endswith("coda") and not (stop(i, "coda") and any(k > i for k in here("coda")))) or "end" in b.order): doubt(i, "jump")
