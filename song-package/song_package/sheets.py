"""The lyric sheet and the chord sheet, as a PDF and as a Word file with the same layout.
The layout is Jason's own, from his songbooks: title, "Chords", the date, "Written By", verses with an empty line between
them, "(Chorus)" printed out once, and "(c) Full Moon Music <year>" at the foot. Nothing else is on the page."""
from __future__ import annotations

from reportlab.lib.pagesizes import letter
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

WIDE, HIGH = letter
SIDE, TOP, FOOT = 72, 64, 64
PLAIN, BOLD = "Times-Roman", "Times-Bold"


def readable(text: str) -> bool:
    """Can the PDF's standard type show every letter?"""
    try:
        text.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False


def _spots(text, over, size):
    """Where each chord starts, in points. Two chords never touch."""
    spots, free = [], 0
    for at, name in over or []:
        x = max(stringWidth(text[:at].rstrip("\n").ljust(at), PLAIN, size), free)
        spots.append((x, name))
        free = x + stringWidth(name + "  ", BOLD, size)
    return spots


def _reach(row, size):
    """How far to the right this row goes."""
    end = stringWidth(row[1], PLAIN, size)
    return max([end] + [x + stringWidth(name, BOLD, size) for x, name in _spots(row[1], row[2], size)]) if row[0] == "chords" else end


def _wrapped(body, size):
    """A line that is too long for the page goes on below, and its chords go with their words."""
    for row in body:
        while row[0] in ("text", "chords") and _reach(row, size) > WIDE - 2 * SIDE:
            text = row[1]
            cuts = [i for i, c in enumerate(text) if c == " " and 0 < i < len(text) - 1]
            parts = {i: (row[0], text[:i], *([[(at, n) for at, n in row[2] or [] if at <= i]] if row[0] == "chords" else [])) for i in cuts}
            cut = max((i for i in cuts if _reach(parts[i], size) <= WIDE - 2 * SIDE), default=None)
            if cut is None:
                break
            yield parts[cut]
            row = (row[0], text[cut + 1:], *([[(at - cut - 1, n) for at, n in row[2] or [] if at > cut]] if row[0] == "chords" else []))
        yield row


def rows(song: dict, parts: list, chords: bool) -> list:
    """("text", line) or ("chords", line, [(letter, chord)]) or ("gap",), top to bottom."""
    out = [("title", song["title"])]
    if chords:
        out.append(("text", "Chords"))
    out += [("text", line) for line in (song.get("date"), f"Written By {song['by']}") if line]
    for part in parts:
        out.append(("gap",))
        if part["mark"]:
            out.append(("text", part["mark"]))
            if part["lines"] and chords:
                out.append(("gap",))
        for _, text, over in part["lines"] if chords or not part.get("lifted") else []:
            out.append(("chords", text, over) if chords else ("text", text))
    return out


def _height(row, size):
    return {"title": 22, "gap": size * 1.1, "text": size * 1.25, "chords": size * 2.75}[row[0]]


def write_pdf(path, song, parts, chords):
    body = rows(song, parts, chords)
    room = HIGH - TOP - FOOT - 20
    widest = lambda size: max((_reach(r, size) for r in body if r[0] in ("text", "chords")), default=0)
    size = next((s / 2 for s in range(24, 19, -1) if sum(_height(r, s / 2) for r in body) <= room and widest(s / 2) <= WIDE - 2 * SIDE), None)
    if size is None:  # it does not fit one page at a size that can be read on a music stand: use the normal size and more pages
        size = next((s / 2 for s in range(24, 19, -1) if widest(s / 2) <= WIDE - 2 * SIDE), 10)
    body = list(_wrapped(body, size))
    page = Canvas(str(path), pagesize=letter)
    page.setTitle(song["title"] + (" - Chords" if chords else " - Lyrics"))
    page.setAuthor(song["by"])

    def foot():
        page.setFont(PLAIN, 10)
        page.drawString(SIDE, FOOT - 22, song["foot"])
        if song.get("notice"):
            page.drawString(SIDE, FOOT - 35, song["notice"])
    y = HIGH - TOP
    for n, row in enumerate(body):
        need = _height(row, size)
        block = need  # a name such as (Chorus) never stands alone at the bottom of a page
        if row[0] == "text" and row[1].startswith("(") and n + 2 < len(body):
            block += sum(_height(r, size) for r in body[n + 1:n + 3])
        if y - block < FOOT:
            foot()
            page.showPage()
            y = HIGH - TOP
            if row[0] == "gap":
                continue
        y -= need
        if row[0] == "title":
            page.setFont(BOLD, min(16, 16 * (WIDE - 2 * SIDE) / max(1, stringWidth(row[1], BOLD, 16))))
            page.drawString(SIDE, y + 6, row[1])
        elif row[0] == "text":
            page.setFont(PLAIN, size)
            page.drawString(SIDE, y, row[1])
        elif row[0] == "chords":
            page.setFont(BOLD, size)
            for x, name in _spots(row[1], row[2], size):
                page.drawString(SIDE + x, y + size * 1.2, name)
            page.setFont(PLAIN, size)
            page.drawString(SIDE, y, row[1])
    foot()
    page.save()


def write_docx(path, song, parts, chords):
    from docx import Document
    from docx.shared import Inches, Pt
    doc = Document()
    part = doc.sections[0]
    part.page_width, part.page_height = Inches(8.5), Inches(11)
    part.left_margin = part.right_margin = Inches(1)
    part.top_margin = part.bottom_margin = Inches(0.9)
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Times New Roman", Pt(12)
    normal.paragraph_format.space_before = normal.paragraph_format.space_after = Pt(0)
    doc.core_properties.title, doc.core_properties.author = song["title"], song["by"]

    def line(text="", bold=False, size=None, follows=False):
        p = doc.add_paragraph()
        r = p.add_run(text)
        r.bold = bold
        if size:
            r.font.size = Pt(size)
        p.paragraph_format.keep_with_next = follows
        return p
    for row in _wrapped(rows(song, parts, chords), 12) if chords else rows(song, parts, chords):
        if row[0] == "title":
            line(row[1], True, 16)
        elif row[0] == "gap":
            line()
        elif row[0] == "text":
            line(row[1], follows=row[1].startswith("("))
        else:  # the chords stand on tab stops, so they stay over their words in Word too
            spots = _spots(row[1], row[2], 12)
            text = "".join(("" if x == 0 else "\t") + name for x, name in spots)
            p = line(text, True, follows=True)
            p.paragraph_format.space_before = Pt(4)
            for x, _ in spots:
                if x:
                    p.paragraph_format.tab_stops.add_tab_stop(Pt(x))
            line(row[1])
    foot = part.footer.paragraphs[0]
    foot.text = song["foot"]
    if song.get("notice"):
        part.footer.add_paragraph(song["notice"])
    doc.save(str(path))
