from song_package import sheets


def test_last_word_is_inside_pdf_page(tmp_path, monkeypatch):
    original = sheets.Canvas.drawString
    edges = []

    def track(page, x, y, text, **kw):
        if "cinder" in text:
            edges.append(x + page.stringWidth(text))
        return original(page, x, y, text, **kw)

    monkeypatch.setattr(sheets.Canvas, "drawString", track)
    parts = [{"mark": "", "lines": [[[0], "rain " * 32 + "cinder", None]]}]
    sheets.write_pdf(tmp_path / "rain.pdf", {"title": "Fog", "by": "Ink", "foot": "Ink"}, parts, False)
    assert edges and max(edges) <= sheets.WIDE
