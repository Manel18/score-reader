"""The page as a picture: its staves counted in a second, independent way, and the images the proof screen shows."""
from __future__ import annotations

import re

import fitz

COUNT_DPI = 200
SHOWN_DPI = 180
SHEET_SIDE = 3000  # of the longer side of a page to write from, which is looked at from near
SHEET_GREYS = bytes(min(15, max(0, round((v - 24) / 14.4))) * 17 for v in range(256))  # 16 of them, and paper that is nearly white is: a scan is 0.4 MB, not 1.5
STRIP_DPI = 150
DARK = bytes(1 if v < 170 else 0 for v in range(256))
RUN = re.compile(rb"\x01(?:\x00{0,3}\x01+)*")  # dark, with gaps of up to three


def staves_on_picture(page) -> list[tuple[float, float]]:
    """Top and bottom line of every staff, seen in the printed page: five long dark lines, evenly spaced. The reader finds
    staves among the PDF's strokes; a whole staff it cannot see there leaves no other trace, and this is what tells."""
    z = COUNT_DPI / 72
    p = page.get_pixmap(matrix=fitz.Matrix(z, z), colorspace=fitz.csGRAY, alpha=False)
    dark, long = p.samples.translate(DARK), 0.15 * p.width
    rows = []  # the longest nearly unbroken dark run of each row: (length, from, to)
    for y in range(p.height):
        r = dark[y * p.stride:y * p.stride + p.width]
        if r.count(1) < long: rows.append((0, 0, 0)); continue
        rows.append(max(((m.end() - 1 - m.start(), m.start(), m.end() - 1) for m in RUN.finditer(r)), key=lambda run: run[0]))
    lines, y = [], 0
    while y < p.height:
        if rows[y][0] > long:
            y0, best = y, rows[y]
            while y + 1 < p.height and rows[y + 1][0] > long and y - y0 < 6: y += 1; best = max(best, rows[y])
            lines.append(((y0 + y) / 2, best[1]))
        y += 1
    out, used = [], set()
    for i in range(len(lines)):
        if i in used: continue
        for j in range(i + 1, min(i + 4, len(lines))):
            gap = lines[j][0] - lines[i][0]
            if not 6 <= gap <= 34: continue
            idx = [i]
            for k in range(1, 5):
                c = [m for m in range(idx[-1] + 1, min(idx[-1] + 5, len(lines)))
                     if abs(lines[m][0] - (lines[i][0] + k * gap)) < 1.6 + 0.04 * gap * k and abs(lines[m][1] - lines[i][1]) < 25]
                if not c: break
                idx.append(c[0])
            if len(idx) == 5:
                used.update(idx)
                out.append((lines[idx[0]][0] / z, lines[idx[4]][0] / z))
                break
    return out


def missing_staves(doc, score) -> list[tuple[int, float]]:
    """(page, height on the page) of each staff on the picture that was not read."""
    out = []
    for n, page in enumerate(doc):
        read = [st for sy in score.systems if sy.page == n for st in sy.staves]
        for top, bottom in staves_on_picture(page):
            if not any(abs(st.top - top) < 4 and abs(st.bottom - bottom) < 4 for st in read): out.append((n + 1, round(top)))
        fitz.TOOLS.store_shrink(100)
    return out


def page_png(page) -> bytes:
    z = SHOWN_DPI / 72
    return page.get_pixmap(matrix=fitz.Matrix(z, z), colorspace=fitz.csGRAY, alpha=False).tobytes("png")


def sheet_png(page) -> bytes:
    """The page to write a score from: any page, a scan or a manuscript too."""
    z = SHEET_SIDE / max(page.rect.width, page.rect.height)
    p = page.get_pixmap(matrix=fitz.Matrix(z, z), colorspace=fitz.csGRAY, alpha=False)
    return fitz.Pixmap(fitz.csGRAY, p.width, p.height, p.samples.translate(SHEET_GREYS), False).tobytes("png")


def strip_png(page, strip) -> bytes:
    """One staff with its name and its first words, to ask whose it is."""
    z = STRIP_DPI / 72
    return page.get_pixmap(matrix=fitz.Matrix(z, z), colorspace=fitz.csGRAY, alpha=False, clip=fitz.Rect(*strip) & page.rect).tobytes("png")


def scanned(doc) -> bool:
    """Most pages are one big picture."""
    area = lambda b: (b[2] - b[0]) * (b[3] - b[1])
    return sum(sum(area(i["bbox"]) for i in page.get_image_info()) > 0.5 * area(page.rect) for page in doc) * 2 > doc.page_count
