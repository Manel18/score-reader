"""Makes the signs of a small page by hand, as they would come out of a PDF, so that no score is needed to test the reader."""
from scorereader.model import Glyph, Seg, Token
from scorereader.page import PageData, sort_strokes

SP = 6.0  # one staff space, in points
LEFT, RIGHT = 60.0, 560.0
STAFF_GAP = 90.0


class Page:
    def __init__(self, labels=("S.", "A.", "T.", "B."), clefs=("clef_g", "clef_g", "clef_g8", "clef_f"), time=(4, 4), top=100.0):
        self.pd, self.top, self.count = PageData(), top, len(labels)
        for i, (label, clef) in enumerate(zip(labels, clefs)):
            for line in range(5): self.stroke(LEFT, self.y(i, 8 - 2 * line), RIGHT, self.y(i, 8 - 2 * line), 0.5)
            self.glyph(clef, LEFT + 3, self.y(i, 2 if clef != "clef_f" else 6))
            if time:
                self.glyph(f"digit{time[0]}", LEFT + 30, self.y(i, 6))
                self.glyph(f"digit{time[1]}", LEFT + 30, self.y(i, 2))
            if label: self.text(label, LEFT - 25, self.y(i, 3))
        self.barline(LEFT)

    def y(self, staff, pos):
        """Half-spaces above the bottom line."""
        return self.top + staff * STAFF_GAP + 4 * SP - pos * SP / 2

    def stroke(self, *line): self.pd.strokes.append(line)

    def glyph(self, kind, x, y): self.pd.glyphs.append(Glyph(kind, x, y, 7, 4 * SP))

    def text(self, text, x, y, size=9.0):
        self.pd.tokens.append(Token(text, x, x + 0.5 * size * len(text), y, size, "Times"))

    def barline(self, x):
        self.stroke(x, self.y(0, 8), x, self.y(self.count - 1, 0), 0.8)

    def note(self, staff, x, pos, kind="head_black", sign=None, word=None, dot=False):
        y = self.y(staff, pos)
        self.glyph(kind, x, y)
        if kind != "head_whole": self.stroke(x + 1.2 * SP, y - 3.5 * SP, x + 1.2 * SP, y, 0.6)
        if sign: self.glyph(sign, x - 1.4 * SP, y)
        if dot: self.glyph("dot", x + 1.7 * SP, y)
        if word: self.word(staff, x, word)

    def word(self, staff, x, text): self.text(text, x, self.y(staff, -8))

    def rest(self, staff, x, kind="rest_4"): self.glyph(kind, x, self.y(staff, 4))

    def curve(self, staff, x0, x1, pos):
        y = self.y(staff, pos) + 0.8 * SP
        self.pd.curves.append((x0 + 0.7 * SP, y, x1 + 0.4 * SP, y, y + 3))
