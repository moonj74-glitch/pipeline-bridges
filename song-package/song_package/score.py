"""Words under the notes, and sheet music as a PDF. Verovio draws it; this file only turns its drawing into a PDF page."""
from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen.canvas import Canvas

_DOC = '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" "http://www.musicxml.org/dtds/partwise.dtd">\n'


def _tree(xml: str):
    return ET.fromstring(xml.split("?>", 1)[1].split("dtd\">", 1)[1] if "<!DOCTYPE" in xml else xml)


def _bars(root):
    """Every bar with how many counts make a quarter note in it. Song Catcher always uses 4; other pages may change it."""
    for part in root.iter("part"):
        quarter = 4
        for bar in part.iter("measure"):
            quarter = int(bar.findtext("attributes/divisions") or quarter)
            yield bar, quarter


def add_words(xml: str, origin: float, bpm: float, words: list[tuple[float, str]], near: float = 0.4):
    """Each sung word goes under the note that starts closest to it. Returns (sheet music, how many words found a note)."""
    root = _tree(xml)
    spots, t = [], 0.0  # t: in quarter notes
    for bar, quarter in _bars(root):
        for note in bar.iter("note"):
            if note.find("pitch") is not None and not any(x.get("type") == "stop" for x in note.findall("tie")):
                spots.append((origin + t * 60 / bpm, note))
            t += int(note.findtext("duration")) / quarter
    under = {}
    for start, word in words:
        if not spots:
            break
        n = min(range(len(spots)), key=lambda k: abs(spots[k][0] - start))
        if abs(spots[n][0] - start) <= near:
            under.setdefault(n, []).append(word)
    for n, said in under.items():
        lyric = ET.SubElement(spots[n][1], "lyric", number="1")
        ET.SubElement(lyric, "syllabic").text = "single"
        ET.SubElement(lyric, "text").text = "\u00a0".join(said)
    return _DOC + ET.tostring(root, encoding="unicode") + "\n", sum(map(len, under.values()))


def tempo_mark(xml: str, bpm: float) -> str:
    """The speed of the recording, for programs that play the page."""
    xml = re.sub(r"<per-minute>[^<]*</per-minute>", f"<per-minute>{round(bpm)}</per-minute>", xml)
    return re.sub(r'<sound tempo="[^"]*"', f'<sound tempo="{round(bpm)}"', xml)


def bass_clef(xml: str, name: str) -> str:
    """Written as bass players read it: bass clef, one octave above how it sounds."""
    xml = xml.replace("<clef><sign>G</sign><line>2</line></clef>",
                      "<clef><sign>F</sign><line>4</line></clef><transpose><diatonic>0</diatonic><chromatic>0</chromatic><octave-change>-1</octave-change></transpose>")
    xml = re.sub(r"<octave>(-?\d+)</octave>", lambda m: f"<octave>{int(m.group(1)) + 1}</octave>", xml)
    return xml.replace("<part-name>Melody</part-name>", f"<part-name>{name}</part-name>")


def _numbers(text):
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?(?:e-?\d+)?", text or "")]


SIGNS = {"\uea64": "b", "\uea66": "#", "\u266d": "b", "\u266f": "#"}  # a flat and a sharp in a chord name


def add_beams(xml: str) -> str:
    """Joins the short notes inside one beat, as printed music does. Song Catcher leaves each with its own flag."""
    root = _tree(xml)
    for bar, quarter in _bars(root):
        t, group, beat = 0, [], None

        def close():
            for n, note in enumerate(group if len(group) > 1 else []):
                beam = ET.Element("beam", number="1")
                beam.text = "begin" if n == 0 else "end" if n == len(group) - 1 else "continue"
                place = next((i for i, x in enumerate(note) if x.tag in ("notations", "lyric")), len(note))
                note.insert(place, beam)
            group.clear()
        for note in bar.iter("note"):
            short = note.find("pitch") is not None and note.findtext("type") in ("eighth", "16th")
            if not short or t // quarter != beat:
                close()
            if short:
                group.append(note)
            beat = t // quarter
            t += int(note.findtext("duration"))
        close()
    return _DOC + ET.tostring(root, encoding="unicode") + "\n"


class _Painter:
    """Draws the few kinds of shape Verovio uses."""

    def __init__(self, page, svg):
        self.page, self.glyphs = page, {}
        for d in svg.iter("defs"):
            for g in d:
                self.glyphs[g.get("id")] = g

    def move(self, node):
        for name, args in re.findall(r"(\w+)\(([^)]*)\)", node.get("transform") or ""):
            v = _numbers(args)
            if name == "translate":
                self.page.translate(v[0], v[1] if len(v) > 1 else 0)
            elif name == "scale":
                self.page.scale(v[0], v[1] if len(v) > 1 else v[0])
            elif name == "rotate":
                if len(v) == 3:
                    self.page.translate(v[1], v[2])
                self.page.rotate(v[0])
                if len(v) == 3:
                    self.page.translate(-v[1], -v[2])

    def path(self, node, glyph=False):
        p, at = self.page.beginPath(), (0.0, 0.0)
        for letter_, args in re.findall(r"([MLHVCQSZ])([^MLHVCQSZ]*)", node.get("d") or ""):
            v = _numbers(args)
            if letter_ == "Z":
                p.close()
            elif letter_ in "HV":
                for x in v:
                    at = (x, at[1]) if letter_ == "H" else (at[0], x)
                    p.lineTo(*at)
            elif letter_ in "ML":
                for i in range(0, len(v) - 1, 2):
                    at = (v[i], v[i + 1])
                    (p.moveTo if letter_ == "M" and i == 0 else p.lineTo)(*at)
            elif letter_ == "C":
                for i in range(0, len(v) - 5, 6):
                    p.curveTo(*v[i:i + 6])
                    at = (v[i + 4], v[i + 5])
            elif letter_ == "Q":
                for i in range(0, len(v) - 3, 4):
                    (x0, y0), (qx, qy, x, y) = at, v[i:i + 4]
                    p.curveTo(x0 + 2 / 3 * (qx - x0), y0 + 2 / 3 * (qy - y0), x + 2 / 3 * (qx - x), y + 2 / 3 * (qy - y), x, y)
                    at = (x, y)
            else:
                raise ValueError(f"Sheet music has a shape this program cannot draw: {letter_}")
        wide = float(_numbers(node.get("stroke-width") or "0")[0])
        self.page.setLineWidth(wide)
        straight = not glyph and not re.search(r"[CQZ]", node.get("d") or "")
        self.page.drawPath(p, stroke=int(wide > 0 and not glyph), fill=int(not straight and node.get("fill") != "none"))

    def text(self, node):
        anchor, x, y = node.get("text-anchor"), float(node.get("x") or 0), float(node.get("y") or 0)
        runs = []
        for t in node.iter():
            if t.text and t.text.strip("\n\r\t "):
                # an accidental comes as one letter of Verovio's own music type, at twice the size
                sign = SIGNS.get(t.text.strip())
                runs.append((sign or t.text.strip("\n\r\t"), None if sign else _numbers(t.get("font-size") or "405")[0]))
        words, size = "".join(r[0] for r in runs), max((r[1] for r in runs if r[1]), default=405)
        if not words.strip():
            return
        if any("\ue000" <= c <= "\uf8ff" for c in words):
            raise ValueError("Sheet music has a sign this program cannot draw.")
        self.page.saveState()
        self.page.translate(x, y)
        self.page.scale(1, -1)
        self.page.setFont("Times-Roman", size)
        {"middle": self.page.drawCentredString, "end": self.page.drawRightString}.get(anchor, self.page.drawString)(0, 0, words)
        self.page.restoreState()

    def draw(self, node):
        if "placeholder" in (node.get("class") or "") or node.tag in ("defs", "style", "desc", "title"):
            return
        self.page.saveState()
        self.move(node)
        if node.tag == "path":
            self.path(node)
        elif node.tag == "use":
            glyph = self.glyphs[node.get("{http://www.w3.org/1999/xlink}href").lstrip("#")]
            self.move(glyph)
            self.path(glyph, glyph=True)
        elif node.tag == "rect":
            self.page.rect(*(float(node.get(k) or 0) for k in ("x", "y", "width", "height")), stroke=0, fill=1)
        elif node.tag == "ellipse":
            cx, cy, rx, ry = (float(node.get(k) or 0) for k in ("cx", "cy", "rx", "ry"))
            self.page.ellipse(cx - rx, cy - ry, cx + rx, cy + ry, stroke=0, fill=1)
        elif node.tag in ("polygon", "polyline"):
            v = _numbers(node.get("points"))
            p = self.page.beginPath()
            for i in range(0, len(v) - 1, 2):
                (p.moveTo if i == 0 else p.lineTo)(v[i], v[i + 1])
            if node.tag == "polygon":
                p.close()
            self.page.setLineWidth(float(_numbers(node.get("stroke-width") or "0")[0]))
            self.page.drawPath(p, stroke=int(node.get("stroke-width") is not None), fill=int(node.tag == "polygon"))
        elif node.tag == "text":
            self.text(node)
        elif node.tag in ("g", "svg"):
            for child in node:
                self.draw(child)
        else:
            raise ValueError(f"Sheet music has a part this program cannot draw: {node.tag}")
        self.page.restoreState()


def write_pdf(path, xml: str, song: dict, kind: str, tempo: str):
    import verovio
    root = _tree(xml)
    for bar in root.iter("measure"):  # the tempo is printed in the heading
        for d in bar.findall("direction"):
            bar.remove(d)
    for name in root.iter("part-name"):
        name.text = ""
    tk = verovio.toolkit()
    verovio.enableLog(verovio.LOG_OFF)
    wide, high = letter
    top, foot, side = 110, 56, 50  # points
    zoom = 0.03  # points for one drawing unit: five lines 180 units apart make a staff 7.6 mm high, the usual size
    tk.setOptions({"pageWidth": int((wide - 2 * side) / zoom / 10), "pageHeight": int((high - top - foot) / zoom / 10), "scale": 100,
                   "pageMarginLeft": 0, "pageMarginRight": 0, "pageMarginTop": 0, "pageMarginBottom": 0, "header": "none",
                   "footer": "none", "breaks": "auto", "spacingStaff": 8, "spacingSystem": 10, "lyricSize": 4.5})
    if not tk.loadData(_DOC + ET.tostring(root, encoding="unicode")):
        raise ValueError("The sheet music could not be drawn.")
    page = Canvas(str(path), pagesize=letter)
    page.setTitle(f"{song['title']} - {kind}")
    page.setAuthor(song["by"])
    pages = tk.getPageCount()
    for n in range(1, pages + 1):
        text = tk.renderToSVG(n)
        for _, (prefix, uri) in ET.iterparse(io.StringIO(text), events=["start-ns"]):
            ET.register_namespace(prefix, uri)
        svg = ET.fromstring(text)
        for e in svg.iter():
            e.tag = e.tag.split("}")[-1]
        page.setFont("Times-Bold", 16)
        page.drawString(side, high - 50, song["title"])
        page.setFont("Times-Roman", 11)
        page.drawString(side, high - 66, kind)
        page.drawString(side, high - 80, f"Written By {song['by']}")
        page.drawRightString(wide - side, high - 50, tempo)
        page.drawRightString(wide - side, high - 66, "DRAFT - check it by ear")
        if pages > 1:
            page.drawRightString(wide - side, high - 80, f"{n} of {pages}")
        page.setFont("Times-Roman", 9)
        page.drawString(side, 38, song["foot"])
        if song.get("notice"):
            page.drawString(side, 27, song["notice"])
        page.saveState()
        page.translate(side, high - top)
        page.scale(zoom, -zoom)
        _Painter(page, svg).draw(next(e for e in svg.iter("svg") if "definition-scale" in (e.get("class") or "")))
        page.restoreState()
        page.showPage()
    page.save()
    return pages
