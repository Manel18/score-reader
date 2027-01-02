"""Whose line is it: the names printed before the staves, and what to ask a person when they do not say."""
from __future__ import annotations

import collections
import re
from dataclasses import dataclass, field

from .staves import whole_line

PARTS = [
    ("soprano", re.compile(r"^(s|sop|sopr|soprano|sopranos|sopran|soprani)$")),
    ("alto", re.compile(r"^(a|c|alt|alto|altos|alti|contr|contralto|contraltos)$")),
    ("tenor", re.compile(r"^(t|ten|tenor|tenors|tenores|tenori|ténor|ténors)$")),
    ("baritone", re.compile(r"^(bar|barit|baritone|baritones|barítono|barítonos)$")),
    ("bass", re.compile(r"^(b|bx|bass|basses|basse|bassi|baixo|baixos|bajo|bajos)$")),
]
NUMBER = {"1": "1", "2": "2", "3": "3", "i": "1", "ii": "2", "iii": "3"}
VOICES = [part + n for part, _ in PARTS for n in ("", "1", "2", "3")]
CLEF = {"clef_g": "treble", "clef_g8": "treble8", "clef_f": "bass", "clef_c": "alto"}
SOLO = re.compile(r"^(sol[oaei]|solist[aei]s?|soloists?)$")
# Any other name the reader does not know is asked about.
INSTRUMENT = re.compile(r"\b(pian\w*|pno|keyboard|teclado|organ|órgão|orgão|acord\w*|fl|flaut\w*|flute|oboé?|clarinet\w*|fagote|"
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
    glued = re.match(r"^([a-zé]+)([123])$", words[0])
    if glued and len(words) == 1: words = [glued[1], glued[2]]
    number = NUMBER.get(words[1]) if len(words) == 2 else ""
    if number is None: return None
    return next((part + number for part, pat in PARTS if pat.match(words[0])), None)


def solo_of(label: str) -> str | None:
    """"T. Solo" and "Solo (Tenor)" are soloTenor, "Solo 2" is solo2: the line of one singer. None for a choir voice, also one
    that is alone for a while ("Tenores (soli)"), and for a solo on an instrument."""
    if INSTRUMENT.search(bare(label).lower()) or not any(map(SOLO.match, words_of(label))): return None
    rest = [w for w in words_of(re.sub(r"[\[\]()]", " ", label)) if not SOLO.match(w)]
    parts = {part for w in rest for part, pat in PARTS if pat.match(w)}
    return "solo" + (parts.pop().capitalize() if len(parts) == 1 else "") + next((NUMBER[w] for w in rest if w in NUMBER), "")


def two_voices(label: str) -> str | None:
    """"S. A.", "Tenores Baixos", "S 1 S 2", "Sopranos 1 e 2": two voices share the staff. The upper one first: "soprano+alto"."""
    words = words_of(label)
    if len(words) == 1 and words[0] in ("sa", "sc", "tb", "tt", "bb", "ss", "aa"): words = list(words[0])
    found: list[list[str]] = []  # part, number
    for w in words:
        part = next((part for part, pat in PARTS if pat.match(w)), None)
        if part: found.append([part, ""])
        elif w in NUMBER and found and not found[-1][1]: found[-1][1] = NUMBER[w]
        elif w in NUMBER and found: found.append([found[-1][0], NUMBER[w]])
        elif w not in ("e", "and", "y"): return None
    if len(found) != 2: return None
    if found[0] == found[1]: found = [[found[0][0], "1"], [found[0][0], "2"]]
    return "+".join(sorted((part + n for part, n in found), key=VOICES.index))


@dataclass
class Names:
    staves: list = field(default_factory=list)  # for each line of the score, the voice of each staff, two as "soprano+alto", or None
    out: collections.Counter = field(default_factory=collections.Counter)  # instruments: name -> lines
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
    `given` are a person's answers, by key: a voice, two of them as "soprano+alto", or "-" for a staff to leave out."""
    given, names = given or {}, Names()
    known: dict[tuple, list] = {}  # shape of a line -> its names; "-" for a staff to leave out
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
                who = solo_of(st.label) or ("-" if INSTRUMENT.search(label.lower()) else voice_of(label) or two_voices(label))
                if who is None and whole_line(st): who = "-"  # one line and no voice's name: something that is struck
            elif who is None and before: who = before[i]
            row.append(who)
        # Two staves can both say "Solo": those are told apart below.
        count, asked = collections.Counter(v for w in row if w and w != "-" and not is_solo(w) for v in w.split("+")), [None] * len(row)
        twice = lambda w: next((v for v in w.split("+") if count[v] > 1), None) if w else None
        for i, who in enumerate(row):
            if who == "-": names.out[bare(sy.staves[i].label) or f"{i + 1}/{len(row)}"] += bool(sy.measures)
            elif who is None or twice(who):
                if sy.measures:
                    # Where no name is printed the answer about the same staff of an earlier line will do.
                    asked[i] = pending[i] if who is None and not bare(sy.staves[i].label) and pending[i] else keys[i]
                    a = names.ask.setdefault(asked[i], {"at": (n, i), "label": bare(sy.staves[i].label), "lines": 0})
                    a["lines"] += 1
                    if who: a["same"] = twice(who)
        known[shape], open_[shape] = [None if twice(w) else w for w in row], asked
        names.staves.append([None if w == "-" or twice(w) else w for w in row])
    _tell_apart(score, names.staves)
    return names


def is_solo(voice: str) -> bool: return voice.startswith("solo")


def _tell_apart(score, rows: list[list]):
    """Soloists printed with the same name are numbered as they come in: two in one line are two people, and so are those of
    different clefs."""
    places: dict[tuple, list] = {}
    for sy, row in zip(score.systems, rows):
        seen = collections.Counter()
        for i, who in enumerate(row):
            if not who or not is_solo(who): continue
            clef = list(CLEF).index(sy.staves[i].clef) if sy.staves[i].clef in CLEF else 0
            places.setdefault((who, clef, seen[who, clef]), []).append((row, i))
            seen[who, clef] += 1
    taken = {who for who, _, _ in places}
    for name in taken:
        same = [place for place in places if place[0] == name]  # in the order of the score
        if len(same) == 1: continue
        free = (who for n in range(1, 10) if (who := f"{name.rstrip('0123456789')}{n}") not in taken)
        for place, who in zip(same, free):
            for row, i in places[place]: row[i] = who
