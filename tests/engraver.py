"""Makes the signs of a small page by hand, as they would come out of a PDF, so that no score is needed to test the reader."""
from scorereader.model import Glyph, Seg, Token
from scorereader.page import PageData, sort_strokes

SP = 6.0  # one staff space, in points
LEFT, RIGHT = 60.0, 560.0
STAFF_GAP = 90.0


class Page:
    def __init__(self, labels=("S.", "A.", "T.", "B."), clefs=("clef_g", "clef_g", "clef_g8", "clef_f"), time=(4, 4), top=100.0, ends=(), single=(), sp=SP):
        """`ends`: staff -> where its lines stop, when that is before the end of the line. `single`: staff -> (from, to), where only
        its middle line is drawn."""
        self.pd, self.top, self.count, self.single, self.sp = PageData(), top, len(labels), dict(single), sp
        for i, (label, clef) in enumerate(zip(labels, clefs)):
            for line in range(5):
                end, (a, b) = dict(ends).get(i, RIGHT), self.single.get(i, (RIGHT, RIGHT))
                for x0, x1 in [(LEFT, end)] if line == 2 else [(LEFT, min(a, end)), (b, end)]:
                    if x1 > x0: self.stroke(x0, self.y(i, 8 - 2 * line), x1, self.y(i, 8 - 2 * line), 0.5)
            self.glyph(clef, LEFT + 3, self.y(i, 2 if clef != "clef_f" else 6))
            if time:
                self.glyph(f"digit{time[0]}", LEFT + 30, self.y(i, 6))
                self.glyph(f"digit{time[1]}", LEFT + 30, self.y(i, 2))
            if label: self.text(label, LEFT - max(25, 5 * len(label)), self.y(i, 3))
        self.barline(LEFT)

    def y(self, staff, pos):
        """Half-spaces above the bottom line."""
        return self.top + staff * STAFF_GAP + 4 * self.sp - pos * self.sp / 2

    def stroke(self, *line): self.pd.strokes.append(line)

    def glyph(self, kind, x, y): self.pd.glyphs.append(Glyph(kind, x, y, 7, 4 * SP))

    def text(self, text, x, y, size=9.0):
        self.pd.tokens.append(Token(text, x, x + 0.5 * size * len(text), y, size, "Times"))

    def barline(self, x):
        one = lambda staff: self.single.get(staff, (RIGHT + 9, 0))[0] - 1 < x < self.single.get(staff, (0, 0))[1] + 1
        self.stroke(x, self.y(0, 6 if one(0) else 8), x, self.y(self.count - 1, 2 if one(self.count - 1) else 0), 0.8)

    def note(self, staff, x, pos, kind="head_black", sign=None, word=None, dot=False, down=False, low=None):
        """`down`: the stem goes down. `low`: a second head on the same stem."""
        y = self.y(staff, pos)
        self.glyph(kind, x, y)
        end = y if low is None else self.y(staff, low)
        if low is not None: self.glyph(kind, x, end)
        if kind != "head_whole": self.stroke(*((x, y, x, end + 3.5 * SP) if down else (x + 1.2 * SP, y - 3.5 * SP, x + 1.2 * SP, end)), 0.6)
        if sign: self.glyph(sign, x - 1.4 * SP, y)
        if dot: self.glyph("dot", x + 1.7 * SP, y)
        if word: self.word(staff, x, word)

    def word(self, staff, x, text): self.text(text, x, self.y(staff, -8))

    def over(self, staff, x, text): self.text(text, x, self.y(staff, 17))

    def rest(self, staff, x, kind="rest_4", pos=4): self.glyph(kind, x, self.y(staff, pos))

    def curve(self, staff, x0, x1, pos):
        y = self.y(staff, pos) + 0.8 * SP
        self.pd.curves.append((x0 + 0.7 * SP, y, x1 + 0.4 * SP, y, y + 3))

    def dots(self, x, staves=None, kind="dot"):
        """The two dots of a repeat."""
        for i in staves or range(self.count):
            for pos in (3, 5): self.glyph(kind, x, self.y(i, pos))

    def bracket(self, x0, x1, number="", shut=True):
        """The stroke over an ending, turned down at the right where the ending closes."""
        y = self.y(0, 20)
        self.stroke(x0, y, x1, y, 0.5)
        for x in (x0, x1) if shut else (x0,): self.stroke(x, y, x, y + 1.5 * SP, 0.5)
        if number: self.text(number, x0 + 4, y + 1.5 * SP)
