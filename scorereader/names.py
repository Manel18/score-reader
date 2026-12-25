"""Whose line is it: the names printed before the staves, and what to ask a person when they do not say."""
from __future__ import annotations

import collections
import re
from dataclasses import dataclass, field

PARTS = [
    ("soprano", re.compile(r"^(s|sop|sopr|soprano|sopranos|sopran|soprani)$")),
    ("alto", re.compile(r"^(a|c|alt|alto|altos|alti|contr|contralto|contraltos)$")),
    ("tenor", re.compile(r"^(t|ten|tenor|tenors|tenores|tenori|ténor|ténors)$")),
    ("baritone", re.compile(r"^(bar|barit|baritone|baritones|barítono|barítonos)$")),
    ("bass", re.compile(r"^(b|bx|bass|basses|basse|bassi|baixo|baixos|bajo|bajos)$")),
]
NUMBER = {"1": "1", "2": "2", "i": "1", "ii": "2"}
VOICES = [part + n for part, _ in PARTS for n in ("", "1", "2")]
CLEF = {"clef_g": "treble", "clef_g8": "treble8", "clef_f": "bass", "clef_c": "alto"}
# Soloists and instruments. Any other name the reader does not know is asked about.
NOT_CHOIR = re.compile(r"\b(sol[oaei]|solist[ai]s?|soloists?|pian\w*|pno|keyboard|teclado|organ|órgão|orgão|acord\w*|fl|flaut\w*|flute|oboé?|clarinet\w*|fagote|"
                       r"tromp\w*|trumpet\w*|tromb\w*|trombon\w*|tuba|horn|sax\w*|viol\w*|cello|contrabaixo|guit\w*|bandol\w*|cavaquinho|bass guitar|tuna|"
                       r"perc\w*|drums?|bateria|bombo|tim[bp]\w*|harpa?|strings?|cordas)\b")


def bare(label: str) -> str:
    """The name without what is in brackets ("Tenores [+Bandola]"). A bare number is a bar number, not a name."""
    label = " ".join(re.sub(r"[\[(][^\])]*[\])]?", " ", label).split())
    return "" if label.isdigit() else label


def words_of(label: str) -> list[str]:
    return [w for w in re.split(r"[\s./+&-]+", bare(label).lower()) if w]


def voice_of(label: str) -> str | None:
    """"S. 1" is soprano1, "Contraltos" is alto. None for anybody else, and for two voices named on one staff."""
    words = words_of(label)
    if not 1 <= len(words) <= 2: return None
    glued = re.match(r"^([a-zé]+)([12])$", words[0])
    if glued and len(words) == 1: words = [glued[1], glued[2]]
    number = NUMBER.get(words[1]) if len(words) == 2 else ""
    if number is None: return None
    return next((part + number for part, pat in PARTS if pat.match(words[0])), None)


def two_voices(label: str) -> bool:
    """"S. A.", "Tenores Baixos", "S 1 S 2": two voices share the staff."""
    words = [w for w in words_of(label) if w not in NUMBER and w not in ("e", "and", "y")]
    if len(words) == 1 and words[0] in ("sa", "tb", "bb", "sc"): return True
    return len(words) == 2 and all(any(pat.match(w) for _, pat in PARTS) for w in words)


@dataclass
class Names:
    staves: list = field(default_factory=list)  # for each line of the score, the voice of each staff or None
    out: collections.Counter = field(default_factory=collections.Counter)  # soloists and instruments: name -> lines
    shared: collections.Counter = field(default_factory=collections.Counter)  # names of staves with two voices -> lines
    ask: dict = field(default_factory=dict)  # key -> {"at": (line, staff), "label", "lines", "same"}


def _keys(sy) -> list[str]:
    """What a person's answer is kept under: the printed name, or the place among the staves where there is none."""
    seen, out = collections.Counter(), []
    for i, st in enumerate(sy.staves):
        label = bare(st.label).lower()
        if label:
            seen[label] += 1
            out.append(f"name:{label}" + (f"#{seen[label]}" if seen[label] > 1 else ""))
        else: out.append(f"place:{i + 1}/{len(sy.staves)}:{CLEF.get(st.clef, 'none')}")
    return out


def name_staves(score, given: dict[str, str] | None = None) -> Names:
    """Printed names are followed. A staff without one takes the name of its place in an earlier line with the same clefs.
    `given` are a person's answers, by key; "-" is a staff to leave out."""
    given, names = given or {}, Names()
    known: dict[tuple, list] = {}  # shape of a line -> its names; "-" for a staff to leave out, "+" for two voices on one
    open_: dict[tuple, list] = {}  # shape of a line -> the question already asked about each staff
    for n, sy in enumerate(score.systems):
        shape, keys = (len(sy.staves), tuple(st.clef for st in sy.staves)), _keys(sy)
        like = shape if shape in known else next((other for other in known if other[0] == len(sy.staves)), None)
        before, pending = known.get(like), open_.get(like, [None] * len(sy.staves))
        if before is None and not any(bare(st.label) for st in sy.staves) and shape == (4, ("clef_g", "clef_g", "clef_g8", "clef_f")): before = ["soprano", "alto", "tenor", "bass"]
        row: list = []
        for i, st in enumerate(sy.staves):
            label = bare(st.label)
            who = given.get(keys[i])
            if who is None and label:
                who = "-" if NOT_CHOIR.search(label.lower()) else "+" if two_voices(label) else voice_of(label)
            elif who is None and before: who = before[i]
            row.append(who)
        count, asked = collections.Counter(w for w in row if w and w not in "-+"), [None] * len(row)
        for i, who in enumerate(row):
            if who in ("-", "+"):
                for tally in (names.out, names.shared) if who == "+" else (names.out,): tally[bare(sy.staves[i].label) or f"{i + 1}/{len(row)}"] += bool(sy.measures)
            elif who is None or count[who] > 1:
                if sy.measures:
                    # Where no name is printed the answer about the same staff of an earlier line will do.
                    asked[i] = pending[i] if who is None and not bare(sy.staves[i].label) and pending[i] else keys[i]
                    a = names.ask.setdefault(asked[i], {"at": (n, i), "label": bare(sy.staves[i].label), "lines": 0})
                    a["lines"] += 1
                    if who: a["same"] = who
        known[shape], open_[shape] = [None if w and count[w] > 1 else w for w in row], asked
        names.staves.append([None if w in (None, "-", "+") or count[w] > 1 else w for w in row])
    return names
