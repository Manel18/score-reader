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


def rows_under(score: Score, pd: PageData, sy: System, si: int) -> list:
    """The lines of text between this staff and the next, top first."""
    st, sp = sy.staves[si], sy.staves[si].sp
    below = sy.staves[si + 1].top if si + 1 < len(sy.staves) else st.bottom + 14 * sp
    rows = rows_between(pd, st, st.bottom + 0.8 * sp, below - 0.2 * sp)
    if si + 1 == len(sy.staves):  # words above the next line of the score, or at the foot of the page, are not a verse of this one
        before = None
        for k, row in enumerate(rows):
            y = row[0].y
            if before is not None and y - before > 1.8 * max(t.size for t in row): return rows[:k]
            if before is None and sy.until - y < 0.6 * (y - st.bottom): return rows[:k]
            if in_main_font(score, row) or sum(any(c.isalpha() for c in t.text) for t in row) > 2: before = y
    return rows


def in_main_font(score: Score, row) -> bool:
    """Most of it is printed like most of the words sung so far."""
    if not row or not score.sung: return False
    font, _ = score.sung.most_common(1)[0]
    return 2 * sum((t.font, round(t.size)) == font for t in row) > len(row)


def rows_between(pd: PageData, st, start: float, end: float) -> list:
    sp = st.sp
    rows = collections.defaultdict(list)
    for t in pd.tokens:
        if start < t.y < end and st.x0 - sp < t.x0 < st.x1 + sp: rows[round(t.y)].append(t)
    lines: list = []
    for y in sorted(rows):
        if lines and y - lines[-1][0] <= 1.5: lines[-1][1].extend(rows[y])
        else: lines.append((y, list(rows[y])))
    return [row for _, row in lines]


def places_of(evs, sp: float) -> list:
    """Two voices at the same place share a syllable."""
    places: list = []
    for e in evs:
        if places and abs(e.x - places[-1][0].x) < 0.9 * sp: places[-1].append(e)
        else: places.append([e])
    return places


def read_words(score: Score, pd: PageData, sy: System, head_w: float):
    """Gives each note its syllables, one for each verse. A staff with no words of its own takes those of the staff above
    (two staves sharing their words)."""
    rows = [rows_under(score, pd, sy, si) for si in range(len(sy.staves))]
    dashes = [((s.x0 + s.x1) / 2, s.y0) for s in pd.h if s.x1 - s.x0 < 0.8 * sy.staves[0].sp]  # MuseScore 1 draws its hyphens
    sung = [sorted([e for m in ms for e in m.events if not e.is_rest], key=lambda e: e.x) for ms in sy.measures]
    under = lambda si, sure=False: take_rows(score, sy, si, rows[si], dashes, places_of([e for e in sung[si] if not e.alone], sy.staves[si].sp), head_w, sure=sure)
    for si, st in enumerate(sy.staves): st.verses = under(si)
    shared = [si for si in range(len(sy.staves)) if two_voices_on(sy, si)]
    for si in shared:
        over, others = rows_over(score, pd, sy, si, rows)
        lost = read_over(score, sy, si, over, dashes, sung[si], head_w) if over else None
        if lost is None: continue
        # What is above this staff is not another verse of the staff before, and what is under it is for the lower voice.
        if si > 0: rows[si - 1] = others
        for again in (si - 1, si) if si > 0 else (si,):
            for e in sung[again]: e.verses = []
            sy.staves[again].lost_words, sy.staves[again].words_y = [], 0.0
            sy.staves[again].verses = under(again, True)
        sy.staves[si].lost_words += lost
    for si, st in enumerate(sy.staves):
        if si == 0 or not rows[si - 1]: continue
        if st.verses == 0: st.verses = take_rows(score, sy, si, rows[si - 1], dashes, places_of(sung[si], st.sp), head_w, borrowed=True)
        elif si in shared:  # words between the staves in some bars, and of its own in others
            for m in sy.measures[si]:
                notes = [e for e in sung[si] if e in m.events]
                if notes and not any(e.verses or e.over for e in notes):
                    take_rows(score, sy, si, [w for row in rows[si - 1] if (w := in_bar(row, m))], dashes, places_of(notes, st.sp), head_w, borrowed=True)
    for e in [e for evs in sung for e in evs]:
        words = e.over or ([] if e.alone else e.verses)
        if words and words[0]: e.syllable, e.hyphen = words[0]


def in_bar(row, m) -> list:
    return [t for t in row if m.x0 <= (t.x0 + t.x1) / 2 < m.x1]


def two_voices_on(sy: System, si: int) -> bool:
    places = places_of(sorted([e for m in sy.measures[si] for e in m.events if e.notes], key=lambda e: e.x), sy.staves[si].sp)
    return sum(len({e.stem for e in p}) > 1 for p in places) >= 2


def rows_over(score: Score, pd: PageData, sy: System, si: int, rows: list) -> tuple[list, list]:
    """The words printed above a staff with two voices, for the upper one, and what is left of the lines between this staff
    and the one before. Told bar by bar from the verses of that staff: there are more lines than this one has under it, and
    the last does not stand close under the words of the line before."""
    st = sy.staves[si]
    if si > 0: lines, start = rows[si - 1], sy.staves[si - 1].bottom
    else: lines, start = rows_between(pd, st, max(st.top - 9 * st.sp, sy.after), st.top - 0.3 * st.sp), max(st.top - 14 * st.sp, sy.after)
    found: list = [[] for _ in lines]

    def words(row, m) -> list:
        ws = [t for t in in_bar(row, m) if any(c.isalpha() for c in t.text)]
        return ws if in_main_font(score, ws) else []

    def close_under(ws, before, share: float) -> bool:
        centre, size = lambda t: (t.x0 + t.x1) / 2, ws[0].size
        level = sum(any(abs(centre(t) - centre(o)) < 0.6 * size for o in before) for t in ws)
        return level >= share * len(ws) and ws[0].y - before[0].y < 1.35 * size

    def verse(k: int, ws, before) -> bool:
        """It stands under the words before it, one for one: in this bar, or in the whole line where this staff has one verse."""
        if own > 1: return close_under(ws, before[1], 0.75)
        line, above = ([t for m in sy.measures[si] for t in words(lines[i], m)] for i in (k, before[0]))
        return close_under(line, above, 0.85)

    for m in sy.measures[si]:
        here = [(k, ws) for k, row in enumerate(lines) if (ws := words(row, m))]
        own = sum(bool(words(row, m)) for row in rows[si])
        extra = len(here) if si == 0 else min(len(here) - own, own)
        while extra > 0:
            k, ws = here.pop()
            middle = ws[0].y - 0.3 * ws[0].size
            if st.top - middle >= middle - start or (si > 0 and here and verse(k, ws, here[-1])): break
            found[k].append(m)
            extra -= 1
    over = [[t for m in bars for t in in_bar(row, m)] for row, bars in zip(lines, found)]
    return [row for row in over if row], [left for row, o in zip(lines, over) if (left := [t for t in row if t not in o])]


def read_over(score: Score, sy: System, si: int, rows: list, dashes, evs, head_w: float) -> list | None:
    """Gives the words printed above a staff to the upper of its two voices. From the first of them on, that voice does not
    sing what is printed under the staff, until a rest or a note for both after the last. The words that no note took, or
    None when these are not words to sing."""
    st = sy.staves[si]
    places = places_of(evs, st.sp)
    upper = [max(p, key=lambda e: (e.stem, -e.y)) for p in places]
    upper = [e for e in upper if e.stem != -1 or len(e.notes) > 1]
    before, words_y, lost = [e.verses for e in upper], st.words_y, st.lost_words
    for e in upper: e.verses = []
    st.lost_words = []
    found = take_rows(score, sy, si, rows, dashes, [[e] for e in upper], head_w)
    for e, verses in zip(upper, before): e.over, e.verses = e.verses, verses
    st.words_y, st.lost_words, lost = words_y, lost, st.lost_words
    if not found: return None
    st.over_y = min(t.y - t.size for row in rows for t in row)
    two = {id(e) for p in places if len(p) > 1 for e in p}  # with a note of the other voice at the same place
    follows = False
    for m, after in zip(sy.measures[si], sy.measures[si][1:] + [None]):
        its = sorted(m.events, key=lambda e: e.x)
        last = max((e.x for e in its if e.over), default=None)
        goes_on = after is not None and any(e.over for e in after.events)
        if last is None: follows = False
        for e in its:
            follows = follows or bool(e.over)
            if last is not None and e.x > last and not goes_on and e.stem != -1 and (e.is_rest or id(e) not in two): follows = False
            e.alone = follows and e.stem != -1 and not e.is_rest and (id(e) in two or len(e.notes) < 2)
    return lost


def take_rows(score: Score, sy: System, si: int, rows, dashes, places, head_w: float, borrowed=False, sure=False) -> int:
    """Pairs each line of text that is words to sing with the notes; the others (dynamics, tempo) are left alone.
    `borrowed`: they are those of the staff before. `sure`: they are known to be words, though some notes now have others."""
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
        main = score.sung.most_common(1)[0] if score.sung else (("", 0), 0)
        if main[1] > 20 and max(t.size for t in words) < 0.85 * main[0][1]: continue  # a remark in small print
        pairs = align(words, firsts, st.sp, head_w)
        # One word alone is only taken in the letters the words have been in so far.
        if (len(pairs) < 0.6 * len(words) and not (sure and in_main_font(score, words))) or (len(words) < 2 and (words[0].font, round(words[0].size)) not in score.lyric_fonts): continue
        if len(words) > 2: score.lyric_fonts.add((words[0].font, round(words[0].size)))
        if not borrowed: score.sung.update((t.font, round(t.size)) for t, _ in pairs)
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
            for a in [e for e, _ in evs if evs[-1][0].x - e.x < 0.75 * sp]:
                if any(abs(x0 - (a.x + 0.6 * head_w * sp)) < 1.4 * sp and x1 > st.x1 - 3 * sp
                       and any(abs(p.y - (y0 + y1) / 2) < 2.2 * sp for p in a.notes) for (x0, y0, x1, y1, _) in near): st.open_ties.append(a)
