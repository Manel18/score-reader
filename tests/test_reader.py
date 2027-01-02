"""Run with: python -m unittest discover -s tests (from this folder)."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from engraver import LEFT, RIGHT, SP, Page  # noqa: E402
from scorereader import VERSION, sheet_page  # noqa: E402
from scorereader.bars import finish  # noqa: E402
from scorereader.glyphs import SONATA  # noqa: E402
from scorereader.model import Score, Token  # noqa: E402
from scorereader.names import name_staves, solo_of, two_voices, voice_of  # noqa: E402
from scorereader.page import PageData, drawn_bow, join_elisions, once, printed_tempo  # noqa: E402
from scorereader.picture import missing_staves  # noqa: E402
from scorereader.piece import Refused, adding_up, build  # noqa: E402
from scorereader.system import read_page  # noqa: E402


def read(*pages):
    score, state = Score("made up"), {}
    for n, page in enumerate(pages): score.systems += read_page(score, page.pd, n, 600, state)
    finish(score)
    return score


def piece_of(*pages, names=None):
    return build(read(*pages), [(600, 800)] * len(pages), names)[0]


def whole_bars(page, staves, xs=(120, 330)):
    for staff in staves:
        for x in xs: page.note(staff, x, 4, "head_whole")


def two_bars(page):
    page.barline(310)
    page.barline(RIGHT)
    return page


def two_bars_of_notes(page):
    whole_bars(two_bars(page), range(page.count))
    return page


class Reading(unittest.TestCase):
    def test_pitch_length_and_words(self):
        page = two_bars(Page())
        page.note(0, 120, 4, word="A")
        page.note(0, 160, 5, "head_half", word="ve")
        page.text("-", 145, page.y(0, -8))
        page.note(0, 230, 3)
        page.rest(0, 330, "rest_1")
        whole_bars(page, (1, 2, 3))
        piece = piece_of(page)
        notes = piece["notes"]["soprano"]
        self.assertEqual([(n.get("pitch"), n["len"], n.get("words")) for n in notes],
                         [("B4", 480, ["A-"]), ("C5", 960, ["ve"]), ("A4", 480, None), (None, 1920, None)])
        self.assertEqual([v["clef"] for v in piece["voices"]], ["treble", "treble", "treble8", "bass"])
        self.assertEqual(piece["notes"]["tenor"][0]["pitch"], "B3")
        self.assertEqual(piece["notes"]["bass"][0]["pitch"], "D3")
        self.assertEqual([b["n"] for b in piece["bars"]], [1, 2])
        self.assertEqual(adding_up(piece), (8, 8))
        self.assertEqual(piece["questions"], [])

    def test_a_sign_lasts_to_the_barline(self):
        page = two_bars(Page())
        for x, sign in ((120, "sharp"), (160, None), (200, "natural"), (240, None)): page.note(0, x, 5, sign=sign)
        page.note(0, 330, 5, "head_whole")
        whole_bars(page, (1, 2, 3))
        self.assertEqual([n["pitch"] for n in piece_of(page)["notes"]["soprano"]], ["C#5", "C#5", "C5", "C5", "C5"])

    def test_a_tie_carries_the_sign_over_the_barline(self):
        page = two_bars(Page())
        page.note(0, 120, 5, "head_whole", sign="sharp", word="O")
        page.note(0, 330, 5, "head_whole")
        page.curve(0, 120, 330, 5)
        whole_bars(page, (1, 2, 3))
        first, second = piece_of(page)["notes"]["soprano"]
        self.assertEqual((first["pitch"], first["tie"], second["pitch"]), ("C#5", True, "C#5"))

    def test_a_curve_with_a_new_word_is_not_a_tie_and_is_asked_about(self):
        page = two_bars(Page())
        page.note(0, 120, 5, "head_whole", word="fon")
        page.note(0, 330, 5, "head_whole", word="te")
        page.curve(0, 120, 330, 5)
        whole_bars(page, (1, 2, 3))
        piece = piece_of(page)
        self.assertNotIn("tie", piece["notes"]["soprano"][0])
        self.assertEqual([(q["kind"], q["voice"], q["bar"]) for q in piece["questions"]], [("tie", "soprano", 1)])

    def test_a_vowel_written_again_is_still_a_tie(self):
        page = two_bars(Page())
        page.note(0, 120, 5, "head_whole", word="rii")
        page.note(0, 330, 5, "head_whole", word="i")
        page.curve(0, 120, 330, 5)
        whole_bars(page, (1, 2, 3))
        first, second = piece_of(page)["notes"]["soprano"]
        self.assertTrue(first["tie"])
        self.assertNotIn("words", second)

    def test_a_tie_over_the_end_of_the_line(self):
        def lines(word):
            first, second = two_bars(Page()), two_bars(Page(labels=("", "", "", ""), time=None))
            for page in (first, second):
                page.note(0, 120, 5, "head_whole", word="a")
                page.note(0, 330, 5, "head_whole", word="men")
                whole_bars(page, (1, 2, 3))
            first.curve(0, 330, RIGHT, 5)
            second.pd.tokens = [t for t in second.pd.tokens if t.text != "a"] if word is None else second.pd.tokens
            return piece_of(first, second)["notes"]["soprano"]
        held = lines(None)
        self.assertTrue(held[1]["tie"])
        fresh = lines("a")
        self.assertNotIn("tie", fresh[1])
        self.assertEqual(fresh[2]["words"], ["a"])

    def test_the_curve_of_another_staff_is_not_a_tie_at_the_end_of_the_line(self):
        first, second = two_bars(Page()), two_bars(Page(labels=("", "", "", ""), time=None))
        for page in (first, second): whole_bars(page, range(4))
        first.curve(0, 330, RIGHT, -4)
        notes = piece_of(first, second)["notes"]
        self.assertFalse([n for voice in notes.values() for n in voice if n.get("tie")])

    def test_words_printed_lower_are_another_verse_only_under_words(self):
        page = two_bars(Page())
        for staff in (0, 1):
            for x, word in ((120, "um"), (160, "dois"), (200, "e"), (240, "três")): page.note(staff, x, 4, word=word)
            page.note(staff, 330, 4, "head_whole")
        page.text("já", 330, page.y(0, -9.5))  # nudged down to make room: still the first verse
        page.word(1, 330, "já")
        page.text("não", 330, page.y(1, -9.5))
        page.text("3", 160, page.y(1, -11))  # the number of a triplet is no word
        whole_bars(page, (2, 3))
        notes = piece_of(page)["notes"]
        self.assertEqual([n["words"] for n in notes["soprano"]], [["um"], ["dois"], ["e"], ["três"], ["já"]])
        self.assertEqual([n["words"] for n in notes["alto"]], [["um"], ["dois"], ["e"], ["três"], ["já", "não"]])

    def test_a_hyphen_left_out_for_want_of_room(self):
        page = two_bars(Page())
        whole_bars(page, range(4))
        for staff in (0, 1):
            page.word(staff, 120, "vi")
            page.word(staff, 330, "da,")
        page.word(1, 220, "-")
        notes = piece_of(page)["notes"]
        self.assertEqual([n["words"][0] for n in notes["soprano"] + notes["alto"]], ["vi-", "da,"] * 2)

    def test_a_bar_that_does_not_add_up_is_kept_as_it_was_read(self):
        page = two_bars(Page())
        for x in (120, 160, 200): page.note(0, x, 4)
        page.note(0, 330, 4, "head_whole")
        whole_bars(page, (1, 2, 3))
        piece = piece_of(page)
        self.assertEqual(piece["bars"][0]["len"], 1920)
        self.assertEqual(adding_up(piece), (7, 8))

    def test_an_upbeat_is_not_bar_one(self):
        page = two_bars(Page())
        for staff in range(4):
            page.note(staff, 200, 4)
            page.note(staff, 330, 4, "head_whole")
        piece = piece_of(page)
        self.assertEqual([(b["n"], b["len"]) for b in piece["bars"]], [(0, 480), (1, 1920)])

    def test_an_upbeat_the_print_counts(self):
        def numbers(second, last="head_whole"):
            pages = [two_bars(Page()), two_bars_of_notes(Page(labels=("",) * 4))]
            for staff in range(4):
                pages[0].note(staff, 200, 4)
                pages[0].note(staff, 330, 4, last)
            pages[1].text(second, 60, pages[1].y(0, 11))
            piece = piece_of(*pages)
            return [b["n"] for b in piece["bars"]], [q["text"] for q in piece["questions"] if q["kind"] == "number"]
        self.assertEqual(numbers("2"), ([0, 1, 2, 3], []))
        self.assertEqual(numbers("3"), ([1, 2, 3, 4], []), "it is bar 1 there")
        self.assertEqual(numbers("4"), ([0, 1, 4, 5], ["4"]), "that is something else")

    def test_doubts_are_questions(self):
        page = two_bars(Page())
        whole_bars(page, range(4))
        page.glyph("sharp", 230, page.y(0, 12))  # above the staff, before no note
        page.pd.unknown.append((0x99, 250, page.y(1, 4)))
        for pos in (1, 2, 6): page.note(2, 120, pos, "head_whole")  # four at once
        kinds = {(q["kind"], q.get("voice")) for q in piece_of(page)["questions"]}
        self.assertEqual(kinds, {("loose", "soprano"), ("sign", "alto"), *(("two", f"tenor{n}") for n in (1, 2, 3))})

    def test_a_dot_above_a_note_does_not_lengthen_the_one_before(self):
        page = two_bars(Page())
        for x, pos in ((120, 6), (133, 5), (200, 4), (240, 4)): page.note(0, x, pos)
        page.glyph("dot", 133 + 0.6 * SP, page.y(0, 7))
        page.note(0, 330, 4, "head_whole")
        whole_bars(page, (1, 2, 3))
        self.assertEqual([n["len"] for n in piece_of(page)["notes"]["soprano"]], [480] * 4 + [1920])

    def test_a_staff_that_stops_early_hides_no_barline(self):
        for short in range(3):  # its voice has nothing more to sing: the bars after it are the others', and it rests
            page = Page(labels=("S.", "A.", "T."), clefs=("clef_g",) * 3, ends={short: 230}.items())
            for x in (230, 395, RIGHT): page.barline(x)
            for staff in range(3): whole_bars(page, (staff,), (120,) if staff == short else (120, 280, 450))
            piece = piece_of(page)
            self.assertEqual([b["len"] for b in piece["bars"]], [1920] * 3)
            self.assertEqual([[n.get("pitch") for n in notes] for notes in piece["notes"].values()], [["B4"] + [None if staff == short else "B4"] * 2 for staff in range(3)])
            self.assertEqual((adding_up(piece), piece["questions"], piece["systems"][0]["x"]), ((9, 9), [], [LEFT, RIGHT]))

    def test_the_dots_of_a_repeat_do_not_lengthen_the_last_note(self):
        page = two_bars(Page())
        page.barline(RIGHT - 3)
        page.stroke(RIGHT, page.y(0, 8), RIGHT, page.y(3, 0), 3)
        for staff in range(4):
            page.note(staff, 330, 5, "head_half")
            page.note(staff, RIGHT - 3 - 3.2 * SP, 5, "head_half")
            for pos in (3, 5): page.glyph("dot", RIGHT - 3 - 1.3 * SP, page.y(staff, pos))
        whole_bars(page, range(4), (120,))
        piece = piece_of(page)
        self.assertEqual((adding_up(piece), piece["signs"]), ((8, 8), ["repeats"]))

    def test_the_notes_that_show_the_range_are_not_sung(self):
        page = Page()
        page.barline(300); page.barline(RIGHT)
        page.note(0, LEFT + 15, 10, sign="sharp"); page.note(0, LEFT + 15, 1)
        page.rest(0, 180, "rest_1")
        whole_bars(page, (0,), (330,)); whole_bars(page, (1, 2, 3))
        piece = piece_of(page)
        self.assertEqual([n.get("pitch") for n in piece["notes"]["soprano"]], [None, "B4"])
        self.assertEqual((adding_up(piece), piece["bars"][0]["key"], piece["questions"]), ((8, 8), 0, []))

    def test_triplets_without_a_level_bracket(self):
        page = two_bars(Page())
        page.note(0, 120, 4, "head_half")
        page.note(0, 190, 6)  # a quarter and an eighth under a slanted bracket
        page.note(0, 222, 4)
        page.glyph("flag8u", 222 + 1.2 * SP, page.y(0, 4) - 3.5 * SP)
        page.text("3", 206, page.y(0, 14), size=8)
        page.text("3", 206, page.y(0, 18), size=8)  # of the staff above
        page.note(0, 265, 4)
        whole_bars(page, (0,), (330,)); whole_bars(page, (1, 2, 3))
        piece = piece_of(page)
        self.assertEqual([n["len"] for n in piece["notes"]["soprano"]], [960, 320, 160, 480, 1920])

    def test_a_remark_in_small_print_is_not_sung(self):
        page = two_bars(Page())
        for staff in range(4):
            for x, word in zip((120, 160, 200, 240, 330), ("um", "dois", "três", "já", "não")):
                page.note(staff, x, 4, "head_whole" if x == 330 else "head_black", word=word)
        for again in range(2):  # enough words to know the print they are in
            for x, word in zip((120, 160, 200, 240), ("mais", "um", "verso", "aqui")): page.text(word, x, page.y(3, -11 - 3 * again))
        for x, word in zip((120, 160, 200), ("edição", "do", "coro")): page.text(word, x, page.y(3, -17), size=6)
        self.assertEqual([len(n["words"]) for n in piece_of(page)["notes"]["bass"]], [3, 3, 3, 3, 1])

    def test_the_clef_and_the_key_go_on_to_the_next_page(self):
        first, second = two_bars(Page()), two_bars(Page(labels=("", "", "", ""), time=None))
        for page in (first, second): whole_bars(page, range(4))
        piece = piece_of(first, second)
        self.assertEqual([b["n"] for b in piece["bars"]], [1, 2, 3, 4])
        self.assertEqual(piece["bars"][3]["time"], [4, 4])
        self.assertEqual(len(piece["notes"]["bass"]), 4)

    def test_a_reminder_in_brackets_is_a_sign_like_any_other(self):
        self.assertEqual([SONATA[ord(c)] for c in "NAa"], ["natural", "flat", "sharp"])


class TwoVoices(unittest.TestCase):
    """A staff with the notes of two voices, told apart by their stems."""

    def page(self, label="S. A."): return two_bars(Page(labels=(label,), clefs=("clef_g",)))

    def sung(self, page, names=None, voices=("soprano", "alto")):
        piece = piece_of(page, names=names)
        ids = [n["id"] for notes in piece["notes"].values() for n in notes]
        self.assertEqual(len(ids), len(set(ids)))
        return [[(n.get("pitch", "-"), n["len"] / 480) for n in piece["notes"][v]] for v in voices], piece

    def test_each_has_its_own_line(self):
        page = self.page()
        page.note(0, 120, 6, "head_half")
        page.note(0, 120, 2, down=True)
        page.note(0, 170, 1, down=True)
        page.note(0, 220, 5, "head_half")
        page.note(0, 220, 3, "head_half", down=True)
        page.note(0, 330, 5, low=2)  # both on one stem
        page.note(0, 370, 4)         # one notehead with a stem each way: they sing the same
        page.stroke(370, page.y(0, 4), 370, page.y(0, 4) + 3.5 * SP, 0.6)
        page.rest(0, 420, "rest_2")  # one rest for both
        (upper, lower), piece = self.sung(page)
        self.assertEqual(upper, [("D5", 2), ("C5", 2), ("C5", 1), ("B4", 1), ("-", 2)])
        self.assertEqual(lower, [("G4", 1), ("F4", 1), ("A4", 2), ("G4", 1), ("B4", 1), ("-", 2)])
        self.assertEqual((adding_up(piece), piece["questions"]), ((4, 4), []))
        self.assertEqual(piece["systems"][0]["staves"]["soprano"], piece["systems"][0]["staves"]["alto"])

    def test_a_step_apart_they_stand_side_by_side(self):
        page = self.page()
        page.note(0, 120, 5, "head_half", dot=False)
        page.note(0, 120 + 1.3 * SP, 4, "head_half", down=True)
        for pos in (5, 3): page.glyph("dot", 120 + 3.1 * SP, page.y(0, pos))  # one for each
        page.note(0, 260, 6)
        page.note(0, 260, 2, down=True)
        page.note(0, 330, 6, "head_whole")
        page.note(0, 330 + 1.7 * SP, 6, "head_whole")  # the same note twice
        (upper, lower), _ = self.sung(page)
        self.assertEqual(upper, [("C5", 3), ("D5", 1), ("D5", 4)])
        self.assertEqual(lower, [("B4", 3), ("G4", 1), ("D5", 4)])

    def test_side_by_side_they_share_the_word_under_them(self):
        page = self.page()
        for x, word in ((120, "um"), (180, "dois"), (240, "três")):
            page.note(0, x, 5, word=word)
            page.note(0, x + 1.3 * SP, 4, down=True)
        page.note(0, 280, 5)  # the upper one goes on alone, and the lower one has the last word
        page.note(0, 280 + 1.3 * SP, 4, down=True)
        page.note(0, 330, 5, "head_whole")
        page.note(0, 330 + 1.7 * SP, 4, "head_whole", word="já")
        notes = piece_of(page)["notes"]
        for v in ("soprano", "alto"): self.assertEqual([n.get("words") for n in notes[v]], [["um"], ["dois"], ["três"], None, ["já"]], v)

    def test_the_dot_is_of_the_note_it_follows(self):
        page = self.page()
        page.note(0, 120, 4)
        page.note(0, 120 + 1.3 * SP, 4, down=True)
        page.glyph("dot", 120 + 3.0 * SP, page.y(0, 5))
        page.glyph("flag8u", 120 + 1.2 * SP, page.y(0, 4) - 3.5 * SP)
        page.note(0, 150, 6)
        page.note(0, 180, 6)
        page.glyph("flag8u", 180 + 1.2 * SP, page.y(0, 6) - 3.5 * SP)
        page.note(0, 180, 2, down=True)
        page.glyph("flag8d", 180, page.y(0, 2) + 3.5 * SP)
        page.note(0, 230, 6, "head_half", low=2)
        whole_bars(page, (0,), (330,))
        (upper, lower), _ = self.sung(page)
        self.assertEqual([n for _, n in upper], [0.5, 1, 0.5, 2, 4])
        self.assertEqual([n for _, n in lower], [1.5, 0.5, 2, 4])

    def test_a_note_printed_once_before_they_part(self):
        page = self.page()
        page.note(0, 120, 1, "head_half")  # its stem goes up, and yet both sing it
        for x in (200, 240):
            page.note(0, x, 6)
            page.note(0, x, 2, down=True)
        whole_bars(page, (0,), (330,))
        (upper, lower), _ = self.sung(page)
        self.assertEqual(upper, [("F4", 2), ("D5", 1), ("D5", 1), ("B4", 4)])
        self.assertEqual(lower, [("F4", 2), ("G4", 1), ("G4", 1), ("B4", 4)])

    def test_the_upper_one_in_two_a_step_apart(self):
        page = self.page()
        page.note(0, 120, 6, "head_whole")
        page.note(0, 120 + 1.7 * SP, 7, "head_whole")
        for x in (120, 160, 200, 240): page.note(0, x, 0, down=True)
        whole_bars(page, (0,), (330,))
        lines, piece = self.sung(page, voices=("soprano1", "soprano2", "alto"))
        self.assertEqual(lines, [[("E5", 4), ("B4", 4)], [("D5", 4), ("B4", 4)], [("E4", 1)] * 4 + [("B4", 4)]])
        self.assertEqual(piece["questions"], [])

    def test_one_is_silent_for_a_bar(self):
        page = self.page()
        for x in (120, 160, 220, 260): page.note(0, x, 7)
        page.rest(0, 192, "rest_1", pos=1)
        page.rest(0, 330, "rest_1")  # and then both
        (upper, lower), _ = self.sung(page)
        self.assertEqual((upper, lower), ([("E5", 1)] * 4 + [("-", 4)], [("-", 4), ("-", 4)]))

    def test_a_voice_that_divides_is_two(self):
        page = two_bars(Page())
        page.note(0, 120, 5, "head_whole")  # G held, and G F E G under it, as printed in some scores
        for x, pos in ((120 + 1.7 * SP, 5), (200, 4), (240, 3), (280, 5)): page.note(0, x, pos, down=True)
        page.note(1, 330, 5, "head_whole")
        whole_bars(page, (0, 1), (330,)); whole_bars(page, (1,), (120,)); whole_bars(page, (2, 3))
        piece = piece_of(page)
        self.assertEqual([v["id"] for v in piece["voices"]], ["soprano1", "soprano2", "alto1", "alto2", "tenor", "bass"])
        line = lambda v: [(n["pitch"], n["len"] / 480) for n in piece["notes"][v]]
        self.assertEqual(line("soprano1"), [("C5", 4), ("B4", 4)])
        self.assertEqual(line("soprano2"), [("C5", 1), ("B4", 1), ("A4", 1), ("C5", 1), ("B4", 4)])
        self.assertEqual((line("alto1")[1], line("alto2")[1]), (("C5", 4), ("B4", 4)))
        self.assertEqual((adding_up(piece), piece["questions"]), ((12, 12), []))

    def test_a_voice_that_is_numbered_in_some_lines_only(self):
        """"Sopr.", then "S 1" and "S 2", then "S 1 S 2" on one staff: two voices from the first bar to the last."""
        labels = [("Sopr.", "B."), ("S 1", "S 2", "B."), ("S 1", "B."), ("S", "S 2", "B.")]
        pages = [two_bars(Page(labels=row, clefs=("clef_g",) * (len(row) - 1) + ("clef_f",), time=(4, 4) if not i else None)) for i, row in enumerate(labels)]
        whole_bars(pages[0], (0, 1))
        for page in (pages[1], pages[3]):
            for x in (120, 330): page.note(0, x, 6, "head_whole"); page.note(1, x, 2, "head_whole")
            whole_bars(page, (2,))
        pages[2].text("S 2", LEFT - 25, pages[2].y(0, 0))
        pages[2].note(0, 120, 6, "head_whole"); pages[2].note(0, 120, 2, "head_whole")
        whole_bars(pages[2], (0,), (330,)); whole_bars(pages[2], (1,))
        piece = piece_of(*pages)
        self.assertEqual(list(piece["notes"]), ["soprano1", "soprano2", "bass"])
        line = lambda v: [n["pitch"] for n in piece["notes"][v]]
        self.assertEqual(line("soprano1"), ["B4", "B4", "D5", "D5", "D5", "B4", "D5", "D5"])
        self.assertEqual(line("soprano2"), ["B4", "B4", "G4", "G4", "G4", "B4", "G4", "G4"])
        self.assertEqual((adding_up(piece), piece["questions"]), ((24, 24), []))

    def test_a_plain_name_stays_beside_both_halves_and_on_a_shared_staff(self):
        def voices(*labels):
            pages = [two_bars_of_notes(Page(labels=row, clefs=("clef_g",) * (len(row) - 1) + ("clef_f",), time=(4, 4) if not i else None)) for i, row in enumerate(labels)]
            return [sorted(s["staves"]) for s in piece_of(*pages)["systems"]]
        self.assertEqual(voices(("S", "S 1", "S 2", "B.")), [["bass", "soprano", "soprano1", "soprano2"]])
        self.assertEqual(voices(("S. A.", "B."), ("S 1", "S 2", "A.", "B.")), [["alto", "bass", "soprano1", "soprano2"]] * 2)

    def test_a_bar_that_is_too_long_does_not_divide_a_voice(self):
        page = two_bars(Page())
        for x, down in ((110, False), (145, True), (180, False), (215, True), (250, False)): page.note(0, x, 4, down=down)
        whole_bars(page, (0,), (330,)); whole_bars(page, (1, 2, 3))
        notes = piece_of(page)["notes"]
        self.assertEqual((list(notes)[0], len(notes["soprano"])), ("soprano", 6))

    def test_one_that_shares_its_staff_elsewhere_is_two_there_as_well(self):
        first, second = two_bars(Page()), two_bars(Page(labels=("S. A.", "T. B."), clefs=("clef_g", "clef_f"), time=None))
        page = first
        page.note(0, 120, 6, "head_whole", low=None); page.note(0, 120, 2, "head_whole")
        whole_bars(page, (0,), (330,)); whole_bars(page, (1, 2, 3)); whole_bars(second, (0, 1))
        piece = piece_of(first, second)
        self.assertEqual(list(piece["notes"]), ["soprano1", "soprano2", "alto", "tenor", "bass"])
        self.assertEqual((adding_up(piece), [len(notes) for notes in piece["notes"].values()], piece["questions"]), ((20, 20), [4] * 5, []))

    def test_the_upper_line_is_kept_when_there_is_no_telling_whose_the_other_is(self):
        page = self.page("S. 1")
        page.note(0, 120, 6, "head_whole")
        page.note(0, 120, 2, "head_whole")
        page.rest(0, 380, "rest_1", pos=8)
        for x in (330, 420): page.note(0, x, 2, "head_half", down=True)
        (line,), piece = self.sung(page, voices=("soprano1",))
        self.assertEqual(line, [("D5", 4), ("G4", 2), ("G4", 2)])  # in the second bar only the lower one sings
        self.assertEqual([(q["kind"], q["bar"]) for q in piece["questions"]], [("two", 0)])

    def test_the_middle_of_three_notes_is_for_either_voice(self):
        page = self.page()
        page.note(0, 120, 6, "head_whole")
        page.note(0, 120, 4, "head_whole")
        page.note(0, 120, 2, "head_whole")
        page.note(0, 330, 6, low=2)
        page.glyph("head_black", 330, page.y(0, 4))
        page.note(0, 380, 5, "head_half", low=1)
        page.rest(0, 430)
        lines, piece = self.sung(page, voices=("soprano1", "soprano2", "alto1", "alto2"))
        self.assertEqual(lines, [[(p, 4), (p, 1), (q, 2), ("-", 1)] for p, q in (("D5", "C5"), ("B4", "C5"), ("G4", "F4"), ("G4", "F4"))])
        self.assertEqual({v: [n.get("or", {}).get("pitch") for n in notes] for v, notes in piece["notes"].items() if any("or" in n for n in notes)},
                         {"soprano2": ["D5", "D5", None, None], "alto1": ["B4", "B4", None, None]})
        self.assertEqual((adding_up(piece), piece["questions"]), ((8, 8), []))

    def test_the_stems_say_whose_the_middle_one_is(self):
        page = self.page()
        for x in (120, 330):
            page.note(0, x, 6, "head_half"); page.note(0, x, 4, "head_half", low=2, down=True)
            page.note(0, x + 60, 6, "head_half", low=4); page.note(0, x + 60, 2, "head_half", down=True)
        lines, piece = self.sung(page, voices=("soprano1", "soprano2", "alto1", "alto2"))
        self.assertEqual([[p for p, _ in line[:2]] for line in lines], [["D5", "D5"], ["D5", "B4"], ["B4", "G4"], ["G4", "G4"]])
        self.assertFalse(any("or" in n for notes in piece["notes"].values() for n in notes))

    def test_three_soloists_on_a_staff(self):
        page = two_bars(Page(labels=("S. sole", "A."), clefs=("clef_g",) * 2))
        page.note(0, 120, 7, "head_half"); page.note(0, 120, 4, "head_half", low=2, down=True)
        page.note(0, 200, 7, "head_half"); page.note(0, 200, 3, "head_half", down=True)  # the third sings with the second
        page.note(0, 330, 5, "head_whole")                                             # and here all of them
        whole_bars(page, (1,))
        lines, piece = self.sung(page, voices=("soloSoprano1", "soloSoprano2", "soloSoprano3"))
        self.assertEqual(lines, [[(p, 2), (q, 2), ("C5", 4)] for p, q in (("E5", "E5"), ("B4", "A4"), ("G4", "A4"))])
        self.assertEqual((adding_up(piece), piece["questions"]), ((8, 8), []))

    def test_the_last_numbered_voice_can_divide_and_the_others_are_asked_about(self):
        def read_(staff):
            page = two_bars_of_notes(Page(labels=("S.", "B. 1", "B. 2"), clefs=("clef_g", "clef_f", "clef_f")))
            page.glyph("head_whole", 330, page.y(staff, 0))
            piece = piece_of(page)
            return list(piece["notes"]), [q["voice"] for q in piece["questions"] if q["kind"] == "two"]
        self.assertEqual(read_(1), (["soprano", "bass1", "bass2"], ["bass1"]))
        self.assertEqual(read_(2), (["soprano", "bass1", "bass2", "bass3"], []))

    def test_one_note_printed_twice_is_one(self):
        page = self.page("S.")
        for x in (120, 200):  # a head for each stem, in the same place
            page.note(0, x, 4, "head_half"); page.note(0, x, 4, "head_half", down=True)
        whole_bars(page, (0,), (330,))
        (line,), piece = self.sung(page, voices=("soprano",))
        self.assertEqual((line, piece["questions"]), ([("B4", 2), ("B4", 2), ("B4", 4)], []))

    def test_heads_that_touch_have_a_stem_each(self):
        page = self.page("S.")
        for i, pos in enumerate((4, 4, 5, 5)): page.note(0, 120 + 1.2 * SP * i, pos)
        for i, pos in enumerate((4, 4, 3, 3)): page.note(0, 330 + 1.2 * SP * i, pos, down=True)
        (line,), piece = self.sung(page, voices=("soprano",))
        self.assertEqual((line, piece["questions"]), ([(p, 1) for p in ("B4", "B4", "C5", "C5", "B4", "B4", "A4", "A4")], []))

    def test_a_triplet_of_one_of_them(self):
        page = self.page()
        page.note(0, 120, 6, "head_half")
        page.note(0, 120, 2, "head_half", down=True)
        for x in (200, 230, 260): page.note(0, x, 6)
        page.text("3", 232, page.y(0, 15), size=8)
        for x0, x1 in ((200, 226), (242, 268)): page.stroke(x0, page.y(0, 16), x1, page.y(0, 16), 0.5)  # its bracket
        page.note(0, 200, 2, "head_half", down=True)
        whole_bars(page, (0,), (330,))
        (upper, lower), piece = self.sung(page)
        self.assertEqual((adding_up(piece), len(upper), len(lower)), ((4, 4), 5, 3))
        self.assertEqual([n["len"] for n in piece["notes"]["soprano"]][1:4], [320] * 3)

    def test_the_3_of_the_staff_above_is_not_this_ones(self):
        page = two_bars(Page(labels=("S.", "B."), clefs=("clef_g", "clef_f")))
        for staff in (0, 1):
            page.rest(staff, 110, "rest_4")
            for x in (150, 180, 210): page.note(staff, x, 4, down=True)
            tips = page.y(staff, 4) + 3.5 * SP
            page.pd.beams.append((150, 210, tips, tips, 3))
            page.text("3", 180, tips + 3 * SP, size=8)
            page.note(staff, 250, 4, "head_half")
        whole_bars(page, (0, 1), (330,))
        piece = piece_of(page)
        for voice in ("soprano", "bass"): self.assertEqual([n["len"] for n in piece["notes"][voice]], [480, 160, 160, 160, 960, 1920])

    def test_ties_of_both_over_the_end_of_the_line(self):
        first, second = self.page(), two_bars(Page(labels=("",), clefs=("clef_g",), time=None))
        for page in (first, second):
            for x, kind in ((120, "head_whole"), (330, "head_half"), (420, "head_half")):
                page.note(0, x, 7, kind)
                page.note(0, x, 0, kind, down=True)
        for pos in (7, 0): first.curve(0, 420, RIGHT, pos)
        notes = piece_of(first, second)["notes"]
        self.assertEqual([[bool(n.get("tie")) for n in notes[v]] for v in ("soprano", "alto")], [[False, False, True, False, False, False]] * 2)

    def test_words_above_the_staff_are_for_the_upper_one(self):
        page = self.page()
        words = (("lá", "um"), ("vai", "dois"), ("o", "três"), ("mar", "já"))
        for x, (over, under) in zip((120, 160, 200, 240), words):
            page.note(0, x, 6)
            page.note(0, x, 2, down=True)
            page.word(0, x, under)
            page.over(0, x, over)
        page.note(0, 330, 6, "head_half", low=2, word="não")  # nothing above: for both
        page.note(0, 420, 6, "head_half", low=2, word="sei")
        page.text("rit.", 330, page.y(0, 17), size=7)
        piece = piece_of(page)
        self.assertEqual([n["words"][0] for n in piece["notes"]["soprano"]], [over for over, _ in words] + ["não", "sei"])
        self.assertEqual([n["words"][0] for n in piece["notes"]["alto"]], [under for _, under in words] + ["não", "sei"])

    def test_words_between_two_staves(self):
        page = two_bars(Page(labels=("S. A.", "T. B."), clefs=("clef_g", "clef_f")))
        for staff in (0, 1):
            for x in (120, 160, 200, 240, 330, 420):
                kind = "head_black" if x < 300 else "head_half"
                page.note(staff, x, 6, kind)
                page.note(staff, x, 2, kind, down=True)
        for x, word in zip((120, 160, 200, 240, 330, 420), ("um", "dois", "três", "já", "não", "sei")): page.word(0, x, word)
        for x, over, under in zip((120, 160, 200, 240), ("lá", "vai", "o", "mar"), ("dim", "dom", "dum", "dam")):
            page.over(1, x, over)
            page.word(1, x, under)
        notes = piece_of(page)["notes"]
        words = {v: [" ".join(n["words"]) for n in ns] for v, ns in notes.items()}
        self.assertEqual(words["soprano"], ["um", "dois", "três", "já", "não", "sei"])
        self.assertEqual(words["alto"], words["soprano"])
        self.assertEqual(words["tenor"], ["lá", "vai", "o", "mar", "não", "sei"])  # its own, then what is printed once for all
        self.assertEqual(words["bass"], ["dim", "dom", "dum", "dam", "não", "sei"])


class Order(unittest.TestCase):
    """Repeats, endings and jumps: four bars to a line, each with a whole note."""

    def line(self, **more):
        page = Page(**more)
        for x in (185, 310, 435, RIGHT): page.barline(x)
        whole_bars(page, range(page.count), (125, 215, 340, 465))
        return page

    def check(self, pages, signs, asked=()):
        """`signs`: by bar, what stands there. `asked`: the questions, bar and field."""
        piece = piece_of(*pages)
        fields = ("start", "ending", "sign", "jump", "stop")
        found = {i: {k: v for k, v in b.items() if k in fields or v == "repeat"} for i, b in enumerate(piece["bars"])}
        self.assertEqual({i: f for i, f in found.items() if f}, signs)
        self.assertEqual([(q["bar"], q["text"]) for q in piece["questions"] if q["kind"] == "order"], list(asked))
        return piece

    def test_the_side_of_the_dots_says_which_bar(self):
        page = self.line()
        page.dots(190)
        page.dots(302)
        page.dots(315)
        page.dots(552)
        piece = self.check([page], {1: {"start": "repeat", "end": "repeat"}, 2: {"start": "repeat"}, 3: {"end": "repeat"}})
        self.assertEqual(piece["signs"], ["repeats"])

    def test_a_repeat_right_after_the_clef(self):
        page = self.line()
        page.barline(102)
        page.dots(107, kind="repeat_dot")
        page.dots(177, kind="repeat_dot")
        self.check([page], {0: {"start": "repeat", "end": "repeat"}})

    def test_dots_on_one_staff_are_of_its_notes(self):
        page = self.line()
        page.dots(302, staves=[1])
        self.check([page], {})

    def test_dots_missing_on_one_staff(self):
        page = self.line()
        page.dots(302, staves=[0, 1, 2])
        self.check([page], {1: {"end": "repeat"}})

    def test_every_bar_under_the_bracket_is_of_the_ending(self):
        page = self.line()
        page.dots(427)
        page.bracket(187, 432, "1.")
        page.bracket(437, 500, "2.", shut=False)
        piece = self.check([page], {1: {"ending": [1]}, 2: {"ending": [1], "end": "repeat"}, 3: {"ending": [2]}})
        self.assertEqual(piece["signs"], ["endings", "repeats"])

    def test_an_ending_goes_on_in_the_next_line(self):
        one, two = self.line(), self.line(time=None)
        one.bracket(437, RIGHT, "1.-3.", shut=False)
        two.bracket(100, 183, shut=True)
        two.dots(177)
        two.bracket(187, 250, "4.", shut=False)
        self.check([one, two], {3: {"ending": [1, 2, 3]}, 4: {"ending": [1, 2, 3], "end": "repeat"}, 5: {"ending": [4]}})

    def test_endings_without_a_stroke(self):
        page = self.line()
        page.dots(427)
        page.over(0, 190, "1,")
        page.over(0, 202, "2.")
        page.over(0, 440, "3.")
        self.check([page], {1: {"ending": [1, 2]}, 2: {"ending": [1, 2], "end": "repeat"}, 3: {"ending": [3]}})

    def test_other_numbers_are_no_endings(self):
        page = self.line()
        page.dots(427)
        page.word(0, 187, "1.")  # a verse
        page.over(0, 62, "24")  # a bar number
        page.bracket(340, 400)  # a triplet
        page.text("3", 368, page.y(0, 20) + 3)
        page.bracket(437, 452, "2")  # a rehearsal number in its box
        page.stroke(437, page.y(0, 20) + 2 * SP, 452, page.y(0, 20) + 2 * SP, 0.5)
        self.check([page], {2: {"end": "repeat"}})

    def test_da_capo_al_fine(self):
        page = self.line()
        page.over(0, 285, "Fine")
        page.over(0, 510, "D.C. al Fine")
        piece = self.check([page], {1: {"stop": "fine"}, 3: {"jump": "dc-fine"}})
        self.assertEqual(piece["signs"], ["jumps"])

    def test_a_bare_da_capo_ends_at_the_fine_on_its_way(self):
        page = self.line()
        page.over(0, 285, "Fine")
        page.over(0, 510, "Da Capo")
        self.check([page], {1: {"stop": "fine"}, 3: {"jump": "dc-fine"}})

    def test_dal_segno_al_coda(self):
        page = self.line()
        page.glyph("segno", 62, page.y(0, 15))
        page.over(0, 270, "To Coda")
        page.over(0, 380, "D.S. al Coda")
        page.glyph("coda", 440, page.y(0, 15))
        self.check([page], {0: {"sign": "segno"}, 1: {"stop": "coda"}, 2: {"jump": "ds-coda"}, 3: {"sign": "coda"}})

    def test_a_coda_sign_before_the_jump_is_where_one_leaves(self):
        page = self.line()
        page.glyph("segno", 62, page.y(0, 15))
        page.glyph("coda", 306, page.y(0, 15))
        page.over(0, 405, "D.S.")
        page.glyph("coda", 440, page.y(0, 15))
        self.check([page], {0: {"sign": "segno"}, 1: {"stop": "coda"}, 2: {"jump": "ds-coda"}, 3: {"sign": "coda"}})

    def test_names_and_words_are_no_jumps(self):
        page = self.line()
        page.over(0, 480, "D. C. Smith")
        page.over(0, 190, "Coda")  # the name of a section: nobody goes there
        for x, word in ((125, "la"), (215, "fine"), (340, "la")): page.word(0, x, word)
        self.check([page], {})

    def test_the_end_of_the_piece_and_a_repeat_from_the_beginning_are_clear(self):
        page = self.line()
        page.dots(177)
        page.over(0, 535, "Fine")
        self.check([page], {0: {"end": "repeat"}, 3: {"stop": "fine"}})

    def test_what_makes_no_sense_is_asked_about(self):
        def opened(page): page.dots(190)
        def second(page): page.bracket(187, 305, "2.")
        def unclosed(page): page.bracket(187, 308, "1."), page.bracket(312, 430, "2.")
        def segno(page): page.over(0, 405, "D.S.")
        def fine(page): page.over(0, 370, "D.C. al Fine")
        def middle(page): page.over(0, 505, "D.C."), page.over(0, 200, "Fine")
        for draw, signs, asked in (
            (opened, {1: {"start": "repeat"}}, [(1, "start")]),
            (second, {1: {"ending": [2]}}, [(1, "ending")]),
            (unclosed, {1: {"ending": [1]}, 2: {"ending": [2]}}, [(1, "ending")]),
            (segno, {2: {"jump": "ds"}}, [(2, "jump")]),
            (fine, {2: {"jump": "dc-fine"}}, [(2, "jump")]),
            (middle, {1: {"stop": "fine"}, 3: {"jump": "dc-fine"}}, [(1, "stop")]),
        ):
            with self.subTest(draw.__name__):
                page = self.line()
                draw(page)
                self.check([page], signs, asked)

    def test_a_repeat_over_a_line_that_is_left_out_is_asked_about(self):
        flute, choir = self.line(labels=("Flauta",), clefs=("clef_g",)), self.line()
        flute.dots(190)
        self.check([flute, choir], {}, [(0, "start")])


class Names(unittest.TestCase):
    def test_labels(self):
        for label, voice in {"S. 1": "soprano1", "Contraltos": "alto", "T": "tenor", "Bar.": "baritone", "Baixo II": "bass2",
                             "A1": "alto1", "S. A.": None, "Tenor solo": None, "Tuna": None, "": None, "Tenores [+Bandola]": "tenor", "13": None}.items():
            self.assertEqual(voice_of(label), voice, label)

    def test_two_voices_named_on_one_staff(self):
        for label, two in {"S. A.": "soprano+alto", "Tenores Baixos": "tenor+bass", "S 1 S 2": "soprano1+soprano2", "Sopranos 1 e 2": "soprano1+soprano2", "S/A": "soprano+alto",
                           "TB": "tenor+bass", "BB": "bass1+bass2", "Bar. B.": "baritone+bass", "A. S.": "soprano+alto",
                           "S. 1": None, "Tenores [+Bandola]": None, "Solo S": None, "B": None, "S. A. T.": None}.items():
            self.assertEqual(two_voices(label), two, label)
        page = two_bars(Page(labels=("Flauta", "S. A.", "T.", "B.")))
        whole_bars(page, range(4))
        self.assertEqual(list(piece_of(page)["notes"]), ["soprano", "alto", "tenor", "bass"])
        with self.assertRaises(Refused) as no: piece_of(two_bars_of_notes(Page(labels=("S. A.", "A.", "T.", "B."))))
        self.assertEqual([q["same"] for q in no.exception.detail["staves"]], ["alto", "alto"])

    def test_a_hymn_on_two_staves_is_asked_about_with_the_likely_answer(self):
        page = two_bars(Page(labels=("", ""), clefs=("clef_g", "clef_f")))
        whole_bars(page, (0, 1))
        with self.assertRaises(Refused) as no: piece_of(page)
        self.assertEqual([(q.get("two"), q.get("guess")) for q in no.exception.detail["staves"]], [(None, None)] * 2)  # one note at a time: anybody's
        for staff in (0, 1):
            for x in (120, 330): page.note(staff, x, 0, "head_whole")
        with self.assertRaises(Refused) as no: piece_of(page)
        asked = no.exception.detail["staves"]
        self.assertEqual([(q["two"], q["guess"]) for q in asked], [(True, "soprano+alto"), (True, "tenor+bass")])
        self.assertEqual(list(piece_of(page, names={q["key"]: q["guess"] for q in asked})["notes"]), ["soprano", "alto", "tenor", "bass"])

    def test_music_in_an_unknown_font_is_refused_before_anything_is_asked(self):
        with self.assertRaises(Refused) as no: piece_of(two_bars(Page(labels=("", ""), clefs=("clef_g", "clef_f"))))
        self.assertEqual(no.exception.code, "nothing")

    def test_an_instrument_is_left_out_and_said_to_be(self):
        page = Page(labels=("Flauta", "A.", "T.", "B."))
        self.assertEqual(name_staves(read(two_bars_of_notes(page))).staves, [[None, "alto", "tenor", "bass"]])
        self.assertEqual(piece_of(page)["out"], [{"name": "Flauta", "lines": 1}])

    def test_soloists(self):
        for label, solo in {"Solo": "solo", "T. Solo": "soloTenor", "Solo (Tenor)": "soloTenor", "Soprano solista": "soloSoprano", "Solo 2": "solo2", "Bar. Solo": "soloBaritone",
                            "Tenores (soli)": None, "Tenor": None, "Flauta solo": None, "Violino Solo": None, "": None}.items():
            self.assertEqual(solo_of(label), solo, label)

    def lines(self, *rows):
        """A line of the score for each row, with a note in every bar of every staff. "Solo/F" has a bass clef."""
        def page(i, row):
            names, clefs = zip(*((*label.split("/"), "")[:2] for label in row))
            return two_bars_of_notes(Page(labels=names, clefs=tuple("clef_f" if c or n == "B." else "clef_g" for n, c in zip(names, clefs)), time=None if i else (4, 4)))
        return piece_of(*(page(i, row) for i, row in enumerate(rows)))

    def test_a_soloist_is_read_beside_the_choir_and_rests_where_the_line_has_no_staff_for_them(self):
        piece = self.lines(("S.", "T. Solo", "B."), ("S.", "B."))
        self.assertEqual([v["id"] for v in piece["voices"]], ["soprano", "soloTenor", "bass"])
        self.assertEqual([sorted(s["staves"]) for s in piece["systems"]], [["bass", "soloTenor", "soprano"], ["bass", "soprano"]])
        self.assertEqual({n["bar"] for n in piece["notes"]["soloTenor"]}, {0, 1})
        self.assertEqual((piece.get("out", []), piece["questions"]), ([], []))

    def test_slashes_are_something_improvised_as_long_as_the_bar(self):
        page = Page(labels=("S. solo", "S."), clefs=("clef_g", "clef_g"))
        for x in (110, 150, 190, 230): page.glyph("slash", x, page.y(0, 4))
        page.note(1, 120, 5, "head_whole", word="Oh")
        page.barline(300)
        page.note(0, 330, 5, "head_half"); page.glyph("slash", 420, page.y(0, 4)); page.glyph("slash", 480, page.y(0, 4))  # beside a note nobody can tell how long
        page.note(1, 330, 5, "head_whole")
        page.barline(560)
        piece = piece_of(page)
        solo = piece["notes"]["soloSoprano"]
        self.assertEqual([(n["bar"], n["len"], n.get("pitch"), n.get("improvise")) for n in solo], [(0, 1920, None, True), (1, 960, "C5", None)])
        self.assertEqual([(q["bar"], q["voice"]) for q in piece["questions"] if q["kind"] == "sign"], [(1, "soloSoprano")] * 2)
        self.assertFalse(any("improvise" in n for n in piece["notes"]["soprano"]))

    def test_two_people_printed_with_the_same_name_are_told_apart(self):
        together = self.lines(("Solo", "Solo", "S.", "B."))
        self.assertEqual([v["id"] for v in together["voices"]], ["solo1", "solo2", "soprano", "bass"])
        apart = self.lines(("Solo", "S.", "B."), ("S.", "Solo/F", "B."))
        self.assertEqual([v["id"] for v in apart["voices"]], ["solo1", "soprano", "solo2", "bass"])
        self.assertEqual([list(s["staves"]) for s in apart["systems"]], [["solo1", "soprano", "bass"], ["soprano", "solo2", "bass"]])
        lower_first = self.lines(("S.", "Solo/F", "B."), ("Solo", "S.", "Solo/F", "B."))
        self.assertEqual([list(s["staves"]) for s in lower_first["systems"]], [["soprano", "solo1", "bass"], ["solo2", "soprano", "solo1", "bass"]])
        one = self.lines(("Solo", "S.", "B."), ("S.", "Solo", "B."))
        self.assertEqual(sum(v["id"].startswith("solo") for v in one["voices"]), 1)

    def test_bars_only_a_soloist_sings_are_part_of_the_score(self):
        piece = self.lines(("S.", "B."), ("Solo",), ("S.", "B."))
        self.assertEqual(len(piece["bars"]), 6)
        self.assertEqual({n["bar"] for n in piece["notes"]["solo"]}, {2, 3})

    def test_a_soloist_alone_is_no_choir_piece(self):
        with self.assertRaises(Refused) as no: self.lines(("Solo",))
        self.assertEqual(no.exception.code, "voices")

    def test_a_person_can_say_a_staff_is_a_soloists(self):
        page = two_bars_of_notes(Page(labels=("Ana", "A.", "T.", "B.")))
        self.assertEqual(list(piece_of(page, names={"name:ana": "solo"})["notes"]), ["solo", "alto", "tenor", "bass"])

    def test_a_staff_that_does_not_say_whose_it_is_is_asked_about(self):
        page = Page(labels=("S.", "", "Coro", "B."))
        whole_bars(two_bars(page), range(4))
        with self.assertRaises(Refused) as no: piece_of(page)
        asked = no.exception.detail["staves"]
        self.assertEqual([(q["key"], q.get("name"), q["staff"], q["of"], q["lines"]) for q in asked],
                         [("place:2/4:treble", None, 2, 4, 1), ("name:coro", "Coro", 3, 4, 1)])
        piece = piece_of(page, names={"place:2/4:treble": "-", "name:coro": "tenor"})
        self.assertEqual(list(piece["notes"]), ["soprano", "tenor", "bass"])

    def test_two_staves_of_the_same_voice_are_asked_about(self):
        page = two_bars_of_notes(Page(labels=("S.", "S.", "T.", "B.")))
        with self.assertRaises(Refused) as no: piece_of(page)
        self.assertEqual([(q["key"], q["same"]) for q in no.exception.detail["staves"]], [("name:s.", "soprano"), ("name:s.#2", "soprano")])
        self.assertEqual(list(piece_of(page, names={"name:s.": "soprano1", "name:s.#2": "soprano2"})["notes"]), ["soprano1", "soprano2", "tenor", "bass"])

    def test_the_answers_hold_for_the_lines_that_print_no_names(self):
        first, second = two_bars(Page(labels=("Coro", "A.", "T.", "B."))), two_bars(Page(labels=("", "", "", ""), time=None))
        self.assertEqual(name_staves(read(first, second), {"name:coro": "soprano"}).staves, [["soprano", "alto", "tenor", "bass"]] * 2)
        self.assertEqual({key: a["lines"] for key, a in name_staves(read(first, second)).ask.items()}, {"name:coro": 2})  # and it is asked once


class WithoutPitch(unittest.TestCase):
    def test_a_staff_of_one_line_is_spoken(self):
        page = two_bars(Page(labels=("S.", "B."), clefs=("clef_none", "clef_f"), single={0: (LEFT, RIGHT)}))
        page.note(0, 120, 4, "head_x", word="da")
        page.note(0, 180, 4, "head_x", word="dum")
        page.rest(0, 240, "rest_2")
        page.note(0, 330, 4, "head_xhalf"); page.rest(0, 430, "rest_2")
        whole_bars(page, (1,))
        piece = piece_of(page)
        said = piece["notes"]["soprano"]
        self.assertEqual([(n["len"], n.get("pitch"), n.get("spoken"), n.get("words")) for n in said],
                         [(480, "B4", True, ["da"]), (480, "B4", True, ["dum"]), (960, None, None, None), (960, "B4", True, None), (960, None, None, None)])
        self.assertEqual([v["clef"] for v in piece["voices"]], ["treble", "bass"])
        self.assertEqual((piece["questions"], piece.get("out")), ([], None))
        self.assertFalse(any("spoken" in n for n in piece["notes"]["bass"]))

    def test_a_staff_that_loses_its_lines_for_a_while(self):
        page = Page(labels=("S.", "T."), clefs=("clef_g", "clef_g8"), single={1: (225, 400)})
        page.barline(310); page.barline(RIGHT)
        whole_bars(page, (0,))
        page.note(1, 120, 5, "head_half")
        page.glyph("clef_none", 228, page.y(1, 4)); page.note(1, 245, 4, "head_x", word="tch"); page.rest(1, 280, "rest_4")
        page.rest(1, 330, "rest_2"); page.glyph("clef_g", 405, page.y(1, 2)); page.text("8", 408, page.y(1, -3)); page.note(1, 440, 1, "head_half")
        piece = piece_of(page)
        self.assertEqual([(n["bar"], n["len"], n.get("pitch"), n.get("spoken")) for n in piece["notes"]["tenor"]],
                         [(0, 960, "C4", None), (0, 480, "B3", True), (0, 480, None, None), (1, 960, None, None), (1, 960, "F3", None)])
        self.assertEqual(piece["voices"][1], {"id": "tenor", "clef": "treble8"})
        self.assertEqual(piece["questions"], [])

    def test_one_line_that_is_no_singers_is_left_out_and_said_to_be(self):
        page = two_bars(Page(labels=("S.", "B.", "Claps"), clefs=("clef_g", "clef_f", "clef_none"), single={2: (LEFT, RIGHT)}))
        whole_bars(page, (0, 1, 2))
        piece = piece_of(page)
        self.assertEqual(list(piece["notes"]), ["soprano", "bass"])
        self.assertEqual(piece["out"], [{"name": "Claps", "lines": 1}])
        self.assertEqual(adding_up(piece), (4, 4))

    def test_crosses_are_narrower_than_notes(self):
        page = two_bars(Page(labels=("S.", "B."), clefs=("clef_none", "clef_f"), single={0: (LEFT, RIGHT)}))
        for x in (120, 150, 180, 210):
            page.glyph("head_x", x, page.y(0, 4)); page.stroke(x + 0.95 * SP, page.y(0, 11), x + 0.95 * SP, page.y(0, 4.5), 0.5)
        page.pd.beams += [(a + 0.95 * SP, b + 0.95 * SP, page.y(0, 10.5), page.y(0, 10.5), 3) for a, b in ((120, 150), (180, 210))]
        page.rest(0, 240, "rest_2"); page.rest(0, 330, "rest_1")
        whole_bars(page, (1,))
        self.assertEqual([n["len"] for n in piece_of(page)["notes"]["soprano"]], [240, 240, 240, 240, 960, 1920])

    def test_notes_with_no_staff_under_them_are_not_passed_over(self):
        page = two_bars_of_notes(Page(labels=("S.", "B."), clefs=("clef_g", "clef_f")))
        self.assertEqual(read(page).unread, {})
        for x in (120, 180, 330, 400): page.glyph("head_black", x, page.y(1, -30))
        self.assertEqual(read(page).unread, {1: 1})

    def test_very_small_staves(self):
        page = two_bars(Page(labels=("S.", "B."), clefs=("clef_g", "clef_f"), sp=2.42))
        whole_bars(page, (0, 1))
        self.assertEqual(piece_of(page)["notes"]["soprano"][0]["pitch"], "B4")


class Shapes(unittest.TestCase):
    def test_a_tie_drawn_with_straight_pieces(self):
        up = [(x, 10 + 0.02 * x * (40 - x) * 0.5) for x in range(0, 41, 4)]
        lens = up + [(x, y - 0.5 * (0 < x < 40)) for x, y in reversed(up)]
        x0, y0, x1, y1, middle = drawn_bow(lens)
        self.assertEqual((x0, y0, x1, y1), (0, 10, 40, 10))
        self.assertAlmostEqual(middle, 13.7, delta=0.4)
        self.assertIsNotNone(drawn_bow([p for i, p in enumerate(lens) if i % 4]))  # dashed
        self.assertIsNone(drawn_bow([(x, 10) for x in range(0, 41, 4)] + [(40, 14), (0, 14)]))  # a thick line
        self.assertIsNone(drawn_bow([(0, 0), (4, 6), (1, 9), (3, 14), (0, 20), (2, 9), (1, 4)]))  # a rest, a clef


class Words(unittest.TestCase):
    def token(self, text, x, font="Times"): return Token(text, x, x + 4 * len(text), 50, 9, font)

    def test_two_words_on_one_note(self):
        joined = join_elisions([self.token("cu", 10), Token("\u035c", 18, 20, 50, 9, "Times"), self.token("A", 21)])
        self.assertEqual([t.text for t in joined], ["cu\u203fA"])

    def test_a_word_printed_twice_counts_once(self):
        self.assertEqual(len(once([self.token("We", 10), self.token("We", 10.2), self.token("We", 60)])), 2)

    def test_two_words_close_together_share_the_note(self):
        page = two_bars(Page())
        page.note(0, 120, 4, "head_half", word="co")
        page.text("o", 131, page.y(0, -8))
        page.note(0, 220, 4, "head_half", word="mar")
        page.note(0, 330, 4, "head_whole", word="sol")
        whole_bars(page, (1, 2, 3))
        self.assertEqual([n["words"] for n in piece_of(page)["notes"]["soprano"]], [["co\u203fo"], ["mar"], ["sol"]])

    def test_tempo(self):
        for text, quarters, value in (("= 92", 1.0, 92), ("=60", 1.5, 90), ("(solo)", 1.0, None)):
            pd = PageData()
            pd.beats.append((quarters, 100, 50))
            pd.tokens.append(self.token(text.replace(" ", ""), 108))
            self.assertEqual(printed_tempo(pd), value)


class Picture(unittest.TestCase):
    def test_a_staff_that_was_not_read_is_seen_on_the_page(self):
        doc = fitz.open()
        page = doc.new_page(width=600, height=800)
        for top in (100, 300):
            for line in range(5): page.draw_line((LEFT, top + line * SP), (RIGHT, top + line * SP), width=0.6)
        made = Page(labels=("S.",), clefs=("clef_g",))
        made.barline(RIGHT)
        self.assertEqual(missing_staves(doc, read(made)), [(1, 300)])


    def test_a_page_with_nothing_to_read_is_still_a_picture(self):
        doc = fitz.open()
        doc.new_page(width=600, height=800)
        doc.new_page(width=800, height=600).draw_line((100, 100), (700, 100), width=2)
        made = sheet_page(doc.tobytes(), 1)
        self.assertEqual(made["pages"], [{"w": 600, "h": 800}, {"w": 800, "h": 600}])
        picture = fitz.Pixmap(made["pictures"]["1"])
        self.assertEqual((picture.width, picture.pixel(10, 10), picture.pixel(1500, 375)), (3000, (255,), (0,)))
        self.assertEqual(sheet_page(doc.tobytes(), 2)["pictures"], {})


class Service(unittest.TestCase):
    def test_it_answers_and_goes_on_after_a_pdf_that_is_none(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as folder:  # a socket's path must be short
            at = folder + "/r.sock"
            service = subprocess.Popen([sys.executable, str(Path(__file__).resolve().parents[1] / "serve.py")], env={**os.environ, "SCORE_READER_SOCKET": at}, stderr=subprocess.PIPE)
            try:
                def ask(request: bytes):
                    with socket.socket(socket.AF_UNIX) as s:
                        s.settimeout(30)
                        s.connect(at)
                        s.sendall(request)
                        head, _, body = b"".join(iter(lambda: s.recv(65536), b"")).partition(b"\r\n\r\n")
                        return head.split()[1], json.loads(body)
                self.assertIn(b"ready", service.stderr.readline())
                alive = (b"200", {"reader": VERSION})
                self.assertEqual(ask(b"GET / HTTP/1.0\r\n\r\n"), alive)
                self.assertEqual(ask(b"POST /read HTTP/1.0\r\nContent-Length: 4\r\n\r\njunk")[1]["refused"]["code"], "pdf")
                pdf = fitz.open()
                pdf.new_page(width=600, height=800)
                sent = pdf.tobytes()
                page = lambda n: ask(b"POST /page?n=%s HTTP/1.0\r\nContent-Length: %d\r\n\r\n" % (n, len(sent)) + sent)
                self.assertEqual([*page(b"0")[1]["pictures"]], ["0"])
                self.assertEqual(page(b"-1"), (b"404", {}))
                self.assertEqual(ask(b"GET / HTTP/1.0\r\n\r\n"), alive)
            finally:
                service.terminate()
                service.communicate()


if __name__ == "__main__": unittest.main()
