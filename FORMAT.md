# What the reader writes

`{"piece": …, "pictures": {name: PNG in base64}}`, or `{"refused": {"code", "detail"}, "pictures": …}`.

Asked for a page only: `{"pages": [{w, h}], "pictures": {number: PNG in base64}}`, for any PDF that opens: a scan and a manuscript too, for whoever writes the score by hand with the page beside it. The longer side has 3000 pixels, in 16 greys.

## The piece (`"format": 1`)

Lengths are integers in ticks, 480 to a quarter. Places are PDF points from the top left of the page.

| Field | What it is |
|---|---|
| `reader`, `source` | reader version; `{file, sha256, program}` of the PDF |
| `pages` | `[{w, h}]` |
| `tempo` | quarters a minute, as first printed (80 when none is) |
| `voices` | `[{id, clef}]`: `soprano`, `alto`, `tenor`, `baritone`, `bass`, each also with `1`, `2` or `3`; a soloist is `solo`, `soloTenor`, `soloSoprano3`; clef `treble`, `treble8` (sounds an octave lower), `bass`, `alto` |
| `systems` | the lines of the score: `{page, sp, x, staves: {voice: {line: [top, bottom], cut: [top, bottom]}}}`; `cut` is the strip with the notes and words of that voice; a line only the instruments play has no `staves`. All who sing from one staff have the same strip. A staff has as many singers as it takes to leave no printed note out: "S. A." can be `soprano1`, `soprano2`, `alto1` and `alto2`. A voice that divides anywhere is that many (up to three, nine soloists) in the whole piece, number 1 the highest; where it does not divide they have the same notes. The same where only some lines number it ("Soprano", then "S 1" and "S 2"): the plain name is all of them, or those the line does not name. It stays `soprano` only beside staves of all its numbers. A soloist is a voice of their own: `solo`, or `soloTenor` when the score says of which voice, and with a number (`solo1`, `soloSoprano2`) when several have the same name, two at once or in different clefs; the first to sing is 1. They stand where they are printed, sing nothing where they have no staff (a staff can also stop in the middle of the line: from there on the voice rests), and are never half of a voice |
| `bars` | `{n, len, time: [4, 4], key, system, x: [from, to], end, rest}`; `key` counts sharps, or flats when negative; `n` is the printed number, 0 for an upbeat the print does not count; `rest` is a printed rest of several bars, kept as one; `end` is the barline: `single`, `double`, `final`, `open`, `between` (drawn between the staves only), or `repeat`. The signs that say in which order the bars are sung are below |
| `notes` | by voice, in order: `{id, bar (index), x, y, len, pitch, words, tie, or, breath, fermata, improvise, spoken}`. `pitch` is written pitch as sounded ("Bb4", middle C is C4); none is a rest. `improvise` is on a rest only: a bar printed as slashes, which the singer makes up. `spoken` is on a note without a pitch, spoken, clapped or stamped: a note on a staff of one line, or under a clef without a pitch. Its `pitch` is then the middle line of the voice's clef, which only says where its head is drawn. A staff may go from five lines to one and back in the middle of a line of the score. `words` has one syllable per verse ("A-" goes on to the next one, "cu‿A" is two words on one note); a note without any carries on the last syllable. A row of words is another verse only where it shares a note with the row above: programs nudge words up and down to make room. A hyphen left out for want of room is put back when the same two syllables have one elsewhere in the piece. `tie` holds it into the next note. On a staff with two voices the stems tell them apart, a note printed once is for both, and words above the staff are for the upper voice only. In a chord the highest note is the first singer's and the lowest the last one's. The ids of the second, third… singer from the top end in `.2`, `.3`…, so one printed note has the same place in all of them. `or: {pitch, y, tie}` is on the two notes that depend on who sings **the middle note**: three on one stem for two voices that both divide are the upper voice's first, the lower voice's last, and one the page gives to nobody. `pitch` is as if the upper voice's second singer had it, `or` as if the lower voice's first one did |
| `questions` | what the reader was not sure of, for the person to look at; ticking the line answers them |
| `signs` | which of `repeats`, `endings`, `jumps` the piece has; the bars say where |
| `out` | staves left out, those of instruments: `[{name, lines}]`; the proof screen lists them. A staff that has one line all through and the name of something that is struck is one of them; without a name it is asked about |

### In which order the bars are sung

Fields of a bar, each only where the sign is printed:

| Field | What it means |
|---|---|
| `start: "repeat"` | a repeat begins with this bar |
| `end: "repeat"` | this bar closes a repeat. Without a `start` before it, it goes back to the beginning, or to after the repeat before |
| `ending: [1, 2]` | the times through on which the bar is sung, from the bracket over it ("1.2."); every bar under the bracket has it |
| `sign: "segno"`, `"coda"` | a place that is jumped to, printed over the beginning of this bar |
| `jump` | after this bar back to the beginning (`dc`) or to the segno (`ds`), and then to the end, to the Fine (`dc-fine`, `ds-fine`) or to the coda (`dc-coda`, `ds-coda`). A bare "D.C." with a "Fine" on its way is `dc-fine` |
| `stop: "fine"`, `"coda"` | on the way back after a jump: the piece ends after this bar, or leaves after it for the bar with `sign: "coda"` |

A first ending whose stroke stops short goes to the repeat that closes it. How often a repeat is sung when words say so ("Repetir 4x") is not read, nor is a Fine in the middle of a bar: it counts for the whole bar, with a question.

Kinds of question: `loose` a sharp, flat or natural no note took; `sign` a sign the reader does not know, inside the staff; `align` notes not lined up between voices; `number` the printed bar number disagrees with the count; `key` staves with different keys; `time` no metre found; `range` outside the voice's range; `words` a word no note took; `tie` a tie and a new syllable on the same note; `two` a note nobody has: a voice printed as "S. 1" that divides although there is an "S. 2", or more notes at once than the voices of the staff can divide into; `cross` cross-shaped heads on a staff of five lines, where they may have a pitch; `order` a repeat, an ending or a jump that makes no sense with the others (a second ending without a first, "D.S." without a segno) or whose bar is not clear, `text` being the field of the bar.

## Why a PDF is refused

The reader refuses where a person checking the piece could not see what is wrong. `code`, with `detail` in brackets:

| Code | What it means |
|---|---|
| `names` (`staves: [{key, page, staff, of, lines, strip, name, same, two, guess}]`) | the page does not say whose some staves are; answer with the option `names`: `{key: voice}`, two voices as `soprano+alto` (upper first), or `-` to leave the staff out. `two` says it has two notes at once in many bars, and `guess` is the likely answer |
| `bars` (`good`, `total`) | under 90% of the bars add up; the option `force` reads it all the same |
| `voices` (`staves`) | none of the staves is a choir voice |
| `scan` | the pages are pictures |
| `nothing` | no music, or music in a font the reader does not know |
| `staves` (`missing`, `pages`) | a staff printed on the page was not read, or notes are printed where no staff was found |
| `long` (`pages`, `most`) | too many pages |
| `slow` | over a minute, or over the memory it may use (only from `serve.py`) |
| `pdf` | the file cannot be opened |
| `crash` (`page`) | the reader failed on it |
