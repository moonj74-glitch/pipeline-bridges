"""Invented jobs, local files and fake tool results. No real tool is launched."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import shotlist_payload
from pipeline_bridges import adapters, job, paths
from pipeline_bridges.preflight import preflight_job
from test_adapters import FakeRunner, configure
from test_preflight import valid_song


@pytest.fixture(autouse=True)
def local_root(tmp_path, monkeypatch):
    # The Windows program normally confines these files to the owner's home.
    monkeypatch.setattr(paths, "ROOT", tmp_path)


def test_foreign_list_cannot_retitle_existing_audio(song):
    other = shotlist_payload()
    other["meta"]["title"] = other["shot_list"]["song_title"] = "Copper Sky"
    other["shot_list"]["sections"][0]["lyrics"] = "Copper clouds are ringing"
    foreign = song["folder"] / "Copper Sky.json"
    foreign.write_text(json.dumps(other), encoding="utf-8")
    store = job.JobStore(song["job"])
    before = store.load()
    try:
        store.import_shotlist(foreign)
    except ValueError:
        pass
    after = store.load()
    assert (after["song_title"], after["inputs"]) == (before["song_title"], before["inputs"])


def test_reused_number_does_not_inherit_previous_take(song):
    store = job.JobStore(song["job"])
    store.update("fixture", "queued", lambda d: d["shots"][1].update(
        status="lipsync_queued", clips=[dict(queue_id="S2_L1", song_start=10, song_end=20)]))
    new = shotlist_payload()
    new["shot_list"]["sections"][0]["shots"][1].update(
        kind="still", description="Empty dock", image_prompt="A dock", lyric_line="")
    song["shotlist"].write_text(json.dumps(new), encoding="utf-8")
    try:
        updated = store.import_shotlist(song["shotlist"])
    except ValueError:
        return
    assert not updated["shots"][1].get("clips"), updated["shots"][1]


def test_synced_list_cannot_pin_new_bytes_to_old_shots(song, monkeypatch):
    path = song["shotlist"]
    first = paths.sha256(path)
    read = job._read_json

    def sync(p):
        data = read(p)
        if p == path:
            path.write_text(json.dumps(data).replace("Synthetic wide shot", "Empty dock"), encoding="utf-8")
        return data

    monkeypatch.setattr(job, "_read_json", sync)
    try:
        result = job.read_shotlist(path)
    except ValueError:
        return
    if result["shots"][0]["description"] == "Synthetic wide shot":
        assert result["entry"]["sha256"] == first


def test_changed_lyrics_fail_before_shotlist_spend(valid_song):
    data = valid_song["store"].load()
    assert preflight_job(data, "shotlist")["ok"]
    valid_song["lyrics"].write_text("A different tune on copper strings", encoding="utf-8")
    assert not preflight_job(data, "shotlist")["ok"], "Changed words passed the spend gate"


def test_shotlist_command_keeps_title_not_generic_filename(song):
    data = configure(song).load()
    args = adapters.build_command("shotlist", data, adapters.ToolOptions(), for_run=False).argv
    # Shot List Maker defaults to the file stem (here 'lyrics') without --title.
    title = args[args.index("--title") + 1] if "--title" in args else song["lyrics"].stem
    assert title == data["song_title"]


def test_animator_cannot_claim_an_old_cut_as_new(song):
    store = configure(song)
    old = song["folder"] / "render.mp4"
    old.write_bytes(b"yesterdays cut")
    actual = song["folder"] / "different.mp4"
    (song["folder"] / "animator.json").write_text(
        json.dumps({"output": str(actual)}), encoding="utf-8")

    def render(command):
        manifest = json.loads(Path(command.argv[2]).read_text(encoding="utf-8"))
        target = Path(manifest["output"])
        target.write_bytes(b"new cut")
        return adapters.ProcessResult(0, "Created " + str(target), "")

    try:
        adapters.execute_tool("animator", song["job"], adapters.ToolOptions(run=True),
                              runner=FakeRunner(render))
    except (ValueError, adapters.ToolError):
        return
    record = store.load()["tools"]["offline-music-animator"]
    assert record.get("render_sha256") != paths.sha256(old), record["status"]


def test_fractional_shot_is_not_renamed_to_one(song):
    data = shotlist_payload()
    data["shot_list"]["sections"][0]["shots"][0]["shot"] = 1.5
    song["shotlist"].write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        job.read_shotlist(song["shotlist"])


def test_interrupted_queue_has_no_final_name(tmp_path, monkeypatch):
    output = tmp_path / "queue.json"
    open_file = Path.open

    def limited(path, mode="r", *args, **kwargs):
        stream = open_file(path, mode, *args, **kwargs)
        if "x" in mode:
            write = stream.write

            def interrupted(text):
                write(text[:9])
                raise OSError(28, "disk full")

            stream.write = interrupted
        return stream

    monkeypatch.setattr(Path, "open", limited)
    complete = '{"entries":[{"id":"S1_L1"}]}'
    try:
        paths.exclusive_write_text(output, complete)
    except OSError:
        pass
    assert not output.exists() or output.read_text(encoding="utf-8") == complete


def finished(tool, folder, words):
    pytest.importorskip("tkinter")
    from pipeline_bridges import suite_window as ui
    task = next(j for _, jobs in ui.TOOLS for j in jobs if j.get("tool") == tool)
    window = SimpleNamespace(job=task, out=folder, stopped=False, buttons=[], stop={},
                             results={"state": "disabled"}, state={},
                             text=SimpleNamespace(get=lambda *args: words))
    ui.Window.finished(window, 0)
    return window


def test_rough_cut_log_is_not_a_finished_movie(tmp_path):
    (tmp_path / "run.log").write_text("No movie written", encoding="utf-8")
    window = finished("animator", tmp_path, "No movie written")
    assert window.state["text"] != "Finished.", window.results


def test_title_card_does_not_offer_yesterdays_folder(tmp_path):
    (tmp_path / "old title.mp4").write_bytes(b"old title")
    window = finished("local-studio", tmp_path, '{"ok":false,"error":"no title created"}')
    assert window.results["state"] == "disabled", window.state
