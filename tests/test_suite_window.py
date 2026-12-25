"""The window: every tool is there, a free button cannot spend, and a paid one is held without Jason's yes."""
import pytest

pytest.importorskip("tkinter")
from pipeline_bridges import suite  # noqa: E402
from pipeline_bridges import suite_window as window  # noqa: E402

JOBS = [job for _group, jobs in window.TOOLS for job in jobs]


def test_every_tool_in_the_launcher_is_in_the_window():
    assert {j["tool"] for j in JOBS if "tool" in j} == set(suite.TOOLS) | {"check"}


@pytest.mark.parametrize("job", [j for j in JOBS if "go" in j], ids=lambda j: j["title"])
def test_a_free_button_is_free_and_a_paid_one_is_held(job):
    values = {f[0].rstrip("?"): "C:\\made up\\file" for f in job.get("fields", [])} | {"out": "C:\\out"}
    free = window.fill(job["go"], values)
    assert (job["tool"] == "check" or not suite.spends(job["tool"], free)) and not any("{" in word for word in free)
    if "paid" in job:
        paid = window.fill(job["paid"], values)
        assert suite.main([job["tool"], *paid]) == 3
        assert suite.YES in window.line(job["tool"], paid, paid=True) and suite.YES not in window.line(job["tool"], free)


def test_an_empty_choice_leaves_its_words_out_or_is_asked_for():
    fields = [("song", "The song", "file", ""), ("audio?", "Its sound", "file", "")]
    assert window.missing(fields, {"song": "", "audio?": ""}) == ["The song"]
    assert window.fill(["make", "{song}", ["--audio", "{audio}"]], {"song": "a", "audio": ""}) == ["make", "a"]
    assert window.fill(["make", "{song}", ["--audio", "{audio}"]], {"song": "a", "audio": "b"}) == ["make", "a", "--audio", "b"]


def test_results_never_share_a_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(window, "RESULTS", tmp_path)
    assert window.results_folder("Rough cut") != window.results_folder("Rough cut")


def test_the_tools_that_need_their_settings_file_are_given_it():
    for name in ("plaud", "archive-index"):
        assert "--config" in suite.command(name, ["--dry-run"])[0]
        assert suite.command(name, ["--config", "mine.toml"])[0].count("--config") == 1


def test_the_newest_version_of_a_small_check_is_the_one_used(tmp_path, monkeypatch, capfd):
    for name, words in (("P09 - Pick Board", "one"), ("P09 - Pick Board - v3 X", "three"), ("P09 - Pick Board - v3.10 X", "new"), ("P09 - Pick Board - v3.2 X", "old")):
        folder = tmp_path / f"PROGRAM {name}"
        folder.mkdir()
        (folder / "pick.py").write_text(f"import sys; print('{words}', sys.argv[1:])")
        (folder / "test_pick.py").write_text("")
    monkeypatch.setattr(suite, "SURGE", tmp_path)
    assert suite.main(["check", "P09 Pick Board", "a b"]) == 0
    assert "new ['a b']" in capfd.readouterr().out
    assert suite.main(["check", "P99"]) == 2
