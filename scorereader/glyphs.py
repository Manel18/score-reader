"""Music fonts: which character is which sign, one table for each family of fonts that share a layout."""
from __future__ import annotations

import collections
import re

# "sonata": Adobe Sonata's layout, kept by Sibelius (Opus, Helsinki, Inkpen2, Reprise) and Finale (Maestro, Petrucci,
# Engraver, Choral). "smufl": the standard layout of Bravura, Leland and MuseScore 2.1+. "mscore1": MuseScore 1 and 2.0.
DIGITS = {0x30 + i: f"digit{i}" for i in range(10)}
SONATA = {
    0x26: "clef_g", 0x3F: "clef_f", 0x42: "clef_c", 0x56: "clef_g8", 0x2F: "clef_none",
    0xCF: "head_black", 0xFA: "head_half", 0x77: "head_whole", 0xC0: "head_x", 0xE2: "head_x", 0x4F: "head_xhalf",
    0xCE: "rest_4", 0xE4: "rest_8", 0xC5: "rest_16", 0xEE: "rest_2", 0xB7: "rest_1", 0xA8: "rest_32",
    0x23: "sharp", 0x62: "flat", 0x6E: "natural", 0xBA: "dflat", 0xDC: "dsharp",
    0x6A: "flag8u", 0x4A: "flag8d", 0x72: "flag16u", 0x52: "flag16d",
    0x2E: "dot", 0x63: "common", 0x43: "cut", 0x55: "fermata", 0x75: "fermata", 0x2C: "breath",
    0x25: "segno", 0xDE: "coda", **DIGITS,
    0x4E: "natural", 0x41: "flat", 0x61: "sharp",  # the same signs between brackets, as a reminder
    0x22: "breath",  # two slanted strokes: a cut
}
SMUFL = {
    0xE050: "clef_g", 0xE052: "clef_g8", 0xE062: "clef_f", 0xE05C: "clef_c", 0xE069: "clef_none", 0xE06A: "clef_none",
    0xE0A4: "head_black", 0xE0A3: "head_half", 0xE0A2: "head_whole", 0xE0A9: "head_x",
    0xE4E5: "rest_4", 0xE4E6: "rest_8", 0xE4E7: "rest_16", 0xE4E4: "rest_2", 0xE4E3: "rest_1", 0xE4E8: "rest_32",
    0xE262: "sharp", 0xE260: "flat", 0xE261: "natural", 0xE264: "dflat", 0xE263: "dsharp",
    0xE240: "flag8u", 0xE241: "flag8d", 0xE242: "flag16u", 0xE243: "flag16d",
    0xE1E7: "dot", 0xE08A: "common", 0xE08B: "cut", 0xE4C0: "fermata", 0xE4C1: "fermata", 0xE4CE: "breath", 0xE4D1: "breath",
    0xE100: "slash", 0xE101: "slash", 0xE047: "segno", 0xE048: "coda", 0xE044: "repeat_dot", **{0xE080 + i: f"digit{i}" for i in range(10)},
}
MSCORE1 = {
    0xE19E: "clef_g", 0xE1D7: "clef_g8", 0xE19C: "clef_f",
    0xE12D: "head_black", 0xE12C: "head_half", 0xE12B: "head_whole",
    0xE107: "rest_4", 0xE109: "rest_8", 0xE10A: "rest_16", 0xE101: "rest_2", 0xE100: "rest_1",
    0xE10E: "sharp", 0xE114: "flat", 0xE113: "natural",
    0xE190: "flag8u", 0xE194: "flag8d", 0xE191: "flag16u", 0xE195: "flag16d",
    0xE127: "dot", 0xE158: "fermata", 0xE159: "fermata", 0xE17A: "breath", 0xE18E: "breath", **DIGITS,
}
TABLES = {"sonata": SONATA, "smufl": SMUFL, "mscore1": MSCORE1}
# Signs that say nothing about pitch, length or words: accents, loudness, the ends of brackets. Any other sign inside a
# staff that the tables above do not know is asked about, never passed over in silence.
QUIET = {
    "sonata": {ord(c) for c in ">-^v_FPfpmzsSZ'\"()"} | {0xB9, 0xB8, 0xF0, 0xEA, 0xEB, 0xEC, 0xC4, 0xA7, 0x9F, 0xAC, 0xAE},
    "smufl": set(range(0xE4A0, 0xE4C0)) | set(range(0xE520, 0xE550)) | {0xE003, 0xE004, 0xE043},
    "mscore1": {0xE1AD, 0xE1AE, 0xE11D, 0xE11E, 0xE161, 0xE162, 0xE163, 0xE164, 0xE165, 0xE166} | set(range(0xE15A, 0xE160)),
}
NAMED = [
    (re.compile(r"^(Opus|Helsinki|Inkpen2?|Reprise)(Std|Regular)?$", re.I), "sonata", "Sibelius"),
    (re.compile(r"^(Maestro|Petrucci|Engraver ?Font ?Set|Sonata|Choral)$", re.I), "sonata", "Finale"),
    (re.compile(r"^(Leland|Bravura)(Regular)?$", re.I), "smufl", "MuseScore"),
    (re.compile(r"^MScore(-20)?(Regular)?$", re.I), "mscore?", "MuseScore"),
]
SPECIALS = {0xAA: "dot", 0x56: "slash", 0x59: "head_xhalf"}  # the signs of these fonts that are music; the last is a cross in a circle
SPECIAL = re.compile(r"^(Opus|Helsinki|Inkpen2?|Reprise) ?Special(Extra)?(Std|Regular)?$", re.I)
TUPLET_FONT = re.compile(r"^(Opus|Helsinki|Inkpen2?|Reprise) ?Text(Std|Regular)?$", re.I)
ANY_MUSIC = re.compile(r"opus|helsinki|inkpen|reprise|maestro|petrucci|engraver|sonata|mscore|bravura|leland|emmentaler|capella|gonville|feta|choral", re.I)
# Characters of the Symbol encoding, which some Mac exports use for a music font's letters.
SYMBOL = dict(zip("ΑΒΧΔΕΦΓΗΙϑΚΛΜΝΟΠΘΡΣΤΥςΩΞΨΖαβχδεφγηιϕκλμνοπθρστυϖωξψζ∀∃∋−≅∴⊥∼",
                  "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz\"$'-@\\^~"))

HYPHENS = ("-", "\u2010", "\u2011", "\u2013")


def strip_subset(font: str) -> str:
    return re.sub(r"^[A-Z]{6}\+", "", font)


def font_plan(doc) -> dict:
    """For each music font of the document: (table, how its characters are encoded, program)."""
    seen = collections.defaultdict(collections.Counter)
    for page in doc:
        for b in page.get_text("rawdict", flags=0)["blocks"]:
            for l in b.get("lines", []):
                for s in l["spans"]:
                    seen[strip_subset(s["font"])].update(ord(c["c"]) for c in s["chars"])
    plan = {}
    for fn, cps in seen.items():
        table = program = None
        for pat, t, prog in NAMED:
            if pat.match(fn): table, program = t, prog
        if table == "mscore?": table = "smufl" if cps[0xE0A4] + cps[0xE0A3] > cps[0xE12D] + cps[0xE12C] else "mscore1"
        if table is None and not ANY_MUSIC.search(fn):
            # A font whose name was lost on the way ("CIDFont+F1" from Microsoft Print To PDF): known by what it holds.
            n = sum(cps.values())
            if n >= 20 and (cps[0xF0CF] + cps[0xF0FA] + cps[0xF077]) > 0.2 * n: table, program = "sonata", "unnamed (Sonata layout)"
            elif n >= 20 and (cps[0xE0A4] + cps[0xE0A3]) > 0.2 * n: table, program = "smufl", "unnamed (SMuFL)"
            elif n >= 2 and (cps[0xF0AA] + cps[0xF0A1] + cps[0xF0A2] + cps[0xF0DC]) > 0.5 * n: table, program = "special", "unnamed (Sibelius special)"
        if table is None and not SPECIAL.match(fn) and not TUPLET_FONT.match(fn): continue
        high = [c for c in cps if c >= 0x100 and not 0xE000 <= c <= 0xF8FF]
        greek = [c for c in high if chr(c) in SYMBOL]
        mode = "symbol" if greek and len(greek) >= len(high) / 2 else "mac" if high else "latin"
        plan[fn] = (table, mode, program)
    return plan


def norm_code(cp: int, mode: str) -> int:
    if 0xF000 <= cp <= 0xF0FF: return cp - 0xF000
    if cp < 0x80 or 0xE000 <= cp <= 0xF8FF: return cp
    if mode == "symbol" and chr(cp) in SYMBOL: return ord(SYMBOL[chr(cp)])
    if mode in ("mac", "symbol"):
        try: return chr(cp).encode("mac_roman")[0]
        except Exception: return cp
    return cp
