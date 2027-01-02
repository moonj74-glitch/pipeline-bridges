"""Claude (claude-opus-5-6), 2027-01-01. Beside the ten faults of the outside attack: what must still go on working.
Made-up songs, files and tool results only."""
import json
from types import SimpleNamespace

import pytest

from conftest import shotlist_payload
from pipeline_bridges import adapters, job, paths
from pipeline_bridges.cli import main
from pipeline_bridges.preflight import preflight_job
from test_adapters import FakeRunner, configure
from test_preflight import valid_song  # noqa: F401


@pytest.fixture(autouse=True)
def local_root(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "ROOT", tmp_path)


def write(song, payload, name="again.json"):
    path = song["folder"] / name
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_the_same_song_under_a_slightly_different_title_is_taken(song):
    store = job.JobStore(song["job"])
    other = shotlist_payload()
    for title in ("synthetic song!", "Synthetic Song (Live)"):  # the second only because the words are this song's
        other["shot_list"]["song_title"] = title
        assert store.import_shotlist(write(song, other))["song_title"] == title


def test_a_changed_shot_loses_what_was_made_for_it_but_keeps_its_settings(song):
    store = job.JobStore(song["job"])
    face = song["folder"] / "face.png"
    face.write_bytes(b"made up")
    store.set_face(2, face)
    store.update("fixture", "made", lambda d: [d["shots"][0].update(status="candidate", still_file="a.png"),
                                              d["shots"][1].update(status="lipsync_queued", clips=[{"queue_id": "S2_L1"}])])
    unchanged = store.import_shotlist(song["shotlist"])
    assert unchanged["shots"][0]["still_file"] == "a.png" and unchanged["shots"][1]["clips"]
    later = shotlist_payload()
    later["shot_list"]["sections"][0]["shots"][1]["start"] = "0:11"
    data = store.import_shotlist(write(song, later))
    assert data["shots"][0]["status"] == "candidate"
    assert data["shots"][1]["face_reference"] and not data["shots"][1]["clips"] and data["shots"][1]["status"] == "planned"
    assert data["history"][-1]["details"]["changed_shots_whose_earlier_results_no_longer_count"] == [2]


@pytest.mark.parametrize("number, good", [(1, True), ("1", True), (1.0, True), (True, False), ("1.5", False), (float("inf"), False), (None, False)])
def test_shot_numbers(song, number, good):
    data = shotlist_payload()
    data["shot_list"]["sections"][0]["shots"][0]["shot"] = number
    path = write(song, data)
    if good:
        assert job.read_shotlist(path)["shots"][0]["shot"] == 1
    else:
        with pytest.raises(ValueError):
            job.read_shotlist(path)


def test_lyrics_changed_on_purpose_can_be_named_again(valid_song, capsys):  # noqa: F811
    store = valid_song["store"]
    valid_song["lyrics"].write_text("New words on purpose", encoding="utf-8")
    assert any("set-input" in e for e in preflight_job(store.load(), "shotlist")["errors"])
    assert main(["job", "set-input", "--job", str(store.path), "--key", "lyrics", "--path", str(valid_song["lyrics"])]) == 0
    report = preflight_job(store.load(), "shotlist")
    assert report["checks"]["input_lyrics"]["ok"] and not store.load()["timing"]["reviewed"]


def test_a_new_render_named_by_its_manifest_is_recorded_and_an_old_one_stops_it(song):
    store = configure(song)
    (song["folder"] / "animator.json").write_text('{"output": "render.mp4"}', encoding="utf-8")
    render = song["folder"] / "render.mp4"

    def make(_command):
        render.write_bytes(b"new cut")
        return adapters.ProcessResult(0, "Created", "")

    adapters.execute_tool("animator", song["job"], adapters.ToolOptions(run=True), runner=FakeRunner(make))
    assert store.load()["tools"]["offline-music-animator"]["render_sha256"] == paths.sha256(render)
    runner = FakeRunner(make)
    with pytest.raises(ValueError, match="already exists"):
        adapters.execute_tool("animator", song["job"], adapters.ToolOptions(run=True), runner=runner)
    assert not runner.commands


def test_a_new_file_is_never_written_over_an_old_one_and_leaves_nothing_behind(tmp_path):
    path = paths.exclusive_write_text(tmp_path / "a.json", "Größe\r\n")
    assert path.read_bytes() == "Größe\r\n".encode()
    with pytest.raises(ValueError):
        paths.exclusive_write_text(path, "other")
    assert path.read_bytes() == "Größe\r\n".encode() and [p.name for p in tmp_path.iterdir()] == ["a.json"]


def finished(title, folder, words, code=0):
    pytest.importorskip("tkinter")
    from pipeline_bridges import suite_window as ui
    window = SimpleNamespace(job=next(j for _, jobs in ui.TOOLS for j in jobs if j["title"] == title), out=folder, stopped=False,
                             buttons=[], stop={}, results={"state": "disabled"}, state={}, text=SimpleNamespace(get=lambda *a: words))
    ui.Window.finished(window, code)
    return window


def test_finished_is_said_when_the_file_is_there(tmp_path):
    (tmp_path / "With eq warmer.wav").write_bytes(b"made up")
    window = finished("Sound effect", tmp_path, "done")
    assert window.state["text"] == "Finished." and window.results["state"] == "normal"
    assert finished("Draft pictures from a shot list", tmp_path, "free check").state["text"] == "Finished."
    new = tmp_path / "title"
    new.mkdir()
    (new / "title.mp4").write_bytes(b"made up")
    window = finished("Title card", tmp_path, "working\n" + json.dumps({"ok": True, "folder": str(new)}))
    assert window.out == new and window.state["text"] == "Finished." and window.results["state"] == "normal"


def test_a_page_without_json_still_counts(tmp_path):
    (tmp_path / "page.html").write_text("made up")
    window = finished("My songs, videos and sales", tmp_path, "The page is open.")
    assert window.state["text"] == "Finished." and window.results["state"] == "normal"
