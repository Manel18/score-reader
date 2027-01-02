"""What the reader builds: a page's signs, then staves, systems, bars, notes and words."""
from __future__ import annotations

import collections
from dataclasses import dataclass, field
from fractions import Fraction as F
from typing import Any, NamedTuple

DUR = {"head_whole": F(4), "head_half": F(2), "head_black": F(1), "head_x": F(1), "head_xhalf": F(2),
       "rest_1": F(4), "rest_2": F(2), "rest_4": F(1), "rest_8": F(1, 2), "rest_16": F(1, 4), "rest_32": F(1, 8)}
# The lowest staff line as a step (C0 = 0, D0 = 1 ...): E4 with a treble clef, G2 with a bass clef.
CLEF_BOTTOM = {"clef_g": 30, "clef_g8": 23, "clef_f": 18, "clef_c": 24}
SEMITONES = [0, 2, 4, 5, 7, 9, 11]
SHARP_ORDER = [3, 0, 4, 1, 5, 2, 6]  # F C G D A E B as letters
FLAT_ORDER = [6, 2, 5, 1, 4, 0, 3]


@dataclass
class Glyph:
    kind: str
    x: float
    y: float
    w: float
    size: float
    used: bool = False


@dataclass
class Seg:  # a straight line, horizontal or vertical
    x0: float
    y0: float
    x1: float
    y1: float
    w: float


@dataclass
class Token:  # a piece of ordinary text
    text: str
    x0: float
    x1: float
    y: float  # baseline
    size: float
    font: str


@dataclass
class Staff:
    page: int
    lines: list  # five y values, top first
    x0: float
    x1: float
    sp: float  # distance between two lines
    single: list = field(default_factory=list)  # (from, to): where only the middle line is printed, as nothing there has a pitch
    index: int = 0  # within its system
    clef: str | None = None
    key: int = 0  # sharps (positive) or flats (negative)
    label: str = ""
    times: list = field(default_factory=list)
    verses: int = 0
    open_ties: list = field(default_factory=list)  # the last notes that a curve holds over the end of the line
    words_y: float = 0.0  # baseline of the lowest line of its words
    over_y: float = 0.0  # baseline of the highest line of words above it
    lost_words: list = field(default_factory=list)  # (text, x, y) that no note took

    @property
    def top(self): return self.lines[0]
    @property
    def bottom(self): return self.lines[4]
    def pos(self, y: float) -> float:
        """Half-spaces above the bottom line."""
        return (self.bottom - y) / (self.sp / 2)


@dataclass
class Note:
    step: int  # C0 = 0
    alter: int
    midi: int
    x: float
    y: float
    acc: str | None = None  # the sign printed before it
    tie_to_next: bool = False


@dataclass
class Event:  # a chord, a single note or a rest, with one stem
    x: float
    dur: F
    notes: list = field(default_factory=list)  # empty: a rest. Highest first.
    stem: int = 0  # 1 up, -1 down, 0 none
    kind: str = ""
    dots: int = 0
    beams: int = 0
    y: float = 0.0
    at: F | None = None  # beats from the start of its bar, once a voice has taken it
    voices: tuple = ()  # which of the staff's voices sing it: (0,), (1,) or (0, 1)
    syllable: str | None = None
    hyphen: bool = False
    verses: list = field(default_factory=list)
    over: list = field(default_factory=list)  # the same, printed above the staff: the upper of two voices
    alone: bool = False  # only the upper voice sings it, and its words are above
    full_bar_rest: bool = False
    tuplet: bool = False
    breath: bool = False  # a breath mark or a cut after it
    fermata: bool = False
    improvise: bool = False  # a rest that is none: slashes, the singer makes something up
    spoken: bool = False  # a note without a pitch: spoken, clapped, stamped
    tie_or_word: bool = False  # a curve from the same note before, and yet a word of its own
    stem_x: float | None = None
    tip: float | None = None
    heads: list = field(default_factory=list)  # the noteheads as they stand on the page

    @property
    def is_rest(self): return not self.notes


@dataclass
class Measure:
    x0: float
    x1: float
    events: list = field(default_factory=list)
    time: tuple | None = None  # the signature in force
    new_time: bool = False
    total: F = F(0)
    totals: tuple = ()  # per voice
    two: bool = False  # two voices found on the staff in this bar
    ok: bool = True
    why: str = ""
    number: int = 0
    end_bar: str = "single"
    multirest: int = 0
    key: int = 0  # sharps (positive) or flats (negative) in force
    spoken: bool = False  # nothing in it has a pitch
    loose: list = field(default_factory=list)  # (sign, x, y) that no note took
    unknown: list = field(default_factory=list)  # (code, x, y) of signs the reader does not know
    tied_signs: int = 0  # notes that keep their sign through a tie from the bar before
    order: dict = field(default_factory=dict)  # repeats, endings and jumps, as they are written out (first staff only)
    doubts: list = field(default_factory=list)  # which of them a person should look at


class Sign(NamedTuple):  # a repeat, an ending or a jump
    kind: str
    at: int  # the edge between two bars it stands at
    what: Any = None
    sure: bool = True


@dataclass
class System:
    page: int
    staves: list
    bar_xs: list = field(default_factory=list)
    measures: list = field(default_factory=list)  # [staff][measure]
    after: float = 0.0  # where the line before it on the page ends
    until: float = float("inf")  # where the next one begins
    printed_number: int | None = None
    number_off: int = 0  # how far the printed number is from the count
    repeats: int = 0
    tuplets: list = field(default_factory=list)  # (x, y) of each small 3
    beams: list = field(default_factory=list)
    level: list = field(default_factory=list)  # short level lines: brackets
    signs: list = field(default_factory=list)  # repeats, endings, jumps

    @property
    def longest(self):
        """The first staff that goes from one end of the line to the other. The staff of a voice with nothing to sing may
        stop early or begin late."""
        x0, x1 = min(s.x0 for s in self.staves), max(s.x1 for s in self.staves)
        return next((s for s in self.staves if s.x0 - x0 < 3 * s.sp and x1 - s.x1 < 3 * s.sp), self.staves[0])


@dataclass
class Score:
    path: str
    pages: int = 0
    family: str = ""
    program: str = ""
    systems: list = field(default_factory=list)
    problems: list = field(default_factory=list)  # (kind, where, detail)
    stats: dict = field(default_factory=dict)
    flags: set = field(default_factory=set)
    tempo: int | None = None  # quarters a minute, as first printed
    unread: dict = field(default_factory=dict)  # page -> how many lines of notes on it belong to no staff that was found
    lyric_fonts: set = field(default_factory=set)  # (font, size) the words to sing are printed in
    sung: collections.Counter = field(default_factory=collections.Counter)  # the same -> how many words

    def problem(self, kind, where="", detail=""):
        self.problems.append((kind, where, detail))

