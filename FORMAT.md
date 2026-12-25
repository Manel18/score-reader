# What the reader writes

`{"piece": …, "pictures": {name: PNG in base64}}`, or `{"refused": {"code", "detail"}, "pictures": …}`.

## The piece (`"format": 1`)

Lengths are integers in ticks, 480 to a quarter. Places are PDF points from the top left of the page.

| Field | What it is |
|---|---|
| `reader`, `source` | reader version; `{file, sha256, program}` of the PDF |
| `pages` | `[{w, h}]` |
| `tempo` | quarters a minute, as first printed (80 when none is) |
| `voices` | `[{id, clef}]`: `soprano`, `alto`, `tenor`, `baritone`, `bass`, each also with `1` or `2`; clef `treble`, `treble8` (sounds an octave lower), `bass`, `alto` |
| `systems` | the lines of the score: `{page, sp, x, staves: {voice: {line: [top, bottom], cut: [top, bottom]}}}`; `cut` is the strip with the notes and words of that voice; a line only the instruments play has no `staves` |
| `bars` | `{n, len, time: [4, 4], key, system, x: [from, to], end, rest}`; `key` counts sharps, or flats when negative; `n` 0 is an upbeat; `rest` is a printed rest of several bars, kept as one |
| `notes` | by voice, in order: `{id, bar (index), x, y, len, pitch, words, tie, breath, fermata}`. `pitch` is written pitch as sounded ("Bb4", middle C is C4); none is a rest. `words` has one syllable per verse ("A-" goes on to the next one, "cu‿A" is two words on one note); a note without any carries on the last syllable. A row of words is another verse only where it shares a note with the row above: programs nudge words up and down to make room. A hyphen left out for want of room is put back when the same two syllables have one elsewhere in the piece. `tie` holds it into the next note |
| `questions` | what the reader was not sure of, for the person to look at; ticking the line answers them |
| `signs` | `repeats`, `endings`, `jumps`: practised once, in the order printed |
| `out` | staves left out, soloists and instruments: `[{name, lines}]`; the proof screen lists them |

Kinds of question: `loose` a sharp, flat or natural no note took; `sign` a sign the reader does not know, inside the staff; `align` notes not lined up between voices; `number` the printed bar number disagrees with the count; `key` staves with different keys; `time` no metre found; `range` outside the voice's range; `words` a word no note took; `tie` a tie and a new syllable on the same note; `two` two notes at once, the upper one kept; `cross` cross-shaped heads.

## Why a PDF is refused

The reader refuses where a person checking the piece could not see what is wrong. `code`, with `detail` in brackets:

| Code | What it means |
|---|---|
| `names` (`staves: [{key, page, staff, of, lines, strip, name, same}]`) | the page does not say whose some staves are; answer with the option `names` |
| `bars` (`good`, `total`) | under 90% of the bars add up; the option `force` reads it all the same |
| `shared` (`staves`) | two voices share a staff |
| `voices` (`staves`) | none of the staves is a choir voice |
| `scan` | the pages are pictures |
| `nothing` | no music, or music in a font the reader does not know |
| `staves` (`missing`, `pages`) | a staff printed on the page was not read |
| `long` (`pages`, `most`) | too many pages |
| `slow` | over a minute, or over the memory it may use (only from `serve.py`) |
| `pdf` | the file cannot be opened |
| `crash` (`page`) | the reader failed on it |
