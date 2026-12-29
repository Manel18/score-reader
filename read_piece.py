#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Reads one score PDF, from a file or the input, into JSON (FORMAT.md).

    read_piece.py score.pdf > piece.json
    read_piece.py --page 0 score.pdf > page.json     only a picture of that page, whatever is on it

serve.py runs this for each PDF it gets. A PDF that cannot become a piece gives {"refused": {"code", "detail"}}
and exit code 1. `--options` is JSON: {"name": the file's name, "names": {key: voice}, "force": true}."""
import argparse
import base64
import json
import sys

from scorereader import read_piece, sheet_page
from scorereader.piece import Refused


def main() -> int:
    parser = argparse.ArgumentParser(description="Read a score PDF into a piece to be proofed.")
    parser.add_argument("pdf", nargs="?", default="-")
    parser.add_argument("--options", default="{}", type=json.loads)
    parser.add_argument("--page", type=int)
    args = parser.parse_args()
    if args.pdf == "-": pdf = sys.stdin.buffer.read()
    else:
        with open(args.pdf, "rb") as f: pdf = f.read()
    try:
        if args.page is not None: answer, remarks = sheet_page(pdf, args.page), []
        else: answer, remarks = read_piece(pdf, args.options.get("name") or args.pdf.rsplit("/", 1)[-1], args.options.get("names"), args.options.get("force") is True)
    except Refused as why: answer, remarks = {"refused": {"code": why.code, "detail": why.detail}, "pictures": why.pictures}, [f"refused: {why}"]
    for remark in remarks: print(remark, file=sys.stderr)
    answer["pictures"] = {n: base64.b64encode(png).decode() for n, png in answer["pictures"].items()}
    json.dump(answer, sys.stdout, ensure_ascii=False, separators=(",", ":"))
    return 1 if "refused" in answer else 0


if __name__ == "__main__":
    sys.exit(main())
