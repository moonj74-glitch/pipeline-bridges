"""Real-motion plan check (G1-06). Synthetic plans and files only. Signed: Claude Duet."""
import hashlib
import json

import pytest

from pipeline_bridges import cli
from pipeline_bridges.motion import check_plan, parse_fps


def plan(**over):
    base = {
        "fps": "24",
        "duration_frames": 240,
        "sources": {},
        "shots": [
            {"id": "S1", "kind": "still", "start": 0, "end": 96, "effects": [{"type": "camera_move"}]},
            {"id": "S2", "kind": "still_with_moves", "start": 96, "end": 192,
             "layers": [{"name": "sky", "depth": 3.0}, {"name": "singer", "depth": 1.0}],
             "effects": [{"type": "parallax"}, {"type": "film_grain"},
                         {"type": "lyric_card", "start": 100, "end": 150}]},
            {"id": "S3", "kind": "title_card", "start": 192, "end": 240, "hold": True, "effects": []},
        ],
        "beat_cuts": [96, 192],
    }
    base.update(over)
    return base


def test_a_good_plan_passes_and_says_which_shots_truly_move():
    r = check_plan(plan(), verify_sources=False)
    assert r["ok"], r["errors"]
    assert r["shots"] == {"S1": "still", "S2": "true_motion", "S3": "hold"}
    assert any("camera moves and overlays do not count as animation" in n for n in r["notes"])


@pytest.mark.parametrize("fake", ["warp", "stretch", "squash", "bend", "ripple", "wobble",
                                  "optical_flow", "frame_interpolation", "morph"])
def test_faked_motion_on_a_still_is_rejected(fake):
    p = plan()
    p["shots"][0]["effects"] = [{"type": fake}]
    r = check_plan(p, verify_sources=False)
    assert not r["ok"] and r["shots"]["S1"] == "rejected"
    assert any("fakes motion" in e for e in r["errors"])


def test_a_zoom_on_one_flat_picture_is_a_still_not_animation():
    p = plan()
    p["shots"][0]["effects"] = [{"type": "zoom"}, {"type": "particles"}, {"type": "light_leak"}]
    r = check_plan(p, verify_sources=False)
    assert r["ok"] and r["shots"]["S1"] == "still"


def test_parallax_needs_separated_layers_at_different_depths():
    p = plan()
    p["shots"][1]["layers"] = [{"name": "flat", "depth": 1.0}]
    r = check_plan(p, verify_sources=False)
    assert not r["ok"] and any("two separated layers" in e for e in r["errors"])
    p["shots"][1]["layers"] = [{"name": "a", "depth": 1.0}, {"name": "b", "depth": 1.0}]
    assert not check_plan(p, verify_sources=False)["ok"]


def test_blur_only_for_fast_action_in_the_background():
    p = plan()
    p["shots"][0]["effects"] = [{"type": "blur"}]
    assert not check_plan(p, verify_sources=False)["ok"]
    p["shots"][0]["effects"] = [{"type": "blur", "fast_action": True, "region": "whole_frame"}]
    assert not check_plan(p, verify_sources=False)["ok"]
    p["shots"][0]["effects"] = [{"type": "blur", "fast_action": True, "region": "background"}]
    assert check_plan(p, verify_sources=False)["ok"]


def test_a_protected_hold_is_never_animated():
    p = plan()
    p["shots"][2]["effects"] = [{"type": "zoom"}]
    r = check_plan(p, verify_sources=False)
    assert not r["ok"] and r["shots"]["S3"] == "rejected"
    assert any("protected hold must not be animated" in e for e in r["errors"])


def test_times_must_be_whole_frames_in_order_with_no_gap_or_overlap():
    p = plan()
    p["shots"][1]["start"] = 96.5
    assert any("whole frame" in e for e in check_plan(p, verify_sources=False)["errors"])
    p = plan()
    p["shots"][1]["start"] = 90
    assert any("overlaps" in e for e in check_plan(p, verify_sources=False)["errors"])
    p = plan()
    p["shots"][1]["start"] = 100
    assert any("gap of 4 frames" in e for e in check_plan(p, verify_sources=False)["errors"])
    p = plan(duration_frames=300)
    assert any("stop 60 frames before the end" in e for e in check_plan(p, verify_sources=False)["errors"])
    p = plan(duration_frames=200)
    assert any("past the end of the song" in e for e in check_plan(p, verify_sources=False)["errors"])


def test_beat_cuts_land_on_shot_boundaries_inside_the_song():
    assert not check_plan(plan(beat_cuts=[100]), verify_sources=False)["ok"]
    assert not check_plan(plan(beat_cuts=[400]), verify_sources=False)["ok"]
    assert not check_plan(plan(beat_cuts=[96.0]), verify_sources=False)["ok"]


def test_lyric_cards_stay_inside_their_shot():
    p = plan()
    p["shots"][1]["effects"][2] = {"type": "lyric_card", "start": 90, "end": 150}
    assert any("lyric card" in e for e in check_plan(p, verify_sources=False)["errors"])


def test_frame_rates():
    assert parse_fps("24000/1001") * 1001 == 24000
    for bad in ["0", "-24", "abc", "1/0", "1000"]:
        with pytest.raises(ValueError):
            parse_fps(bad)
    assert check_plan(plan(fps="30000/1001"), verify_sources=False)["fps"] == "30000/1001"


def test_source_hashes_are_checked_and_the_file_is_not_changed(tmp_path):
    still = tmp_path / "still.png"
    still.write_bytes(b"synthetic picture")
    digest = hashlib.sha256(still.read_bytes()).hexdigest()
    p = plan(sources={"still": {"path": str(still), "sha256": digest}})
    p["shots"][0]["source"] = "still"
    before = (still.read_bytes(), still.stat().st_mtime_ns)
    assert check_plan(p)["ok"]
    assert (still.read_bytes(), still.stat().st_mtime_ns) == before
    still.write_bytes(b"changed picture")
    assert any("changed since the plan" in e for e in check_plan(p)["errors"])
    p["shots"][0]["source"] = "missing"
    assert any("not listed" in e for e in check_plan(p, verify_sources=False)["errors"])


def test_command_line_reports_and_fails_closed(tmp_path, capsys):
    good = tmp_path / "plan.json"
    good.write_text(json.dumps(plan()))
    assert cli.main(["motion-check", "--plan", str(good), "--skip-source-hashes"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "ok" and out["shots"]["S2"] == "true_motion"
    bad = plan()
    bad["shots"][0]["effects"] = [{"type": "warp"}]
    good.write_text(json.dumps(bad))
    assert cli.main(["motion-check", "--plan", str(good), "--skip-source-hashes"]) == 1


def test_nan_layer_depths_are_not_separated_layers():
    """Two layers at depth NaN used to pass as parallax (NaN != NaN), so one flat
    picture was reported as true motion with exit code 0."""
    p = plan()
    p["shots"][1]["layers"] = [{"name": "a", "depth": "nan"}, {"name": "b", "depth": "nan"}]
    r = check_plan(p, verify_sources=False)
    assert not r["ok"] and r["shots"]["S2"] == "rejected"
    assert any("finite number" in e for e in r["errors"])
    p["shots"][1]["layers"] = [{"name": "a", "depth": "far"}, {"name": "b", "depth": 1.0}]
    r = check_plan(p, verify_sources=False)
    assert not r["ok"] and any("finite number" in e for e in r["errors"])


def test_a_protected_hold_cannot_be_a_moving_shot():
    p = plan()
    p["shots"][2]["kind"] = "lip_sync"
    r = check_plan(p, verify_sources=False)
    assert not r["ok"] and r["shots"]["S3"] == "rejected"
    assert any("protected hold must not be animated" in e for e in r["errors"])


@pytest.mark.parametrize("bad", [
    [1, 2],
    {"fps": "24", "duration_frames": 10, "shots": [None]},
    {"fps": "24", "duration_frames": 10, "shots": "S1"},
    {"fps": "24", "duration_frames": 10, "shots": [{"id": "S1", "start": 0, "end": 10, "effects": "warp"}]},
    {"fps": "24", "duration_frames": 10, "shots": [{"id": "S1", "start": 0, "end": 10, "effects": ["warp"]}]},
    {"fps": "24", "duration_frames": 10, "shots": [{"id": "S1", "start": 0, "end": 10, "layers": "bg"}]},
    {"fps": "24", "duration_frames": 10, "shots": [{"id": "S1", "start": "0", "end": 10,
                                                    "effects": [{"type": "lyric_card", "start": 1, "end": 2}]}]},
    {"fps": "24", "duration_frames": 10, "shots": [{"id": "S1", "start": 0, "end": 10}], "beat_cuts": 5},
    {"fps": "24", "duration_frames": 10, "sources": ["a"], "shots": [{"id": "S1", "start": 0, "end": 10, "source": "a"}]},
    {"fps": "24", "duration_frames": 10, "sources": {"a": "C:/x.png"}, "shots": [{"id": "S1", "start": 0, "end": 10}]},
])
def test_malformed_plans_fail_with_a_message_instead_of_crashing(bad):
    r = check_plan(bad, verify_sources=True)
    assert r["ok"] is False and r["errors"]


def test_cli_reports_a_malformed_plan_as_failed(tmp_path, capsys):
    f = tmp_path / "plan.json"
    f.write_text(json.dumps({"fps": "24", "duration_frames": 10, "shots": [None]}), encoding="utf-8")
    assert cli.main(["motion-check", "--plan", str(f), "--skip-source-hashes"]) == 1
    assert '"status": "failed"' in capsys.readouterr().out
