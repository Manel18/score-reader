#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""The score reader as a service. An application sends one PDF at a time over a Unix socket and gets the piece, or why
it could not be read, as JSON (FORMAT.md).

A PDF is a file somebody uploaded, so this is made to run with no network, no other files and nothing to write to (see the
container in README.md), and every PDF is read by a process of its own, with a limit on its time
and memory, that ends with it.

    POST /read?options=<JSON>    the PDF is the body; the options are those of read_piece.py
    POST /page?n=<number>        a picture of one page of the PDF, from 0, whatever is on it
    GET /                        answers when no PDF is being read, with its version: is it alive, and is it a new one?"""
import json
import os
import re
import resource
import signal
import socketserver
import subprocess
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler
from pathlib import Path

SOCKET = os.environ.get("SCORE_READER_SOCKET", "/run/score-reader/reader.sock")
READER = str(Path(__file__).with_name("read_piece.py"))
SECONDS = 60  # the slowest of 159 scores takes 2
MEMORY = 1 << 30  # address space; the largest of them holds 200 MB
LARGEST = 50 << 20  # bytes of PDF
# Read and not imported: the library that opens PDFs is only for the processes that end.
VERSION = re.search(r'^VERSION = "([\d.]+)"', Path(__file__).with_name("scorereader").joinpath("__init__.py").read_text(), re.M)[1]


def limits():
    resource.setrlimit(resource.RLIMIT_CPU, (SECONDS, SECONDS + 5))
    if sys.platform == "linux": resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def read(pdf: bytes, *how: str) -> bytes:
    refused = lambda code: json.dumps({"refused": {"code": code, "detail": {}}, "pictures": {}}).encode()
    try: done = subprocess.run([sys.executable, READER, *how], input=pdf, capture_output=True, timeout=2 * SECONDS, preexec_fn=limits)
    except subprocess.TimeoutExpired: return refused("slow")
    if done.stderr: print(done.stderr.decode(errors="replace")[-2000:].strip(), file=sys.stderr, flush=True)
    if done.returncode in (0, 1) and done.stdout.endswith(b"}"): return done.stdout
    return refused("slow" if done.returncode < 0 else "crash")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self): self.answer(200, json.dumps({"reader": VERSION}).encode())

    def do_POST(self):
        url = urllib.parse.urlsplit(self.path)
        size = int(self.headers.get("Content-Length") or 0)
        asked = lambda key, usual: urllib.parse.parse_qs(url.query).get(key, [usual])[0]
        if url.path == "/read": how = ("--options", asked("options", "{}"))
        elif url.path == "/page" and asked("n", "").isdecimal(): how = ("--page", asked("n", ""))
        else: return self.answer(404, b"{}")
        if not 0 < size <= LARGEST: return self.answer(413, b"{}")
        self.answer(200, read(self.rfile.read(size), *how))

    def answer(self, status: int, body: bytes):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def address_string(self): return "application"
    def log_request(self, *_): pass


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # a container's first process ignores it otherwise: 10 s to stop
    Path(SOCKET).unlink(missing_ok=True)
    with socketserver.UnixStreamServer(SOCKET, Handler) as server:
        os.chmod(SOCKET, 0o666)  # the application is another user; only the two containers share the folder
        print("Score reader ready", file=sys.stderr, flush=True)
        server.serve_forever()
