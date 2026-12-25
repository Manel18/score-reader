"""The words under the notes, and the curves between them."""
from __future__ import annotations

import collections
import re

from .glyphs import HYPHENS
from .model import Score, System
from .page import ELISION, PageData

VERSE_NUMBER = re.compile(r"^\(?\d{1,2}[.)ªºa]*[.)]")  # "1." before the first word of a verse


def align(tokens, evs, sp, head_w):
    """Which word sits under which note: the pairing with the least total distance, in order, one word per note."""
    n, m = len(tokens), len(evs)
    INF = float("inf")
    skip = 3.0 * sp

    def dist(t, e):
        centre = abs((t.x0 + t.x1) / 2 - (e.x + 0.5 * head_w * sp))
        lefts = abs(t.x0 - e.x) + 0.4 * sp  # a syllable sung over several notes starts at its first note
        d = min(centre, lefts)
        return d if d < max(2.0 * sp, 0.35 * (t.x1 - t.x0) + sp) else INF

    cost = [[INF] * (m + 1) for _ in range(n + 1)]
    back = [[""] * (m + 1) for _ in range(n + 1)]
    for j in range(m + 1): cost[0][j] = 0
    for i in range(1, n + 1):
        cost[i][0] = cost[i - 1][0] + skip
        back[i][0] = "t"
        for j in range(1, m + 1):
            best, how = cost[i][j - 1], "e"  # note j-1 gets no word
            c = cost[i - 1][j] + skip
            if c < best: best, how = c, "t"
            d = dist(tokens[i - 1], evs[j - 1])
            if d < INF and cost[i - 1][j - 1] + d < best: best, how = cost[i - 1][j - 1] + d, "m"
            cost[i][j], back[i][j] = best, how
    pairs, i, j = [], n, m
    while i > 0:
        how = back[i][j]
        if how == "m": pairs.append((tokens[i - 1], evs[j - 1])); i -= 1; j -= 1
        elif how == "t": i -= 1
        else: j -= 1
    return pairs[::-1]


def rows_under(pd: PageData, sy: System, si: int) -> list:
    """The lines of text between this staff and the next, top first."""
    st, sp = sy.staves[si], sy.staves[si].sp
    below = sy.staves[si + 1].top if si + 1 < len(sy.staves) else st.bottom + 14 * sp
    rows = collections.defaultdict(list)
    for t in pd.tokens:
        if st.bottom + 0.8 * sp < t.y < below - 0.2 * sp and st.x0 - sp < t.x0 < st.x1 + sp: rows[round(t.y)].append(t)
    lines: list = []
    for y in sorted(rows):
        if lines and y - lines[-1][0] <= 1.5: lines[-1][1].extend(rows[y])
        else: lines.append((y, list(rows[y])))
    return [row for _, row in lines]


def read_words(score: Score, pd: PageData, sy: System, head_w: float):
    """Gives each note its syllables, one for each verse. A staff with no words of its own takes those of the staff above
    (two staves sharing their words)."""
    rows = [rows_under(pd, sy, si) for si in range(len(sy.staves))]
    dashes = [((s.x0 + s.x1) / 2, s.y0) for s in pd.h if s.x1 - s.x0 < 0.8 * sy.staves[0].sp]  # MuseScore 1 draws its hyphens
    for si, st in enumerate(sy.staves):
        evs = sorted([e for m in sy.measures[si] for e in m.events if not e.is_rest], key=lambda e: e.x)
        places: list = []  # two voices at the same place share a syllable
        for e in evs:
            if places and abs(e.x - places[-1][0].x) < 0.9 * st.sp: places[-1].append(e)
            else: places.append([e])
        st.verses = take_rows(score, sy, si, rows[si], dashes, places, head_w)
        if st.verses == 0 and si > 0 and rows[si - 1]:
            st.verses = take_rows(score, sy, si, rows[si - 1], dashes, places, head_w, borrowed=True)
        for e in evs:
            if e.verses and e.verses[0]: e.syllable, e.hyphen = e.verses[0]


def take_rows(score: Score, sy: System, si: int, rows, dashes, places, head_w: float, borrowed=False) -> int:
    """Pairs each line of text that is words to sing with the notes; the others (dynamics, tempo) are left alone."""
    st = sy.staves[si]
    verses: list = []  # for each verse, the notes that have a syllable of it so far
    firsts = [p[0] for p in places]
    if not firsts: return 0
    for row in rows:
        words = []
        for t in sorted([t for t in row if t.text not in HYPHENS and t.text != "_"], key=lambda t: t.x0):
            number = VERSE_NUMBER.match(t.text)
            if number and number.end() == len(t.text): continue
            if any(c.isalpha() for c in t.text): words.append(t)  # not the 3 of a triplet, nor "=63"
        if not words or (words[0].text[0], words[-1].text[-1]) == ("(", ")"): continue  # "(getting louder)" is not sung
        pairs = align(words, firsts, st.sp, head_w)
        # One word alone is only taken in the letters the words have been in so far.
        if len(pairs) < 0.6 * len(words) or (len(words) < 2 and (words[0].font, round(words[0].size)) not in score.lyric_fonts): continue
        if len(words) > 2: score.lyric_fonts.add((words[0].font, round(words[0].size)))
        hyphens = [t.x0 for t in row if t.text in HYPHENS] + [x for x, y in dashes if 0.12 < (words[0].y - y) / words[0].size < 0.5]
        spare = {} if borrowed else squeezed(words, pairs)
        # Words are nudged up and down to make room: a row is another verse only where it stands under words of the one before.
        taken = {firsts.index(e) for _, e in pairs}
        verse = next((v for v, has in enumerate(verses) if not has & taken), len(verses))
        if verse == len(verses): verses.append(set())
        verses[verse] |= taken
        for t, e in pairs:
            after = next((w.x0 for w in words if w.x0 > t.x0), st.x1 + 50)
            text = VERSE_NUMBER.sub("", t.text)
            for more in spare.get(id(t), []): text, after = text + ELISION + more.text, next((w.x0 for w in words if w.x0 > more.x0), st.x1 + 50)
            hyphen = any(t.x1 - 1 <= x <= after for x in hyphens)
            for ev in places[firsts.index(e)]:
                ev.verses += [None] * (verse + 1 - len(ev.verses))
                ev.verses[verse] = (text, hyphen)
        if not borrowed:
            paired = {id(t) for t, _ in pairs} | {id(t) for more in spare.values() for t in more}
            st.words_y = max([st.words_y] + [t.y for t in words])
            st.lost_words += [(t.text, (t.x0 + t.x1) / 2, t.y) for t in words if id(t) not in paired]
    return len(verses)


def squeezed(words, pairs) -> dict:
    """Words no note took, printed right after one that a note did: both are sung on that note ("do-ce o-lhar", "co o")."""
    paired, out, last = {id(t) for t, _ in pairs}, {}, None
    for before, t in zip([None] + words, words):
        if id(t) in paired: last = t; continue
        if last is None or t.x0 - before.x1 > 0.45 * t.size: last = None; continue
        out.setdefault(id(last), []).append(t)
    return out


def carries_on(before, after) -> bool:
    """"rii__" and then "i", "tar__" and then "aa": the vowel of the note before written again, not a new syllable."""
    bare = lambda s: re.sub(r"[^\w]", "", s or "").lower()
    a, b = bare(before), bare(after)
    vowels = re.search(r"[^\W\db-df-hj-np-tv-z]+$", a)
    return bool(b and vowels and set(b) <= set(vowels[0]))


def read_ties(pd: PageData, sy: System, head_w: float):
    """A curve from one note to the next of the same voice and pitch is a tie, unless a new syllable is sung there. A tied
    note keeps its sharp, flat or natural over the barline, though nothing is printed."""
    for si, st in enumerate(sy.staves):
        sp = st.sp
        near = [c for c in pd.curves if st.top - 7 * sp < c[4] < st.bottom + 7 * sp]
        evs = sorted([(e, k) for k, m in enumerate(sy.measures[si]) for e in m.events if not e.is_rest], key=lambda p: p[0].x)
        crowded = any(b.x - a.x < 0.75 * sp for (a, _), (b, _) in zip(evs, evs[1:]))  # two voices: the next note may be the other's
        for i, (a, bar_a) in enumerate(evs):
            for b, bar_b in evs[i + 1:i + (4 if crowded else 2)]:
                if b.x - a.x < 0.5 * sp: continue
                for (x0, y0, x1, y1, _) in near:
                    if abs(x0 - (a.x + 0.6 * head_w * sp)) >= 1.4 * sp or abs(x1 - (b.x + 0.4 * head_w * sp)) >= 1.4 * sp: continue
                    pairs = [(p, q) for p in a.notes for q in b.notes if p.step == q.step and abs(p.y - (y0 + y1) / 2) < 2.2 * sp]
                    for p, q in pairs:
                        if p.midi != q.midi and q.acc is None and bar_b == bar_a + 1:
                            q.alter, q.midi = p.alter, p.midi
                            sy.measures[si][bar_b].tied_signs += 1
                    same = [p for p, q in pairs if p.midi == q.midi]
                    if same and (b.syllable is None or carries_on(a.syllable, b.syllable)):
                        for p in same: p.tie_to_next = True
                    if same and b.syllable is not None: b.tie_or_word = True
        if evs:
            a = evs[-1][0]
            st.open_tie = any(abs(x0 - (a.x + 0.6 * head_w * sp)) < 1.4 * sp and x1 > st.x1 - 3 * sp
                              and any(abs(p.y - (y0 + y1) / 2) < 2.2 * sp for p in a.notes) for (x0, y0, x1, y1, _) in near)
