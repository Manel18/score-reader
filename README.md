# Score reader

Turns a sheet-music PDF of choir music, made by Sibelius, Finale or MuseScore, into JSON: voices, bars, notes and words, with the place of each on the page. It reads the characters and lines in the PDF; it does not recognise pictures, so a scan gives nothing.

It is right nearly always, but its mistakes can be silent: a bar can add up and be wrong. Let a person who reads music check each piece. What it was not sure of comes out as `questions`.

It was written for a choir's portal, where members practise their part from the pieces it reads. What it writes and why it refuses a PDF: [FORMAT.md](FORMAT.md).

## One PDF

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python read_piece.py score.pdf > piece.json
.venv/bin/python read_piece.py --page 0 score.pdf > page.json    # a picture of that page, whatever is on it
```

`--options '{"names": {"name:coro": "alto"}, "force": true}'` answers what the reader asked and goes on although many bars do not add up.

## As a service

```bash
SCORE_READER_SOCKET=/tmp/reader.sock .venv/bin/python serve.py
curl --unix-socket /tmp/reader.sock --data-binary @score.pdf http://reader/read
curl --unix-socket /tmp/reader.sock --data-binary @score.pdf 'http://reader/page?n=0'
curl --unix-socket /tmp/reader.sock http://reader/    # is it alive? No answer while it reads a PDF
```

For PDFs that other people upload, run it in the container of the `Dockerfile`, with nothing else in reach:

```yaml
score-reader:
  build: .
  network_mode: none
  read_only: true
  tmpfs: ["/tmp:size=64m"]
  cap_drop: [ALL]
  security_opt: ["no-new-privileges:true"]
  mem_limit: 512m
  memswap_limit: 512m
  cpus: 1
  pids_limit: 32
  volumes: ["score-reader:/run/score-reader"]   # shared with the application, for the socket
```

Each PDF is read by a process of its own that ends with it (60 s of processor, 1 GB of address space).

## Files

| File | What it does |
|---|---|
| `serve.py` | the service: one process for each PDF, with its limits |
| `read_piece.py` | one PDF in, one JSON out |
| `scorereader/` | |
| `glyphs.py` | which character of which music font is which sign |
| `page.py` | everything on a page: signs, words, lines, beams, curves |
| `staves.py`, `system.py` | staves, of five lines and of one, lines of the score, clefs, keys, notes and rests |
| `words.py` | syllables under notes, ties |
| `bars.py` | voices, triplets, metre, whether bars add up |
| `order.py` | repeats, endings and jumps: in which order the bars are sung |
| `names.py` | whose staff it is |
| `piece.py` | the stored format and the questions |
| `picture.py` | staves counted on the picture of the page; the pictures themselves |

A change that reads scores differently needs a higher `VERSION` in `scorereader/__init__.py`.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests
```

They draw small pages by hand (`tests/engraver.py`). Scores are copyrighted: no PDF, page picture or transcribed piece belongs in this repository.

## Licence

[GNU Affero General Public License, version 3](LICENSE), as is [PyMuPDF](https://github.com/pymupdf/PyMuPDF), the library it reads PDFs with. If people use your copy over a network, they must be able to get its source.
