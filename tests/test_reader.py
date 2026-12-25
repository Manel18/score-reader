"""Run with: python -m unittest discover -s tests (from this folder)."""
import sys
import unittest
from pathlib import Path

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from engraver import LEFT, RIGHT, SP, Page  # noqa: E402
from scorereader.bars import finish  # noqa: E402
from scorereader.glyphs import SONATA  # noqa: E402
from scorereader.model import Score, Token  # noqa: E402
from scorereader.names import name_staves, two_voices, voice_of  # noqa: E402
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

    def test_doubts_are_questions(self):
        page = two_bars(Page())
        whole_bars(page, range(4))
        page.glyph("sharp", 230, page.y(0, 12))  # above the staff, before no note
        page.pd.unknown.append((0x99, 250, page.y(1, 4)))
        page.note(2, 120, 6, "head_whole")  # a second voice
        kinds = {(q["kind"], q.get("voice")) for q in piece_of(page)["questions"]}
        self.assertEqual(kinds, {("loose", "soprano"), ("sign", "alto"), ("two", "tenor")})

    def test_the_clef_and_the_key_go_on_to_the_next_page(self):
        first, second = two_bars(Page()), two_bars(Page(labels=("", "", "", ""), time=None))
        for page in (first, second): whole_bars(page, range(4))
        piece = piece_of(first, second)
        self.assertEqual([b["n"] for b in piece["bars"]], [1, 2, 3, 4])
        self.assertEqual(piece["bars"][3]["time"], [4, 4])
        self.assertEqual(len(piece["notes"]["bass"]), 4)

    def test_a_reminder_in_brackets_is_a_sign_like_any_other(self):
        self.assertEqual([SONATA[ord(c)] for c in "NAa"], ["natural", "flat", "sharp"])


class Names(unittest.TestCase):
    def test_labels(self):
        for label, voice in {"S. 1": "soprano1", "Contraltos": "alto", "T": "tenor", "Bar.": "baritone", "Baixo II": "bass2",
                             "A1": "alto1", "S. A.": None, "Tenor solo": None, "Tuna": None, "": None, "Tenores [+Bandola]": "tenor", "13": None}.items():
            self.assertEqual(voice_of(label), voice, label)

    def test_two_voices_named_on_one_staff(self):
        for label, two in {"S. A.": True, "Tenores Baixos": True, "S 1 S 2": True, "S/A": True, "S. 1": False, "Tenores [+Bandola]": False, "Solo S": False, "B": False}.items():
            self.assertEqual(two_voices(label), two, label)
        with self.assertRaises(Refused) as no: piece_of(two_bars(Page(labels=("Solo", "S. A.", "T.", "B."))))
        self.assertEqual((no.exception.code, no.exception.detail), ("shared", {"staves": ["S. A."]}))

    def test_a_soloist_is_left_out_and_said_to_be(self):
        page = Page(labels=("Solo", "A.", "T.", "B."))
        self.assertEqual(name_staves(read(two_bars(page))).staves, [[None, "alto", "tenor", "bass"]])
        self.assertEqual(piece_of(page)["out"], [{"name": "Solo", "lines": 1}])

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
        page = two_bars(Page(labels=("S.", "S.", "T.", "B.")))
        with self.assertRaises(Refused) as no: piece_of(page)
        self.assertEqual([(q["key"], q["same"]) for q in no.exception.detail["staves"]], [("name:s.", "soprano"), ("name:s.#2", "soprano")])
        self.assertEqual(list(piece_of(page, names={"name:s.": "soprano1", "name:s.#2": "soprano2"})["notes"]), ["soprano1", "soprano2", "tenor", "bass"])

    def test_the_answers_hold_for_the_lines_that_print_no_names(self):
        first, second = two_bars(Page(labels=("Coro", "A.", "T.", "B."))), two_bars(Page(labels=("", "", "", ""), time=None))
        self.assertEqual(name_staves(read(first, second), {"name:coro": "soprano"}).staves, [["soprano", "alto", "tenor", "bass"]] * 2)
        self.assertEqual({key: a["lines"] for key, a in name_staves(read(first, second)).ask.items()}, {"name:coro": 2})  # and it is asked once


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


if __name__ == "__main__": unittest.main()
