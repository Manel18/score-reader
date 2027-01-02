"""The piece as it is written out (format 1, described in FORMAT.md), and the questions the reader leaves
for the person who checks it."""
from __future__ import annotations

import collections
import itertools
import hashlib
import re
from fractions import Fraction as F

from .model import Score
from .names import CLEF, VOICES, is_solo, name_staves
from .order import settle
from .singers import divide, left_out, names_on, share
from .words import VERSE_NUMBER

FORMAT = 1
QUARTER = 480  # ticks
LETTERS = "CDEFGAB"
SIGNS = {-2: "bb", -1: "b", 0: "", 1: "#", 2: "##"}
# Lowest and highest note a choir part is written in, a little generous. Outside it the clef or a line was misread.
RANGE = {"soprano": (57, 84), "alto": (52, 79), "tenor": (45, 72), "baritone": (41, 69), "bass": (36, 66)}
DEFAULT_TEMPO = 80
MIDDLE = {"treble": "B4", "treble8": "B3", "alto": "C4", "bass": "D3"}  # the middle line, where a note without a pitch is written
USUAL = {"tenor": "treble8", "baritone": "bass", "bass": "bass"}
GOOD_ENOUGH = 0.9  # under this share of bars that add up, checking costs more than typing


class Refused(Exception):
    """The PDF cannot become a piece as it is. `code` says why (FORMAT.md lists them), `detail` is what the
    application needs to explain it, and `pictures` the staves it asks a person about."""

    def __init__(self, code: str, **detail):
        super().__init__(f"{code} {detail}" if detail else code)
        self.code, self.detail, self.pictures = code, detail, {}


def ticks(beats: F) -> int:
    return round(beats * QUARTER)


def pitch(note) -> str:
    return f"{LETTERS[note.step % 7]}{SIGNS[note.alter]}{note.step // 7}"


def build(score: Score, page_sizes, names: dict[str, str] | None = None) -> tuple[dict, list[str]]:
    """The piece, and remarks for whoever runs the command. `names` are a person's answers about the staves."""
    named, remarks = name_staves(score, names), []
    systems = [(sy, n) for sy, n in zip(score.systems, named.staves) if sy.measures]
    if not any(e.notes for sy, _ in systems for ms in sy.measures for m in ms for e in m.events): raise Refused("nothing")
    if named.ask: raise Refused("names", staves=[_question(score, key, a, named.ask) for key, a in named.ask.items()])
    low = divide(systems)
    settle(score)
    if named.out: remarks.append("left out, not a choir voice: " + ", ".join(f"{k} ({c} lines)" for k, c in named.out.items()))
    order = []
    for _, n in sorted(systems, key=lambda s: -len(s[1])):
        for who in n: order += [v for v in names_on(who) if v not in order]
    order.sort(key=_places([row for _, row in systems]))
    if all(map(is_solo, order)): raise Refused("voices", staves=list(dict.fromkeys(st.label for sy, row in systems for st, who in zip(sy.staves, row) if who and st.label)) + list(named.out))

    piece = {"format": FORMAT, "pages": [{"w": round(w, 1), "h": round(h, 1)} for w, h in page_sizes],
             "tempo": score.tempo or DEFAULT_TEMPO, "voices": [], "systems": [], "bars": [],
             "notes": {v: [] for v in order}, "questions": [], "signs": sorted(score.flags & {"repeats", "endings", "jumps"})}
    if named.out: piece["out"] = [{"name": k, "lines": c} for k, c in named.out.items()]
    if score.tempo is None: remarks.append(f"no tempo printed: set to {DEFAULT_TEMPO}")
    clefs = collections.defaultdict(collections.Counter)
    ask, gone = _asker(piece["questions"]), []
    for sy, staff_names in systems:
        s = len(piece["systems"])
        first = sy.staves[0]
        shown = [(si, name, at) for si, who in enumerate(staff_names) for at, name in enumerate(names_on(who))]  # `at`: which singer of the staff
        piece["systems"].append({"page": sy.page, "sp": round(first.sp, 2), "x": [round(sy.longest.x0, 1), round(sy.longest.x1, 1)],
                                 "staves": {name: _band(sy, si) for si, name, _ in shown}})
        for si, name, _ in shown: clefs[name][CLEF.get(sy.staves[si].clef, "treble")] += sum(not m.spoken for m in sy.measures[si])
        for mi, top in enumerate(sy.measures[0]):
            sung = {si: share(sy.measures[si][mi], names_on(who), low[who]) for si, who in enumerate(staff_names) if who}
            row = [(name, sy.staves[si], sy.measures[si][mi], at, sung[si]) for si, name, at in shown]
            if not row:
                gone += top.order  # a repeat over bars nobody sings: asked about at the next bar
                continue
            _bar(piece, row, s, ask, sy.number_off if mi == 0 else 0)
            piece["bars"][-1].update(top.order)
            for field in dict.fromkeys(gone + top.doubts): ask("order", len(piece["bars"]) - 1, text=field)
            gone = []
    most = {v: clefs[v].most_common(1)[0] for v in order}
    piece["voices"] = [{"id": v, "clef": clef if bars else USUAL.get(_part(v), "treble")} for v, (clef, bars) in most.items()]
    for v in piece["voices"]:
        for n in piece["notes"][v["id"]]:
            if n.get("spoken"): n["pitch"] = MIDDLE[v["clef"]]
    bars = piece["bars"]
    if len(bars) > 1 and bars[0]["n"] == bars[1]["n"]:  # an upbeat
        bars[0]["n"] = 0
        _count_upbeat(piece)
    _cut_loose_ties(piece)
    _join_words(piece)
    return piece, remarks


def _part(voice: str) -> str:
    """The voice it is one of: "soloTenor2" is a tenor. Nothing for a soloist the print says nothing about."""
    return voice.rstrip("0123456789").removeprefix("solo").lower()


def _places(rows: list):
    """The order of the voices: the choir's from high to low, and a soloist above the one they are mostly printed over."""
    over = collections.defaultdict(collections.Counter)
    for row in rows:
        names = [v for who in row for v in names_on(who)]
        for i, who in enumerate(names):
            if is_solo(who): over[who][next((VOICES.index(v) for v in names[i:] if not is_solo(v)), len(VOICES))] += 1
    high = lambda v: VOICES.index(_part(v) or "soprano")
    # A line only soloists sing says nothing of their place.
    place = lambda v: max(over[v], key=lambda at: (at < len(VOICES), over[v][at]))
    return lambda v: (place(v), 0, high(v), v) if is_solo(v) else (VOICES.index(v), 1)


def _range(voice: str) -> tuple[int, int]:
    """Soloists go further than the choir does."""
    if not is_solo(voice): return RANGE[_part(voice)]
    low, high = RANGE.get(_part(voice), (RANGE["bass"][0], RANGE["soprano"][1]))
    return low - 4, high + 4


def _count_upbeat(piece: dict):
    """Some programs print the upbeat as bar 1. The number at the start of the second line is then one more than the count,
    with no bar missing before it."""
    bars = piece["bars"]
    second = next((i for i, b in enumerate(bars) if b["system"] > 0), 0)
    full = lambda b: b["len"] == b["time"][0] * 4 * ticks(F(1)) // b["time"][1] * b.get("rest", 1)
    if not second or bars[second]["n"] != bars[second - 1]["n"] + bars[second - 1].get("rest", 1) + 1 or not all(map(full, bars[1:second])): return
    for b in bars[:second]: b["n"] += 1
    piece["questions"][:] = [q for q in piece["questions"] if (q["kind"], q["bar"]) != ("number", second)]


def _staff(score: Score, ask: dict):
    line, staff = ask["at"]
    return score.systems[line], score.systems[line].staves[staff]


def _two_parts(score: Score, ask: dict) -> bool:
    """A staff where a third of the bars have two notes at once: likely two voices."""
    size, i = len(_staff(score, ask)[0].staves), ask["at"][1]
    bars = [m for sy in score.systems if len(sy.staves) == size and sy.measures for m in sy.measures[i] if m.events]
    return sum(m.two or any(len(e.notes) > 1 for e in m.events) for m in bars) > len(bars) / 3


def _guess(score: Score, ask: dict, every: dict) -> str | None:
    """Whose an unnamed staff most likely is, for the person to confirm: a hymn on two staves, or one staff for each of four."""
    line, i = ask["at"]
    staves = score.systems[line].staves
    whole = [a for a in every.values() if a["at"][0] == line and not a["label"]]
    if len(whole) != len(staves) or staves[-1].clef != "clef_f" or any(st.clef not in ("clef_g", "clef_g8") for st in staves[:-1]): return None
    if len(staves) == 4: return ["soprano", "alto", "tenor", "bass"][i]
    return ["soprano+alto", "tenor+bass"][i] if len(staves) == 2 and all(_two_parts(score, a) for a in whole) else None


def _question(score: Score, key: str, ask: dict, every: dict) -> dict:
    """What a person needs to say whose staff it is: its place, its printed name, and the strip of the page to show."""
    sy, st = _staff(score, ask)
    q = {"key": key, "page": sy.page, "staff": ask["at"][1] + 1, "of": len(sy.staves), "lines": ask["lines"],
         "strip": [round(max(0, st.x0 - 16 * st.sp)), round(st.top - 4 * st.sp), round(st.x0 + 60 * st.sp), round(max(st.bottom + 5 * st.sp, st.words_y + st.sp))]}
    if ask["label"]: q["name"] = ask["label"]
    if ask.get("same"): q["same"] = ask["same"]
    if _two_parts(score, ask): q["two"] = True
    if guess := _guess(score, ask, every): q["guess"] = guess
    return q


def _asker(questions: list):
    seen = collections.Counter()

    def ask(kind: str, bar: int, voice: str | None = None, x: float | None = None, y: float | None = None, note: str | None = None, text: str | None = None):
        key = f"{kind}.{voice or 'all'}.{bar}"
        seen[key] += 1
        q = {"id": f"{key}.{seen[key]}", "kind": kind, "bar": bar}
        if voice: q["voice"] = voice
        if x is not None: q["x"], q["y"] = round(x, 1), round(y, 1)
        if note: q["note"] = note
        if text: q["text"] = text
        questions.append(q)
    return ask


def _band(sy, si: int) -> dict:
    """Where the staff and its words are on the page: the strip the proof screen cuts out."""
    st, sp = sy.staves[si], sy.staves[si].sp
    ys = [n.y for m in sy.measures[si] for e in m.events for n in e.notes]
    tips = [e.tip for m in sy.measures[si] for e in m.events if e.tip is not None]
    top = min([st.top - 3 * sp] + [y - 1.5 * sp for y in ys] + [t - 0.5 * sp for t in tips] + ([st.over_y - 0.3 * sp] if st.over_y else []))
    bottom = max([st.bottom + 3 * sp] + [y + 1.5 * sp for y in ys] + [t + 0.5 * sp for t in tips] + ([st.words_y + 1.2 * sp] if st.words_y else []))
    if si > 0:
        over = sy.staves[si - 1]
        top = max(top, max(over.bottom, over.words_y) + 0.5 * sp)
    if si + 1 < len(sy.staves): bottom = min(bottom, sy.staves[si + 1].top - 0.5 * sp)
    return {"line": [round(st.top, 1), round(st.bottom, 1)], "cut": [round(top, 1), round(bottom, 1)]}


def _bar(piece: dict, row, system: int, ask, number_off: int):
    """One bar of every voice, with the reader's doubts about it."""
    bar, first = len(piece["bars"]), row[0][2]
    time = first.time or (4, 4)
    full = F(time[0] * 4, time[1])
    rest = max(m.multirest for _, _, m, _, _ in row)
    partial = [m for _, _, m, _, _ in row if m.why == "partial"]
    length = full * max(rest, 1) if not partial else partial[0].totals[0]
    keys = collections.Counter(m.key for _, _, m, _, _ in row if not m.spoken) or collections.Counter([first.key])  # where nothing has a pitch no key is printed
    key = keys.most_common(1)[0][0]
    piece["bars"].append({"n": first.number, "len": ticks(length), "time": list(time), "key": key, "system": system,
                          "x": [round(first.x0, 1), round(first.x1, 1)], "end": first.end_bar})
    if rest > 1: piece["bars"][-1]["rest"] = rest
    if number_off: ask("number", bar, text=str(first.number))
    if any(m.why == "misaligned" for _, _, m, _, _ in row): ask("align", bar)
    if any(m.why == "no-time" for _, _, m, _, _ in row): ask("time", bar)
    for voice, st, m, at, sung in row:
        if m.key != key and not m.spoken: ask("key", bar, voice)
        for kind, x, y in m.loose: ask("loose", bar, voice, x, y, text=kind)
        for code, x, y in m.unknown: ask("sign", bar, voice, x, y)
        for text, x, y in st.lost_words:
            if m.x0 <= x < m.x1 and any(c.isalpha() for c in text) and not VERSE_NUMBER.match(text): ask("words", bar, voice, x, y, text=text)
        _notes(piece["notes"][voice], voice, st, m, at, sung, bar, length, ask)


def _notes(out: list, voice: str, st, m, at: int, sung: list, bar: int, length: F, ask):
    """The notes of one singer of the staff, number `at` from the top. Several can sing one notehead: the id says whose it is."""
    whose = f".{at + 1}" if at else ""
    if not m.events:
        if m.multirest: out.append(_rest(st, m, bar, ticks(length), whose))
        return
    low, high = _range(voice)
    for e, lower, head, other in sung[at]:
        n = {"id": f"{st.page}.{round(st.top)}.{round(e.x * 10)}{whose}", "bar": bar, "x": round(e.x, 1), "y": round(head.y if head else e.y, 1), "len": ticks(e.dur)}
        if e.full_bar_rest: n["len"] = ticks(length)
        if e.improvise: n["improvise"] = True
        out.append(n)
        if head is None: continue
        n["pitch"] = pitch(head)
        if e.spoken: n["spoken"] = True
        together = len(sung) > 1 and len(e.voices) == 2
        under = e.verses if len(sung) == 1 else _under(e, m, st.sp)
        syllables = under or (e.over if together else []) if lower else e.over or ([] if e.alone else under)
        words = [(w[0] + ("-" if w[1] else "")) if w else None for w in syllables]
        while words and words[-1] is None: words.pop()
        if words: n["words"] = words
        if head.tie_to_next: n["tie"] = True
        if other: n["or"] = {"pitch": pitch(other), "y": round(other.y, 1)} | ({"tie": True} if other.tie_to_next else {})
        if e.breath: n["breath"] = True
        if e.fermata: n["fermata"] = True
        if not low <= head.midi <= high and not e.spoken: ask("range", bar, voice, n["x"], n["y"], n["id"])
        if e.kind.startswith("head_x") and not e.spoken: ask("cross", bar, voice, n["x"], n["y"], n["id"])
        if e.tie_or_word: ask("tie", bar, voice, n["x"], n["y"], n["id"])
    if left_out(m, sung): ask("two", bar, voice)


def _under(e, m, sp: float) -> list:
    """The syllables under a note of a staff with two voices: a step apart, the two heads stand side by side, and a word may
    have been given to the other one."""
    words = e.verses
    for o in m.events:
        if o is not e and o.notes and o.at == e.at and o.voices != e.voices and abs(o.x - e.x) < 2.2 * sp:
            words = [a or b for a, b in itertools.zip_longest(words, o.verses)]
    return words


def _rest(st, m, bar: int, length: int, whose: str) -> dict:
    x = (m.x0 + m.x1) / 2
    return {"id": f"{st.page}.{round(st.top)}.{round(x * 10)}{whose}", "bar": bar, "x": round(x, 1), "y": round((st.top + st.bottom) / 2, 1), "len": length}


def _cut_loose_ties(piece: dict):
    """A tie only means something to the same pitch right after it, and the tied note has no word of its own."""
    for notes in piece["notes"].values():
        for a, b in zip(notes, notes[1:] + [{}]):
            if not a.get("tie"): continue
            if b.get("pitch") != a["pitch"]: del a["tie"]
            else: b.pop("words", None)


def _join_words(piece: dict):
    """MuseScore prints no hyphen where there is no room for one ("vi da"). Where another voice, or the same one elsewhere,
    has the hyphen between the same two syllables ("vi- da"), the word goes on here too."""
    pairs = [(a["words"], b["words"], verse, is_solo(voice)) for voice, notes in piece["notes"].items() for sung in [[n for n in notes if n.get("words")]]
             for a, b in zip(sung, sung[1:]) for verse in range(min(len(a["words"]), len(b["words"]))) if a["words"][verse] and b["words"][verse]]
    bare = lambda word: re.sub(r"[^\w\u203f'’-]", "", word).lower()
    split = {(bare(a[v]), bare(b[v])) for a, b, v, _ in pairs if a[v].endswith("-")}
    apart = [pair for pair in pairs if pair[0][pair[2]][-1].isalpha()]
    # "um ra-mo" printed once as "um- ra- mo": what stands before other syllables too is a word by itself. A soloist sings
    # other words, and one hyphen missing there is no reason to doubt the choir's.
    alone = {solo: {bare(a[v]) for a, b, v, by in apart if by <= solo and (bare(a[v]) + "-", bare(b[v])) not in split} for solo in (False, True)}
    for a, b, v, solo in apart:
        if bare(a[v]) not in alone[solo] and (bare(a[v]) + "-", bare(b[v])) in split: a[v] += "-"


def adding_up(piece: dict) -> tuple[int, int]:
    """How many bars of how many voices have notes and rests that fill them."""
    good = total = 0
    for voice, notes in piece["notes"].items():
        sums = collections.Counter()
        for n in notes: sums[n["bar"]] += n["len"]
        for i, bar in enumerate(piece["bars"]):
            if voice not in piece["systems"][bar["system"]]["staves"]: continue
            total += 1
            good += sums[i] == bar["len"]
    return good, total


def source(pdf: bytes, name: str, score: Score) -> dict:
    return {"file": name, "sha256": hashlib.sha256(pdf).hexdigest(), "program": score.program or "unknown"}
