"""The bridge repairs from the code check of December 26. Made-up songs only. Claude (claude-opus-5-6), 2026-12-26."""
import io
import json
import sys

import pytest

from pipeline_bridges.adapters import ToolOptions, build_command, execute_tool
from pipeline_bridges.cli import main
from pipeline_bridges.job import JobStore, get_shot, path_entry, shot_face_reference, shot_mouth, shot_mouths_folder
from pipeline_bridges.preflight import preflight_job
from conftest import shotlist_payload
from test_adapters import FakeRunner, configure


def test_a_line_corrected_by_hand_passes_after_a_new_review(song):
    store = JobStore(song["job"])
    lrc = song["folder"] / "timing.lrc"
    lrc.write_text("[00:00.00]First line\n[00:10.00]Second lime\n", encoding="utf-8")
    entry = {**path_entry(lrc), "report": {"lines": [{"text": "Second lime", "doubtful": True}]}, "doubtful_lines": ["Second lime"]}
    store.update("fixture", "add-lrc", lambda data: data["inputs"].update({"lrc": entry}))
    lrc.write_text("[00:00.00]First line\n[00:10.00]Second line\n", encoding="utf-8")
    told = lambda: " ".join(preflight_job(store.load(), "shotlist")["errors"] + preflight_job(store.load(), "timeline")["errors"])
    assert "LRC changed since job record" in told()
    data = store.set_timing(duration_seconds=20, last_line_end_seconds=19, jason_review_note="checked by hand")
    assert "LRC changed since job record" not in told()
    assert data["inputs"]["lrc"]["report"] is None and data["inputs"]["lrc"]["doubtful_lines"] == []


def test_an_estimate_counts_only_for_the_choices_it_was_made_with(song):
    store = configure(song)
    execute_tool("shotlist", song["job"], ToolOptions(preview=True, model="A", effort="low"),
                 runner=FakeRunner({"dry_run": True, "max_usd_total": 0.10, "songs": []}))
    ask = lambda **o: build_command("shotlist", store.load(), ToolOptions(**o), for_run=True).estimate_usd
    assert ask(model="A", effort="low") == 0.10
    assert ask(model="B", effort="low") is None and ask(model="A", effort="high") is None and ask() is None


def test_an_estimate_from_another_version_of_the_tool_does_not_count(song):
    store = configure(song)
    execute_tool("shotlist", song["job"], ToolOptions(preview=True), runner=FakeRunner({"dry_run": True, "max_usd_total": 0.10, "songs": []}))
    ask = lambda: build_command("shotlist", store.load(), ToolOptions(), for_run=True).estimate_usd
    assert ask() == 0.10
    store.update("fixture", "tool", lambda data: data["tools"]["shotlist-maker"]["no_spend_evidence"].update(sha256="0" * 64))
    assert ask() is None


def test_words_a_windows_pipe_cannot_write_do_not_turn_success_into_an_error(song, monkeypatch):
    JobStore(song["job"]).update("fixture", "title", lambda data: data.update(song_title="Song \u266a"))
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252"))
    assert main(["job", "show", "--job", str(song["job"])]) == 0
    sys.stdout.flush()
    assert json.loads(raw.getvalue())["song_title"] == "Song \u266a"


def test_a_character_setting_replaces_the_shots_own(song):
    store, folder = JobStore(song["job"]), song["folder"]
    for n in "ab":
        (folder / f"{n}.png").write_bytes(b"made-up picture")
        (folder / f"mouths {n}").mkdir()
    store.set_face(2, folder / "a.png")
    store.set_mouth(2, 1, 1, folder / "mouths a")
    store.set_face(2, folder / "b.png", character="Singer")
    data = store.set_mouth(2, 9, 9, folder / "mouths b", character="Singer")
    shot = get_shot(data, 2)
    assert shot_face_reference(data, shot).endswith("b.png")
    assert shot_mouth(data, shot)["x"] == 9 and shot_mouths_folder(data, shot).endswith("mouths b")


def test_an_updated_shot_list_fills_in_what_was_empty(song, tmp_path):
    store = JobStore(song["job"])
    store.update("fixture", "no-character", lambda data: data["shots"][0].update(character=None))
    payload = shotlist_payload()
    payload["shot_list"]["sections"][0]["shots"][0]["character"] = "Agnes"
    new = tmp_path / "new.json"
    new.write_text(json.dumps(payload), encoding="utf-8")
    assert get_shot(store.import_shotlist(new), 1)["character"] == "Agnes"


def test_a_title_keeps_its_quotation_marks_and_a_path_loses_them(monkeypatch):
    pytest.importorskip("tkinter")
    from types import SimpleNamespace as Bare

    from pipeline_bridges import suite_window as window
    job = {"title": "T", "tool": "title", "fields": [("words", "Words", "text", ""), ("song", "Song", "file", "")], "go": ["{words}", "{song}"]}
    ran = []
    monkeypatch.setattr(window, "begin", lambda argv, **_: ran.append(argv))
    monkeypatch.setattr(window.threading, "Thread", lambda **_: Bare(start=lambda: None))
    stub = Bare(job=job, inputs={"words": Bare(get=lambda: 'She said "Go" '), "song": Bare(get=lambda: '"C:\\a b.wav"')},
                state={}, results={}, stop={}, buttons=[], write=lambda *a, **k: None, listen=None)
    window.Window.go(stub, job["go"], False)
    assert ran[0][-2:] == ['She said "Go"', "C:\\a b.wav"]
