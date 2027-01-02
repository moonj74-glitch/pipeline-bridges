"""Made-up clips in made-up folders. Claude Code PC seat (claude-opus-5-6), 2027-01-01."""
import os
import struct
import time

import pytest

from pipeline_bridges import clip_catcher, paths


def box(kind, body):
    return struct.pack(">I4s", len(body) + 8, kind) + body


def film_of(body):
    return box(b"ftyp", b"1" * 8) + box(b"mdat", body[24:])


@pytest.fixture
def pc(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "ROOT", tmp_path)

    class PC:
        cut = tmp_path / "Dropbox" / "AAA - Music Videos" / "A Song" / "03 Cut"
        lists, downloads = tmp_path / "lists", tmp_path / "Downloads"

        def clip(self, name, body, age=60, film=True):
            p = self.downloads / name
            if film and body[4:8] not in clip_catcher.BOXES:  # the same size, dressed as a video
                body = film_of(body)
            p.write_bytes(body)
            os.utime(p, (time.time() - age,) * 2)
            return p

        def order(self, *rows, to=None, name="CLIP LIST - one.txt"):
            (self.lists / name).write_text("\n".join([f"TO: {to or self.cut}", *rows]), encoding="utf-8")

        def go(self, *more):
            return clip_catcher.main(["--lists", str(self.lists), "--downloads", str(self.downloads), *more])

        def record(self):
            p = self.lists / clip_catcher.RECORD
            return p.read_text(encoding="utf-8") if p.exists() else ""
    for folder in (PC.cut, PC.lists, PC.downloads):
        folder.mkdir(parents=True)
    return PC()


def test_a_listed_clip_is_copied_once_and_written_down(pc):
    original = pc.clip("kling_1.mp4", b"x" * 500)
    pc.order("500 | S1 - A - Try 1.mp4")
    assert pc.go("--run") == 0 and pc.go("--run") == 0
    assert (pc.cut / "S1 - A - Try 1.mp4").read_bytes() == original.read_bytes()
    assert pc.record().count("COPIED") == 1 and "from kling_1.mp4" in pc.record()
    assert [p.name for p in pc.cut.iterdir()] == ["S1 - A - Try 1.mp4"]


def test_a_file_that_is_no_video_is_not_copied_however_well_its_size_fits(pc):
    """Found by Vibe, 2027-01-01: a page of text, saved as .mp4."""
    pc.clip("junk.mp4", b"This is only text. " * 20, film=False)
    pc.clip("empty-head.mp4", bytes(300), film=False)
    pc.order("380 | S1.mp4", "300 | S2.mp4")
    assert pc.go("--run") == 1 and not list(pc.cut.iterdir())
    assert pc.record().count("the download is not a whole video; get it again") == 2


def test_without_run_nothing_changes(pc, capsys):
    pc.clip("a.mp4", b"x" * 500)
    pc.order("500 | S1.mp4")
    assert pc.go() == 0
    assert "WOULD COPY: 1" in capsys.readouterr().out and not list(pc.cut.iterdir()) and not pc.record()


def test_the_extra_block_in_a_kling_download_is_allowed_for(pc):
    plain = box(b"ftyp", b"1" * 24), box(b"mdat", b"2" * 400)
    pc.clip("a.mp4", plain[0] + box(b"uuid", b"3" * 90) + plain[1])
    pc.order(f"{len(plain[0] + plain[1]):,} | S1.mp4")
    assert pc.go("--run") == 0 and (pc.cut / "S1.mp4").stat().st_size == (pc.downloads / "a.mp4").stat().st_size


def test_it_never_guesses(pc, capsys):
    pc.clip("a.mp4", b"x" * 500), pc.clip("b.mp4", b"y" * 500)  # one line, two different clips
    pc.clip("c.mp4", b"z" * 600)                                # two lines, one clip
    pc.clip("holiday.mp4", b"h" * 700)                          # on no list
    pc.order("500 | S1.mp4", "600 | S2.mp4", "600 | S3.mp4")
    assert pc.go("--run") == 1 and not list(pc.cut.iterdir())
    assert "holiday.mp4" in capsys.readouterr().out
    assert pc.record().count("a person must choose") == 3
    assert "holiday" not in pc.record()  # other people read the record
    pc.go("--run")
    assert pc.record().count("a person must choose") == 3


def test_one_download_that_fits_two_lines_is_not_used(pc):
    """Found by GPT: with and without Kling's extra block, one file has two sizes."""
    ends = box(b"ftyp", b"1" * 24), box(b"mdat", b"2" * 400)
    clip = pc.clip("a.mp4", ends[0] + box(b"uuid", b"3" * 90) + ends[1])
    pc.order(f"{len(ends[0] + ends[1])} | S1.mp4", f"{clip.stat().st_size} | S2.mp4")
    assert pc.go("--run") == 1 and not list(pc.cut.iterdir()) and pc.record().count("a person must choose") == 2


def test_the_same_clip_downloaded_twice_is_no_problem(pc):
    pc.clip("a.mp4", b"x" * 500), pc.clip("a (1).mp4", b"x" * 500)
    pc.order("500 | S1.mp4")
    assert pc.go("--run") == 0 and (pc.cut / "S1.mp4").exists()


@pytest.mark.parametrize("older", [b"older work", b"o" * 500])
def test_a_taken_name_is_never_overwritten(pc, older):
    (pc.cut / "S1.mp4").write_bytes(older)
    pc.clip("a.mp4", b"x" * 500)
    pc.order("500 | S1.mp4")
    assert pc.go("--run") == 1 and (pc.cut / "S1.mp4").read_bytes() == older and "already used" in pc.record()
    with pytest.raises(FileExistsError):  # also when the name is taken during the copy
        clip_catcher.copy(pc.downloads / "a.mp4", pc.cut / "S1.mp4")
    assert [p.name for p in pc.cut.iterdir()] == ["S1.mp4"]


def test_a_copy_that_does_not_match_is_thrown_away(pc, monkeypatch):
    pc.clip("a.mp4", b"x" * 500)
    pc.order("500 | S1.mp4")
    monkeypatch.setattr(clip_catcher.OwnFile, "read_back", lambda self: [b"other"])
    assert pc.go("--run") == 1 and not list(pc.cut.iterdir()) and "did not match" in pc.record()


def test_a_clip_that_is_still_arriving_waits(pc):
    pc.clip("a.mp4", b"x" * 500, age=0)
    pc.order("500 | S1.mp4")
    assert pc.go("--run") == 0 and not list(pc.cut.iterdir())


@pytest.mark.parametrize("row", ["500 | ..\\S1.mp4", "500 | sub/S1.mp4", "500 | S1.exe", "500 | S1.mp4:x.mp4"])
def test_a_list_cannot_send_a_clip_anywhere_else(pc, row):
    pc.clip("a.mp4", b"x" * 500)
    pc.order(row)
    assert pc.go("--run") == 1 and not list(pc.cut.iterdir())


@pytest.mark.parametrize("place", ["Downloads", "Dropbox/AAA - Music Videos", "Dropbox/AAA - Music Videos/AI TESTS/07 Master Boxes"])
def test_only_song_folders_are_allowed(pc, tmp_path, place):
    pc.clip("a.mp4", b"x" * 500)
    (tmp_path / place).mkdir(parents=True, exist_ok=True)
    pc.order("500 | S1.mp4", to=tmp_path / place)
    assert pc.go("--run") == 1 and not (tmp_path / place / "S1.mp4").exists()
    assert "song's folder" in pc.record() and "no usable TO:" in pc.record()


def test_links_to_somewhere_else_are_not_followed(pc, monkeypatch):
    """Making a link needs a right this account may not have, so the path check itself is asked to refuse."""
    pc.clip("a.mp4", b"x" * 500)
    pc.order("500 | S1.mp4")
    real = paths.approved_path

    def refuse(raw, **more):
        if os.path.basename(raw) in linked:
            raise ValueError("Redirected paths are not allowed.")
        return real(raw, **more)
    monkeypatch.setattr(paths, "approved_path", refuse)
    linked = {"a.mp4"}
    assert pc.go("--run") == 1 and not list(pc.cut.iterdir())
    linked = {"CLIP LIST - one.txt"}
    assert pc.go("--run") == 1 and not list(pc.cut.iterdir())
    linked = {clip_catcher.RECORD}
    with pytest.raises(SystemExit):
        pc.go("--run")
    assert not list(pc.cut.iterdir())


def test_the_record_tells_two_songs_with_the_same_clip_name_apart(pc):
    """Found by GPT: a copy for one song hid a missing entry for another."""
    body = pc.clip("one.mp4", b"abc" * 20).read_bytes()
    pc.order("60 | shot.mp4")
    assert pc.go("--run") == 0
    other = pc.cut.parents[1] / "B Song" / "03 Cut"
    other.mkdir(parents=True)
    (other / "shot.mp4").write_bytes(body)  # copied, but stopped before it was written down
    pc.order("60 | shot.mp4", to=other)
    assert pc.go("--run") == 1 and clip_catcher.MISSED in pc.record() and "B Song" in pc.record().splitlines()[-1]
    assert pc.go("--run") == 0 and pc.record().count(clip_catcher.MISSED) == 1  # said once
    pc.order("60 | shot.mp4")
    assert pc.go("--run") == 0  # the first song was written down


def test_an_older_question_about_a_clip_is_not_taken_for_its_copy(pc):
    pc.clip("one.mp4", b"abc" * 20)
    pc.clip("two.mp4", b"xyz" * 20)
    pc.order("60 | shot.mp4")
    assert pc.go("--run") == 1 and "a person must choose" in pc.record()
    (pc.cut / "shot.mp4").write_bytes(film_of(b"abc" * 20))
    assert pc.go("--run") == 1 and clip_catcher.MISSED in pc.record()


def test_a_line_with_a_fault_keeps_its_clip_from_another_song(pc):
    pc.clip("one.mp4", b"abc" * 20)
    pc.order("60 | shot.mp4", "60 | wrong/name.mp4")
    assert pc.go("--run") == 1 and not list(pc.cut.iterdir()) and "a fault in it" in pc.record()


def test_a_copied_clip_stays_quiet_when_its_download_is_cleared_away(pc):
    download = pc.clip("one.mp4", b"abc" * 20)
    pc.order("60 | shot.mp4")
    assert pc.go("--run") == 0
    download.unlink()
    assert pc.go("--run") == 0 and pc.go() == 0


def test_it_waits_for_a_second_clip_that_is_still_arriving(pc):
    """Found by GPT."""
    pc.clip("older.mp4", b"abc" * 20)
    newer = pc.clip("newer.mp4", b"xyz" * 20, age=0)
    pc.order("60 | shot.mp4")
    assert pc.go("--run") == 0 and not list(pc.cut.iterdir())
    os.utime(newer, (time.time() - 60,) * 2)
    assert pc.go("--run") == 1 and not list(pc.cut.iterdir()) and "a person must choose" in pc.record()
