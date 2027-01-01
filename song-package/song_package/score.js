'use strict';
// Notes and chords in (JSON on stdin), sheet music and MIDI out (JSON on stdout), with Song Catcher's own engine.
// notes are in even beats for the page; heard are the same notes at their real times, for the MIDI file.
// Claude (claude-opus-5-6), 2027-01-01.   node score.js SONG_CATCHER_FOLDER
const path = require('node:path'), fs = require('node:fs');
const home = path.resolve(process.argv[2], 'song-catcher');
const SC = require(path.join(home, 'detect.js')), SongLib = require(path.join(home, 'songs.js'));
const ask = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = ask.map(({ notes, title, bpm, key, chords, beats, origin, heard, tempo }) => {
  const score = SongLib.musicXML(notes, { title, bpm, key: key || '', chords: chords || [], beatsPerBar: beats || 4, origin });
  return { xml: score.xml.replace('pitches as corrected', 'pitches as heard, not corrected yet'), origin: score.scoreOriginSeconds,
    midi: Buffer.from(SC.midiFile(heard || notes, 0, undefined, { bpm: tempo || bpm, title })).toString('base64') };
});
process.stdout.write(JSON.stringify(out));
