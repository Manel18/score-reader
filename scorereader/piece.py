"""The piece as it is written out (format 1, described in FORMAT.md), and the questions the reader leaves
for the person who checks it."""
from __future__ import annotations

import collections
import hashlib
import re
from fractions import Fraction as F

from .model import Score
from .names import CLEF, name_staves
from .words import VERSE_NUMBER

FORMAT = 1
QUARTER = 480  # ticks
LETTERS = "CDEFGAB"
SIGNS = {-2: "bb", -1: "b", 0: "", 1: "#", 2: "##"}
# Lowest and highest note a choir part is written in, a little generous. Outside it the clef or a line was misread.
RANGE = {"soprano": (57, 84), "alto": (52, 79), "tenor": (45, 72), "baritone": (41, 69), "bass": (36, 66)}
DEFAULT_TEMPO = 80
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
    if not systems: raise Refused("nothing")
    if named.shared and max(named.shared.values()) > len(systems) / 4 or sum(named.shared.values()) > len(systems) / 2: raise Refused("shared", staves=list(named.shared))
    if named.ask:
        if all(_two_parts(score, a) for a in named.ask.values()): raise Refused("shared")
        raise Refused("names", staves=[_question(score, key, a) for key, a in named.ask.items()])
    if named.out: remarks.append("left out, not a choir voice: " + ", ".join(f"{k} ({c} lines)" for k, c in named.out.items()))
    order = []
    for _, n in sorted(systems, key=lambda s: -len(s[1])):
        for name in n:
            if name and name not in order: order.append(name)
    rank = ["soprano", "soprano1", "soprano2", "alto", "alto1", "alto2", "tenor", "tenor1", "tenor2", "baritone", "baritone1", "baritone2", "bass", "bass1", "bass2"]
    order.sort(key=rank.index)
    if not order: raise Refused("voices", staves=list(named.out))

    piece = {"format": FORMAT, "pages": [{"w": round(w, 1), "h": round(h, 1)} for w, h in page_sizes],
             "tempo": score.tempo or DEFAULT_TEMPO, "voices": [], "systems": [], "bars": [],
             "notes": {v: [] for v in order}, "questions": [], "signs": sorted(score.flags & {"repeats", "endings", "jumps"})}
    if named.out: piece["out"] = [{"name": k, "lines": c} for k, c in named.out.items()]
    if score.tempo is None: remarks.append(f"no tempo printed: set to {DEFAULT_TEMPO}")
    clefs = collections.defaultdict(collections.Counter)
    ask = _asker(piece["questions"])
    for sy, staff_names in systems:
        s = len(piece["systems"])
        first = sy.staves[0]
        shown = [(si, name) for si, name in enumerate(staff_names) if name]
        piece["systems"].append({"page": sy.page, "sp": round(first.sp, 2), "x": [round(first.x0, 1), round(first.x1, 1)],
                                 "staves": {name: _band(sy, si) for si, name in shown}})
        for si, name in shown: clefs[name][CLEF.get(sy.staves[si].clef, "treble")] += len(sy.measures[si])
        for mi in range(len(sy.measures[0])):
            row = [(name, sy.staves[si], sy.measures[si][mi]) for si, name in shown]
            if not row: continue
            _bar(piece, row, s, ask, sy.number_off if mi == 0 else 0)
    piece["voices"] = [{"id": v, "clef": clefs[v].most_common(1)[0][0]} for v in order]
    bars = piece["bars"]
    if len(bars) > 1 and bars[0]["n"] == bars[1]["n"]: bars[0]["n"] = 0  # an upbeat
    _cut_loose_ties(piece)
    _join_words(piece)
    return piece, remarks


def _staff(score: Score, ask: dict):
    line, staff = ask["at"]
    return score.systems[line], score.systems[line].staves[staff]


def _two_parts(score: Score, ask: dict) -> bool:
    """A staff without a name where a third of the bars have two parts: a hymn on two staves."""
    size, i = len(_staff(score, ask)[0].staves), ask["at"][1]
    bars = [m for sy in score.systems if len(sy.staves) == size and sy.measures for m in sy.measures[i] if m.events]
    return not ask["label"] and sum(m.two for m in bars) > len(bars) / 3


def _question(score: Score, key: str, ask: dict) -> dict:
    """What a person needs to say whose staff it is: its place, its printed name, and the strip of the page to show."""
    sy, st = _staff(score, ask)
    q = {"key": key, "page": sy.page, "staff": ask["at"][1] + 1, "of": len(sy.staves), "lines": ask["lines"],
         "strip": [round(max(0, st.x0 - 16 * st.sp)), round(st.top - 4 * st.sp), round(st.x0 + 60 * st.sp), round(max(st.bottom + 5 * st.sp, st.words_y + st.sp))]}
    if ask["label"]: q["name"] = ask["label"]
    if ask.get("same"): q["same"] = ask["same"]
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
    top = min([st.top - 3 * sp] + [y - 1.5 * sp for y in ys] + [t - 0.5 * sp for t in tips])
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
    rest = max(m.multirest for _, _, m in row)
    partial = [m for _, _, m in row if m.why == "partial"]
    length = full * max(rest, 1) if not partial else partial[0].totals[0]
    keys = collections.Counter(m.key for _, _, m in row)
    key = keys.most_common(1)[0][0]
    piece["bars"].append({"n": first.number, "len": ticks(length), "time": list(time), "key": key, "system": system,
                          "x": [round(first.x0, 1), round(first.x1, 1)], "end": first.end_bar})
    if rest > 1: piece["bars"][-1]["rest"] = rest
    if number_off: ask("number", bar, text=str(first.number))
    if any(m.why == "misaligned" for _, _, m in row): ask("align", bar)
    if any(m.why == "no-time" for _, _, m in row): ask("time", bar)
    for voice, st, m in row:
        if m.key != key: ask("key", bar, voice)
        for kind, x, y in m.loose: ask("loose", bar, voice, x, y, text=kind)
        for code, x, y in m.unknown: ask("sign", bar, voice, x, y)
        for text, x, y in st.lost_words:
            if m.x0 <= x < m.x1 and any(c.isalpha() for c in text) and not VERSE_NUMBER.match(text): ask("words", bar, voice, x, y, text=text)
        _notes(piece["notes"][voice], voice, st, m, bar, length, ask)


def _notes(out: list, voice: str, st, m, bar: int, length: F, ask):
    if not m.events:
        if m.multirest: out.append(_rest(st, m, bar, ticks(length)))
        return
    low, high = RANGE[voice.rstrip("12")]
    for e in sorted(m.events, key=lambda e: e.x):
        if 0 not in e.voices: continue  # the lower of two voices on one staff
        head = e.notes[0] if e.notes else None  # the highest
        n = {"id": f"{st.page}.{round(st.top)}.{round(e.x * 10)}", "bar": bar, "x": round(e.x, 1), "y": round(head.y if head else e.y, 1), "len": ticks(e.dur)}
        if e.full_bar_rest: n["len"] = ticks(length)
        out.append(n)
        if head is None: continue
        n["pitch"] = pitch(head)
        words = [(w[0] + ("-" if w[1] else "")) if w else None for w in e.verses]
        while words and words[-1] is None: words.pop()
        if words: n["words"] = words
        if head.tie_to_next: n["tie"] = True
        if e.breath: n["breath"] = True
        if e.fermata: n["fermata"] = True
        if not low <= head.midi <= high: ask("range", bar, voice, n["x"], n["y"], n["id"])
        if e.kind.startswith("head_x"): ask("cross", bar, voice, n["x"], n["y"], n["id"])
        if e.tie_or_word: ask("tie", bar, voice, n["x"], n["y"], n["id"])
    if any(len(e.notes) > 1 for e in m.events) or (m.two and len({e.voices for e in m.events}) > 1): ask("two", bar, voice)


def _rest(st, m, bar: int, length: int) -> dict:
    x = (m.x0 + m.x1) / 2
    return {"id": f"{st.page}.{round(st.top)}.{round(x * 10)}", "bar": bar, "x": round(x, 1), "y": round((st.top + st.bottom) / 2, 1), "len": length}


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
    pairs = [(a["words"], b["words"], verse) for notes in piece["notes"].values() for sung in [[n for n in notes if n.get("words")]]
             for a, b in zip(sung, sung[1:]) for verse in range(min(len(a["words"]), len(b["words"]))) if a["words"][verse] and b["words"][verse]]
    bare = lambda word: re.sub(r"[^\w\u203f'’-]", "", word).lower()
    split = {(bare(a[v]), bare(b[v])) for a, b, v in pairs if a[v].endswith("-")}
    apart = [(a, b, v) for a, b, v in pairs if a[v][-1].isalpha()]
    # "um ra-mo" printed once as "um- ra- mo": what stands before other syllables too is a word by itself.
    alone = {bare(a[v]) for a, b, v in apart if (bare(a[v]) + "-", bare(b[v])) not in split}
    for a, b, v in apart:
        if bare(a[v]) not in alone and (bare(a[v]) + "-", bare(b[v])) in split: a[v] += "-"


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
