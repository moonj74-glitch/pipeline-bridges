"""Round two: each assertion describes safe behavior. Synthetic downloads only.
Written by Perplexity, 2027-01-01. Claude changed one helper, so that copy may take a third value."""
import hashlib

from pipeline_bridges import clip_catcher as cc
from test_clip_catcher import box, pc


def test_spaced_header(pc):
    other = pc.cut.parents[1] / "B Song" / "03 Cut"
    other.mkdir(parents=True)
    pc.order("12 | first.mp4", f"TO : {other}", "13 | second.mp4")
    pc.clip("b.mp4", box(b"mdat", b"bravo"))
    pc.go("--run")
    assert not (pc.cut / "second.mp4").exists(), pc.record()


def test_unreadable_rival(pc):
    other = pc.cut.parents[1] / "B Song" / "03 Cut"
    other.mkdir(parents=True)
    pc.order("12 | first.mp4")
    (pc.lists / "CLIP LIST - B.txt").write_bytes(
        f"TO: {other}\n12 | ".encode() + b"Caf\xe9.mp4")
    pc.clip("b.mp4", box(b"mdat", b"take"))
    pc.go("--run")
    assert not (pc.cut / "first.mp4").exists(), pc.record()


def test_growth_between_checks(pc, monkeypatch):
    pc.clip("live.mp4", box(b"mdat", b"take"))
    pc.order("12 | short.mp4", "24 | long.mp4")
    copy = cc.copy

    def later(source, *more):
        with source.open("ab") as f:
            f.write(box(b"mdat", b"more"))
        # Simulate a long queue: the resumed download has settled again.
        monkeypatch.setattr(cc.time, "time", lambda: source.stat().st_mtime + 60)
        return copy(source, *more)

    monkeypatch.setattr(cc, "copy", later)
    pc.go("--run")
    assert not (pc.cut / "short.mp4").exists(), pc.record()


def test_filtered_rival(pc):
    pc.order("12 | shot.mp4")
    pc.clip("OneDrive export.mp4", box(b"mdat", b"take"))
    pc.clip("unrelated.mp4", box(b"mdat", b"else"))
    pc.go("--run")
    assert not (pc.cut / "shot.mp4").exists(), pc.record()


def test_late_rival(pc, capsys):
    pc.clip("first.mp4", box(b"mdat", b"take"))
    pc.order("12 | shot.mp4")
    assert pc.go("--run") == 0
    capsys.readouterr()
    pc.clip("new.mp4", box(b"mdat", b"else"))
    result = pc.go("--run")
    assert result != 0 or "new.mp4" in capsys.readouterr().out


def test_header_only(pc):
    pc.clip("partial.mp4", box(b"ftyp", b"isom\x00\x00\x00\x00isom"))
    pc.order("20 | shot.mp4")
    pc.go("--run")
    assert not (pc.cut / "shot.mp4").exists(), pc.record()


def test_truncated_webm(pc):
    # EBML header declares 32 bytes of data; only one byte follows.
    pc.clip("partial.webm", b"\x1a\x45\xdf\xa3\xa0\x00")
    pc.order("6 | shot.webm")
    pc.go("--run")
    assert not (pc.cut / "shot.webm").exists(), pc.record()


def test_empty_download(pc):
    pc.clip("empty.mp4", b"")
    pc.order("0 | shot.mp4")
    pc.go("--run")
    assert not (pc.cut / "shot.mp4").exists(), pc.record()


def test_retry_without_source(pc):
    # State on retry: the copy survived, the record did not, Downloads is empty.
    (pc.cut / "shot.mp4").write_bytes(box(b"mdat", b"take"))
    pc.order("12 | shot.mp4")
    assert pc.go("--run") != 0 or "shot.mp4" in pc.record()


def test_stale_receipt(pc):
    old = hashlib.sha256(box(b"mdat", b"old!")).hexdigest()
    folder = pc.cut.relative_to(cc.videos_root())
    (pc.lists / cc.RECORD).write_text(
        f"2026-12-31 12:00 | COPIED | {folder} | shot.mp4 | from old.mp4 | SHA-256 {old}\n",
        encoding="utf-8")
    body = box(b"mdat", b"new!")
    pc.clip("new.mp4", body)
    (pc.cut / "shot.mp4").write_bytes(body)
    pc.order("12 | shot.mp4")
    assert pc.go("--run") != 0 or hashlib.sha256(body).hexdigest() in pc.record()
