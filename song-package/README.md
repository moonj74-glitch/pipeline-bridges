# Song Package Maker

One finished AI-written song in, every file that belongs with it out. For Jason's rule of December 29, 2026: when he says an
AI-written song is done, the package comes with it. Only for new AI-written songs, never for his own recordings.

Claude (claude-opus-5-6), January 1, 2027. Version 0.1.0, not yet used on a real song.

## Plain guide

Put the finished song, its stems and a text file with the words in one place, with every chorus written out as it is sung. Run
the command below. You get a new folder with the song, the stems, the lyric sheet, the chord sheet, MIDI, sheet music and
the lead chart. Open `READ ME FIRST.txt`: it says what is there, what is missing, and what a person has to check by ear.

```
py -m song_package make --song "C:\...\Song.wav" --stems "C:\...\Stems" --lyrics "C:\...\Song.txt" ^
   --title "The Title" --by "Jason Moon" --year 2026 --out "C:\...\The Title - Package"
```

Add `--tempo 96` and `--key "G major"` when they are known: everything gets better. `--json` prints the answer for a program.
It ends with 0 when nothing is missing, 1 when something is, 2 when it could not start.

## What comes out

| Folder | What | How it is made |
|---|---|---|
| 1 Song, 2 Stems | exact copies, checked | |
| 3 Lyric sheet | PDF and Word | the layout of Jason's songbooks |
| 4 Chord sheet | the same, with chords over the words. DRAFT | Song Catcher hears the chords, Lyric Timer says when each word is sung |
| 5 MIDI and guitar tab | the melody; bass and lead guitar if they have a stem; at the times of the recording. DRAFT | Song Catcher |
| 6 Sheet music | the same parts, PDF and MusicXML. DRAFT | Song Catcher, drawn by Verovio |
| 7 Lead chart | melody, chords and words. DRAFT | both |
| 8 Heard by the computer | the song with the beat counted, the raw results, and `package.json` with a fingerprint of every file | |

The songbook layout: title, "Chords" on the chord sheet, the date, "Written By", verses with an empty line between them, a
chorus printed once and after that only "(Chorus)" or "(Chorus) x2", "(c) Full Moon Music" and the year at the foot. One
addition: the AI notice under it. The same two lines are in the MIDI files, the MusicXML files, the tab and READ ME FIRST.

## What it does not do

- It does not split a song. Stems come with the song, or from a separator.
- It never guesses who wrote a song, or the year. They are typed in, from the Credits Ledger.
- A line that Lyric Timer is not sure about gets no chords, and the page says how many lines that is.
- With stems the chords are heard in the band alone (all stems but the voices and the drums), or else in a file that is
  called Instrumental. The finished song lying among its stems is not counted as a stem. Without them a loud voice can put notes of the tune into the chords. In a real song with a known
  chart 138 of 192 half bars were right from the stems, and 122 from the whole song.
- Chords read as plain major and minor. A part that plays several notes at once (keys, strummed guitar) is not written down
  note for note. The rhythm is rounded to sixteenth notes. Bars have four beats unless `--beats 3` (a waltz) says otherwise.
- **Bar lines.** The beat is heard in the whole song and followed through it, also when the band speeds up or slows down. A
  bar begins where the harmony changes and the low drum comes in. When the song does not tell that clearly, the sheet music
  and the lead chart are left out and named under MISSING; the chord sheet, MIDI and tab do not need bars. Either way
  folder 8 has the song with every beat counted: the high click should fall on 1. If it falls on 2, 3 or 4, READ ME FIRST
  says which `--bar-one` to give; several seconds can be given when it moves later in the song. In 24 made-up
  songs without drums that were made to be unclear, this put the bars right in 18 (13 before); in the other 6 the clicks
  fell between the beats for a part of the song, and that cannot be set by hand yet. One bar may be a beat longer or shorter; the page
  says where. In 240 made-up band songs that it was not set
  on, the bars were right in 144, right but for a stretch that the page names as uncertain in 4, left out in 89 (60 songs were
  made to be unclear) and wrong in 3. In those 3, and in 94 others, only the chord changes told where a bar begins;
  the page says so when that is the case. When it says nothing that is no proof: in a real song with known bars the
  drums and the bass pointed to beat 3. Of twelve real songs it gave bars for 5, and nobody has checked those by ear yet,
  so look before anyone plays. About
  one song in six was read at double speed.
- The PDFs show Western letters only. The Word files show all.

## Needs

Python 3.11 or newer with `numpy`, `reportlab`, `python-docx` and `verovio` (all free, all allowed for commercial use); Node and FFmpeg;
Song Catcher's source (`--song-catcher`, or the setting `SONG_CATCHER`, or `CodeTests\song-catcher-private`); and Lyric Timer
from branch `claude/20270101-repeated-words`, the first version that gives a time for each word. If it runs on another
Python, `LYRIC_TIMER_PYTHON` and `LYRIC_TIMER_PATH` say which one; Jason's Tools sets both.

## Tests

`py -m pytest -q`. A made-up song with made-up words and sounds made with numbers goes the whole road: the right chords must
stand over the right words, and every sung word must stand under the right note. Lyric Timer's answer is made up there, so
the tests need no speech model. No real song has been used.
