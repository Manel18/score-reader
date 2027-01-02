# SPDX-License-Identifier: AGPL-3.0-only
"""Reads a score PDF made by notation software: the music is characters of a music font at exact places, plus lines for
staves, stems, barlines and beams. It reads; it does not recognise pictures: a scanned page gives nothing."""
from __future__ import annotations

import collections
import sys
import traceback

import fitz

from . import piece as pieces
from .bars import finish
from .glyphs import font_plan
from .model import Score
from .page import extract_page, printed_tempo
from .picture import missing_staves, page_png, scanned, sheet_png, strip_png
from .piece import Refused
from .system import read_page

VERSION = "1.7.0"  # goes with every piece; raise it when a change makes the reader read something differently
MOST_PAGES = 120


def read_doc(doc, path: str = "") -> Score:
    score = Score(path, pages=doc.page_count)
    plan = font_plan(doc)
    families = collections.Counter((t, p) for (t, _, p) in plan.values() if t)
    if families: score.family, score.program = families.most_common(1)[0][0]
    state: dict = {}
    for pno, page in enumerate(doc):
        try:
            pd = extract_page(page, plan)
            found = read_page(score, pd, pno, page.rect.width, state)
            score.tempo = score.tempo or printed_tempo(pd)
            score.systems += found
        except Exception:
            score.problem("crash", pno + 1, traceback.format_exc(limit=3)[-400:])
        fitz.TOOLS.store_shrink(100)  # what MuPDF keeps for later pages: a long score took 600 MB
    finish(score)
    return score


def read_pdf(path: str) -> Score:
    return read_doc(fitz.open(path), path)


def open_pdf(pdf: bytes):
    try: doc = fitz.open(stream=pdf, filetype="pdf")
    except Exception: raise Refused("pdf") from None
    if doc.needs_pass or not doc.page_count: raise Refused("pdf")
    if doc.page_count > MOST_PAGES: raise Refused("long", pages=doc.page_count, most=MOST_PAGES)
    return doc


def sheet_page(pdf: bytes, n: int) -> dict:
    """How big the pages of a PDF are, and a picture of one of them (none, when there is no such page). It reads nothing, so
    it is there for a scan and a manuscript too."""
    doc = open_pdf(pdf)
    return {"pages": [{"w": p.rect.width, "h": p.rect.height} for p in doc], "pictures": {str(n): sheet_png(doc[n])} if 0 <= n < doc.page_count else {}}


def read_piece(pdf: bytes, name: str = "", names: dict[str, str] | None = None, force: bool = False, pictures: bool = True) -> tuple[dict, list[str]]:
    """The PDF as a piece ready to be proofed, with the pictures of its pages, and remarks on what was left out.
    Raises Refused where a person could not see what is wrong on the proof screen. `names` are a person's answers to an
    earlier "names" refusal; `force` goes on although many bars do not add up."""
    doc = open_pdf(pdf)
    score = read_doc(doc, name)
    crashed = [p for p in score.problems if p[0] == "crash"]
    if crashed:
        print(crashed[0][2], file=sys.stderr)
        raise Refused("crash", page=crashed[0][1])
    if not any(sy.measures for sy in score.systems): raise Refused("scan" if scanned(doc) else "nothing")
    missing = collections.Counter(page for page, _ in missing_staves(doc, score)) | collections.Counter(score.unread)
    if missing: raise Refused("staves", missing=missing.total(), pages=sorted(missing))
    try: piece, remarks = pieces.build(score, [(p.rect.width, p.rect.height) for p in doc], names)
    except Refused as why:
        if why.code == "names" and pictures: why.pictures = {str(i): strip_png(doc[q["page"]], q["strip"]) for i, q in enumerate(why.detail["staves"])}
        raise
    good, total = pieces.adding_up(piece)
    remarks.append(f"{good} of {total} bars add up; {len(piece['questions'])} questions")
    if good < pieces.GOOD_ENOUGH * total and not force: raise Refused("bars", good=good, total=total)
    piece["reader"], piece["source"] = VERSION, pieces.source(pdf, name, score)
    bundle = {"piece": piece}
    if pictures: bundle["pictures"] = {str(n): page_png(doc[n]) for n in sorted({s["page"] for s in piece["systems"]})}
    return bundle, remarks
