import xml.etree.ElementTree as ET

from song_package.score import add_words


def test_note_times_respect_declared_musicxml_divisions():
    # Two divisions per quarter at 120 BPM: the notes begin at 0, .5 and 1 s.
    notes = "".join(f"<note><pitch><step>{s}</step><octave>4</octave></pitch>"
                    "<duration>2</duration></note>" for s in "CDE")
    xml = ('<score-partwise><part id="P"><measure number="1">'
           '<attributes><divisions>2</divisions></attributes>' + notes +
           '</measure></part></score-partwise>')
    result, _ = add_words(xml, 0, 120, [(.5, "glow")])
    assert ET.fromstring(result).findall(".//note")[1].findtext("lyric/text") == "glow"
