"""Claude (claude-opus-5-6), 2027-01-01: the third look, which Perplexity can no longer do. Made-up clips only."""
import os

import pytest

from pipeline_bridges import clip_catcher, paths
from test_clip_catcher import pc  # noqa: F401


def other_song(pc):  # noqa: F811
    cut = pc.cut.parent.parent / "B Song" / "03 Cut"
    cut.mkdir(parents=True)
    return cut


@pytest.mark.parametrize("word", ["TO {}", "TO; {}", "T0: {}", "{}"])
def test_a_folder_line_with_a_slip_never_sends_clips_to_the_song_above(pc, word):  # noqa: F811
    pc.clip("b.mp4", b"y" * 600)
    pc.order("", word.format(other_song(pc)), "600 | S1.mp4")
    assert pc.go("--run") == 1 and not list(pc.cut.iterdir())
    assert "line 3" in pc.record()


@pytest.mark.parametrize("row", ["500 S1.mp4", "500 - S1.mp4", "500 bytes | S1.mp4", "S1.mp4 | 500", "500 || S1.mp4"])
def test_a_line_that_cannot_be_used_is_told(pc, row):  # noqa: F811
    pc.clip("a.mp4", b"x" * 500)
    pc.order(row)
    assert pc.go("--run") == 1 and not list(pc.cut.iterdir()) and "line 2" in pc.record()


def test_a_size_in_a_line_with_a_slip_keeps_its_clip_from_another_song(pc):  # noqa: F811
    pc.clip("a.mp4", b"x" * 500)
    pc.order("500 - S1.mp4", "500 | S2.mp4")
    assert pc.go("--run") == 1 and not list(pc.cut.iterdir())


def test_notes_in_a_list_are_no_problem(pc):  # noqa: F811
    pc.clip("a.mp4", b"x" * 500)
    pc.order("# from Kling, 3 tries", "Ordered by Claude, 2 clips, today", "500 | S1.mp4", "", "1. look at the hands")
    assert pc.go("--run") == 0 and (pc.cut / "S1.mp4").exists()


@pytest.mark.parametrize("name", ["CLIP LIST \u2013 one.txt", "CLIP LIST one.txt", "CLIP LIST - one.txt.txt.md"])
def test_a_list_whose_name_is_not_read_is_told(pc, name):  # noqa: F811
    pc.clip("a.mp4", b"x" * 500)
    pc.order("500 | S1.mp4", name=name)
    assert pc.go("--run") == 1 and name.split(".")[0] in pc.record()


def test_a_list_in_two_byte_letters_is_told(pc):  # noqa: F811
    (pc.lists / "CLIP LIST - one.txt").write_bytes(f"TO: {pc.cut}\n500 | S1.mp4".encode("utf-16-le"))
    pc.clip("a.mp4", b"x" * 500)
    assert pc.go("--run") == 1 and "UTF-8" in pc.record()


def test_one_clip_held_by_another_program_does_not_stop_the_rest(pc, monkeypatch):  # noqa: F811
    for n, letter in ((500, b"x"), (600, b"y"), (700, b"z")):
        pc.clip(f"{n}.mp4", letter * n)
    (pc.cut / "S2.mp4").write_bytes(b"y" * 600)
    pc.order("500 | S1.mp4", "600 | S2.mp4", "700 | S3.mp4")
    real = paths.sha256

    def held(path):
        if path.name == "S2.mp4":
            raise PermissionError(13, "in use")
        return real(path)
    monkeypatch.setattr(paths, "sha256", held)
    assert pc.go("--run") == 1
    assert (pc.cut / "S1.mp4").exists() and (pc.cut / "S3.mp4").exists()
    assert pc.record().count("COPIED") == 2 and "S2.mp4" in pc.record()


def test_a_download_that_vanishes_while_looking_does_not_stop_the_rest(pc, monkeypatch):  # noqa: F811
    pc.clip("a.mp4", b"x" * 500)
    gone = pc.clip("b.mp4", b"y" * 600)
    pc.order("500 | S1.mp4", "600 | S2.mp4")
    real = clip_catcher.settled

    def settled(path):
        if path.name == "b.mp4":
            gone.unlink(missing_ok=True)
        return real(path)
    monkeypatch.setattr(clip_catcher, "settled", settled)
    assert pc.go("--run") == 0 and (pc.cut / "S1.mp4").exists()


def test_a_record_with_an_unreadable_letter_stops_with_a_plain_word(pc, capsys):  # noqa: F811
    (pc.lists / clip_catcher.RECORD).write_bytes("caf\u00e9\n".encode("cp1252"))
    pc.clip("a.mp4", b"x" * 500)
    pc.order("500 | S1.mp4")
    with pytest.raises(SystemExit):
        pc.go("--run")
    assert "UTF-8" in capsys.readouterr().err and not list(pc.cut.iterdir())


@pytest.mark.parametrize("name", ["CON.mp4", "S1?.mp4", "S1 .mp4", ".mp4", "S1.mp4 | try 2.mp4", "CLIP" * 70 + ".mp4"])
def test_names_windows_cannot_keep_are_told_and_never_half_copied(pc, name):  # noqa: F811
    pc.clip("a.mp4", b"x" * 500)
    pc.order(f"500 | {name}")
    pc.go("--run")
    assert not [p for p in pc.cut.iterdir() if p.suffix == ".tmp"]


def test_the_same_clip_for_two_names_in_one_song(pc):  # noqa: F811
    pc.clip("a.mp4", b"x" * 500)
    pc.order("500 | S1.mp4", "500 | S1.mov")
    pc.go("--run")
    assert (pc.cut / "S1.mp4").exists() and not (pc.cut / "S1.mov").exists()
