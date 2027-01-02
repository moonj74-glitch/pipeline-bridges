"""Fake-process adapter tests; no real tool, API, render, or spend. Signed: Vibe Computer Code."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline_bridges.adapters import (
    Command,
    ProcessResult,
    _payload_status,
    _shotlist_import,
    _validate_payload,
    ToolError,
    ToolOptions,
    build_command,
    execute_tool,
)
from conftest import shotlist_payload
from pipeline_bridges.job import JobStore
from pipeline_bridges.paths import sha256


class FakeRunner:
    def __init__(self, result):
        self.result = result
        self.commands = []

    def run(self, command):
        self.commands.append(command)
        if callable(self.result):
            return self.result(command)
        if isinstance(self.result, ProcessResult):
            return self.result
        return ProcessResult(0, json.dumps(self.result), "")


def configure(song):
    folder = song["folder"]
    store = JobStore(song["job"])
    store.set_output("lrc", folder / "new.lrc")
    store.set_output("stills_dir", folder / "stills")
    store.set_output("shotlist_dir", folder / "shotlists")
    store.set_output("animator_manifest", folder / "animator.json")
    store.set_output("render", folder / "render.mp4")
    lipsync_root = folder / "lipsync"
    store.set_lipsync_dir(lipsync_root)
    (folder / "animator.json").write_text("{}", encoding="utf-8")
    lipsync_root.mkdir()
    (lipsync_root / "queue.json").write_text("{}", encoding="utf-8")
    return store


def test_default_plan_is_no_write_for_every_tool(song):
    store = configure(song)
    before = store.load()["revision"]
    for tool in ("shotlist", "lyric-timer", "draft-stills", "animator", "lipsync"):
        result = execute_tool(tool, song["job"])
        assert result["mode"] == "plan"
        assert result["writes"] is False
        assert result["command"]["paid"] is False
    assert store.load()["revision"] == before
    assert not (song["folder"] / "job.json.run.lock").exists()


def test_command_boundaries(song):
    store = configure(song)
    job = store.load()
    shotlist = build_command("shotlist", job, ToolOptions(), for_run=False)
    lyric = build_command("lyric-timer", job, ToolOptions(words=True), for_run=False)
    draft = build_command("draft-stills", job, ToolOptions(), for_run=False)
    animator = build_command("animator", job, ToolOptions(), for_run=False)
    lipsync = build_command("lipsync", job, ToolOptions(), for_run=False)
    assert "--dry-run" in shotlist.argv
    assert "--words" in lyric.argv and "--run" not in lyric.argv
    assert "--run" not in draft.argv and draft.estimate_usd is None
    reserved = build_command("draft-stills", job, ToolOptions(estimate_per_image_usd=0.25), for_run=False)
    assert reserved.estimate_usd == 0.25
    assert "--estimate-per-image-usd" in reserved.argv
    with pytest.raises(ValueError, match="at least"):
        build_command("draft-stills", job, ToolOptions(estimate_per_image_usd=1e-10), for_run=False)
    assert "--dry-run" in animator.argv
    assert "lipsync.queue" in lipsync.argv and "--run" not in lipsync.argv


def test_paid_draft_run_fails_closed_before_process(song):
    store = configure(song)
    before = store.load()["revision"]
    runner = FakeRunner({"mode": "run"})
    with pytest.raises(ValueError, match="SPEND STOP"):
        execute_tool("draft-stills", song["job"], ToolOptions(run=True), runner=runner)
    with pytest.raises(ValueError, match="exceeds"):
        execute_tool(
            "draft-stills", song["job"],
            ToolOptions(run=True, approve_spend=True, spend_ceiling_usd=0.10, estimate_per_image_usd=0.25), runner=runner,
        )
    before_stop = store.load()["revision"]
    with pytest.raises(ValueError, match="Preflight failed"):
        execute_tool(
            "draft-stills", song["job"],
            ToolOptions(run=True, approve_spend=True, spend_ceiling_usd=0.30, estimate_per_image_usd=0.25), runner=runner,
        )
    assert runner.commands == []
    data = store.load()
    assert data["revision"] == before_stop + 1  # only the stop audit is written
    assert data["tools"]["draft-stills"]["status"] == "preflight-stop"
    assert not any(row.get("action") == "run-started" for row in data["history"])
    assert not any(isinstance(state, dict) and state.get("status") == "running" for state in data["tools"].values())
    assert store.load()["revision"] >= before


def test_lyric_preview_then_local_run_updates_manifest(song):
    store = configure(song)
    preview_runner = FakeRunner({"mode": "preview", "api_calls": 0})
    preview = execute_tool("lyric-timer", song["job"], ToolOptions(preview=True), runner=preview_runner)
    assert preview["mode"] == "preview"
    assert "--run" not in preview_runner.commands[0].argv

    output = song["folder"] / "new.lrc"

    def produce_lrc(command):
        output.write_text("[00:01.00]First line\n[00:11.00]Second line\n", encoding="utf-8")
        return ProcessResult(0, json.dumps({
            "mode": "run", "output": str(output), "doubtful_lines": ["Second line"], "lines": [],
            "api_calls": 0, "local_only": True,
        }), "")

    run_runner = FakeRunner(produce_lrc)
    result = execute_tool("lyric-timer", song["job"], ToolOptions(run=True), runner=run_runner)
    assert "--run" in run_runner.commands[0].argv
    data = store.load()
    assert data["inputs"]["lrc"]["path"] == str(output.resolve())
    assert data["inputs"]["lrc"]["doubtful_lines"] == ["Second line"]
    assert data["timing"]["reviewed"] is False
    assert result["job_revision"] == data["revision"]


def test_draft_preview_records_zero_call_plan(song):
    store = configure(song)
    plan = [{"shot": 1, "kind": "still", "file": "001_1.png", "prompt": "synthetic"}]
    runner = FakeRunner({"mode": "preview", "api_calls": 0, "plan": plan})
    execute_tool("draft-stills", song["job"], ToolOptions(preview=True), runner=runner)
    data = store.load()
    assert data["tools"]["draft-stills"]["details"]["api_calls"] == 0
    assert data["tools"]["draft-stills"]["preview_plan"] == plan
    assert data["tools"]["draft-stills"]["preview_only"] is None
    assert data["tools"]["draft-stills"]["preview_shotlist_sha256"] == data["inputs"]["shotlist"]["sha256"]
    assert not (song["folder"] / "stills").exists()


def test_draft_preview_records_only_filter(song):
    store = configure(song)
    plan = [{"shot": 1, "kind": "still", "file": "001_1.png", "prompt": "synthetic"}]
    runner = FakeRunner({"mode": "preview", "api_calls": 0, "plan": plan})
    execute_tool("draft-stills", song["job"], ToolOptions(preview=True, only=[1]), runner=runner)
    data = store.load()
    assert data["tools"]["draft-stills"]["preview_only"] == [1]
    assert "--only" in runner.commands[0].argv


def test_shotlist_dry_run_supplies_later_estimate(song):
    store = configure(song)
    runner = FakeRunner({"dry_run": True, "max_usd_total": 1.25, "songs": []})
    execute_tool("shotlist", song["job"], ToolOptions(preview=True), runner=runner)
    command = build_command("shotlist", store.load(), ToolOptions(), for_run=True)
    assert command.paid is True
    assert command.estimate_usd == 1.25


def test_animator_local_run_verifies_render(song):
    store = configure(song)
    render = song["folder"] / "render.mp4"

    def make(command):
        render.write_bytes(b"synthetic mp4 fixture")
        return ProcessResult(0, "Created synthetic render\n", "")

    runner = FakeRunner(make)
    execute_tool("animator", song["job"], ToolOptions(run=True), runner=runner)
    data = store.load()
    assert data["outputs"]["render"] == str(render.resolve())
    assert data["tools"]["offline-music-animator"]["render_sha256"]


def test_failure_is_recorded_without_copying_stdout(song):
    store = configure(song)
    runner = FakeRunner(ProcessResult(1, "not json; do-not-copy-this", "synthetic failure"))
    with pytest.raises(ToolError):
        execute_tool("lyric-timer", song["job"], ToolOptions(preview=True), runner=runner)
    data = store.load()
    assert data["tools"]["lyric-timer"]["status"] == "failed"
    assert "do-not-copy-this" not in song["job"].read_text(encoding="utf-8")


def test_concurrent_edit_during_run_requires_recovery_and_preserves_edit(song):
    store = configure(song)

    def concurrent(command):
        store.record("manual", "concurrent-edit", "ok", {"preserved": True}, allow_running=True)
        return ProcessResult(0, json.dumps({"mode": "preview", "api_calls": 0}), "")

    runner = FakeRunner(concurrent)
    with pytest.raises(ToolError, match="revision changed|recovery"):
        execute_tool("lyric-timer", song["job"], ToolOptions(preview=True), runner=runner)
    data = store.load()
    assert data["tools"]["manual"]["details"]["preserved"] is True
    assert data["tools"]["lyric-timer"]["status"] == "unknown"
    assert any(row["action"] == "recovery-required" for row in data["history"])


def test_running_state_blocks_another_execution(song):
    store = configure(song)

    def mark_running(data):
        data["tools"]["lyric-timer"] = {"status": "running", "action": "run-started", "details": {}}

    store.update("fixture", "crash-fixture", mark_running)
    with pytest.raises(ValueError, match="manual edits are refused"):
        store.record("manual", "casual-edit", "ok", {})
    runner = FakeRunner({"mode": "preview", "api_calls": 0})
    with pytest.raises(ValueError, match="marked running"):
        execute_tool("lyric-timer", song["job"], ToolOptions(preview=True), runner=runner)
    assert runner.commands == []


def test_preview_reporting_api_spend_is_not_success(song):
    store = configure(song)
    runner = FakeRunner({"mode": "preview", "api_calls": 1, "plan": []})
    with pytest.raises(ToolError, match="zero API calls"):
        execute_tool("draft-stills", song["job"], ToolOptions(preview=True), runner=runner)
    assert store.load()["tools"]["draft-stills"]["status"] == "failed"


def test_money_fields_are_labeled_unverified(song):
    store = configure(song)
    runner = FakeRunner({
        "dry_run": True, "max_usd_total": 1.25, "spent_usd": 0.0,
        "month_usd": 2.0, "songs": [{"spent_usd": 0.5}],
    })
    execute_tool("shotlist", song["job"], ToolOptions(preview=True), runner=runner)
    details = store.load()["tools"]["shotlist-maker"]["details"]
    assert details["reported_spent_usd_unverified"] == 0.0
    assert details["reported_month_usd_unverified"] == 2.0
    assert details["songs"][0]["reported_spent_usd_unverified"] == 0.5
    assert "spent_usd" not in details and "month_usd" not in details
    assert "spent_usd" not in details["songs"][0]


def test_job_paths_and_runtimes_are_revalidated(song):
    store = configure(song)
    job = store.load()
    job["inputs"]["audio"]["path"] = r"C:\Users\jason\OneDrive\song.wav"
    with pytest.raises(ValueError, match="OneDrive"):
        build_command("lyric-timer", job, ToolOptions(), for_run=False)

    job = store.load()
    job["runtimes"]["python"] = r"C:\Windows\System32\calc.exe"
    with pytest.raises(ValueError, match="outside|absolute"):
        build_command("lyric-timer", job, ToolOptions(), for_run=False)


def test_source_evidence_is_hashed_and_runtime_limited(song):
    store = configure(song)
    command = build_command("draft-stills", store.load(), ToolOptions(), for_run=False)
    evidence = command.no_spend_evidence
    assert evidence["status"] == "VERIFIED_FROM_SOURCE__RUNTIME_NOT_RETESTED"
    assert len(evidence["sha256"]) == 64
    assert "--run" not in command.argv
    assert command.to_dict()["ceiling_comparison"].startswith("ADVISORY ONLY")


def test_execution_refuses_existing_new_output(song):
    store = configure(song)
    output = song["folder"] / "new.lrc"
    output.write_text("existing", encoding="utf-8")
    before = store.load()["revision"]
    runner = FakeRunner({"mode": "preview", "api_calls": 0})
    with pytest.raises(ValueError, match="already exists"):
        execute_tool("lyric-timer", song["job"], ToolOptions(preview=True), runner=runner)
    assert runner.commands == []
    assert store.load()["revision"] == before


def test_result_outside_song_is_rejected(song):
    store = configure(song)
    outside = song["folder"].parent / "outside.lrc"
    outside.write_text("[00:01.00]Outside\n", encoding="utf-8")
    runner = FakeRunner({
        "mode": "run", "output": str(outside), "api_calls": 0,
        "local_only": True, "doubtful_lines": [], "lines": [],
    })
    with pytest.raises(ToolError, match="escaped the song folder"):
        execute_tool("lyric-timer", song["job"], ToolOptions(run=True), runner=runner)
    data = store.load()
    assert data["tools"]["lyric-timer"]["status"] == "failed"
    assert data["inputs"]["lrc"] is None


def test_relative_shotlist_result_resolves_under_output_dir(song):
    store = configure(song)
    job = store.load()
    command = build_command("shotlist", job, ToolOptions(), for_run=True)
    out_dir = song["folder"] / "shotlists"
    out_dir.mkdir()
    result = out_dir / "Synthetic Song - Shot List.json"
    result.write_text(json.dumps(shotlist_payload()), encoding="utf-8")
    imported = _shotlist_import(command, job, {"songs": [{"files": [result.name]}]})
    assert imported["entry"]["path"] == str(result.resolve())


def test_overwrite_evidence_is_explicit_for_every_tool(song):
    store = configure(song)
    job = store.load()
    for tool in ("shotlist", "lyric-timer", "draft-stills", "animator", "lipsync"):
        evidence = build_command(tool, job, ToolOptions(), for_run=False).no_spend_evidence
        assert evidence.get("overwrite_behavior")
        assert evidence.get("overwrite_evidence")
    lipsync = build_command("lipsync", job, ToolOptions(), for_run=False).no_spend_evidence
    assert lipsync["overwrite_behavior"].startswith("VERIFIED_FROM_SOURCE__RUNTIME_NOT_RETESTED")
    assert "DO NOT KNOW" in lipsync["overwrite_evidence"]["note"]


def test_lipsync_actual_render_requires_separate_test_approval(song):
    store = configure(song)
    before = store.load()["revision"]
    runner = FakeRunner({"mode": "run"})
    with pytest.raises(ValueError, match="LIP SYNC TEST STOP"):
        execute_tool("lipsync", song["job"], ToolOptions(run=True), runner=runner)
    assert runner.commands == []
    assert store.load()["revision"] == before
    plan = build_command("lipsync", store.load(), ToolOptions(), for_run=False)
    assert "--dry-run" in plan.argv and "--approve-test" not in plan.argv


def test_lipsync_inconsistent_output_triple_is_refused_before_process(song):
    store = configure(song)
    wrong = song["folder"] / "lipsync" / "wrong-name.json"
    wrong.write_text("{}", encoding="utf-8")
    store.set_output("lipsync_queue", wrong, exists=True)
    before = store.load()["revision"]
    runner = FakeRunner({"mode": "dry-run"})
    with pytest.raises(ValueError, match="outputs must be"):
        execute_tool("lipsync", song["job"], ToolOptions(preview=True), runner=runner)
    assert runner.commands == []
    assert store.load()["revision"] == before


def test_lipsync_dry_run_contract_accepts_honest_missing_runtime(song, monkeypatch):
    store = configure(song)
    monkeypatch.setattr(
        "pipeline_bridges.preflight.preflight_job",
        lambda job, stage: {"ok": True, "errors": [], "checks": {}},
    )
    queue = song["folder"] / "lipsync" / "queue.json"
    payload = {
        "schema": "aaa-lipsync-result-v1", "signed_by": "Vibe Computer Code", "mode": "dry-run",
        "queue_path": str(queue.resolve()), "queue_sha256": sha256(queue),
        "local_only": True, "api_calls": 0, "renders": 0, "ok": True, "valid": True,
        "runtime_ready": False, "missing_prerequisites": ["Rhubarb"],
        "entries": [{"id": "S2_L1", "valid": True}], "result_manifest_created": False,
    }
    runner = FakeRunner(payload)
    result = execute_tool("lipsync", song["job"], ToolOptions(preview=True), runner=runner)
    assert result["status"] == "ok"
    assert result["result"]["runtime_ready"] is False
    assert "--dry-run" in runner.commands[0].argv
    assert store.load()["tools"]["lip-sync-studio"]["status"] == "ok"


def test_lipsync_run_result_is_read_back_and_output_hash_verified(song, monkeypatch):
    store = configure(song)
    folder = song["folder"]
    store.update("fixture", "queued-clip", lambda data: data["shots"][1].update({
        "status": "lipsync_queued",
        "clips": [{"queue_id": "S2_L1", "folder": "S2_L1", "status": "QUEUED__NOT_RENDERED",
                   "song_start": 0.0, "song_end": 5.0}],
    }))
    monkeypatch.setattr(
        "pipeline_bridges.preflight.preflight_job",
        lambda job, stage: {"ok": True, "errors": [], "checks": {}},
    )
    queue = folder / "lipsync" / "queue.json"
    output = folder / "lipsync" / "S2_L1" / "output" / "S2_L1_lipsync_720p.mp4"
    result_path = folder / "lipsync" / "result-manifest.json"
    output.parent.mkdir(parents=True)
    output.write_bytes(b"synthetic rendered bytes; not a real render")
    row = {
        "id": "S2_L1", "folder": "S2_L1",
        "output": "S2_L1/output/S2_L1_lipsync_720p.mp4",
        "output_sha256": sha256(output), "expected_frames": 120, "expected_seconds": 5.0,
    }
    payload = {
        "schema": "aaa-lipsync-result-v1", "signed_by": "Vibe Computer Code", "mode": "run",
        "queue_path": str(queue.resolve()), "queue_sha256": sha256(queue),
        "local_only": True, "api_calls": 0, "renders": 1, "ok": True, "valid": True,
        "result_manifest": str(result_path.resolve()), "result_manifest_created": True,
        "completed": [row], "failed": [], "not_run": [],
        "runtime_ready": True, "missing_prerequisites": [],
    }

    def render_result(command):
        result_path.write_text(json.dumps(payload), encoding="utf-8")
        return ProcessResult(0, json.dumps(payload), "")

    runner = FakeRunner(render_result)
    result = execute_tool(
        "lipsync", song["job"], ToolOptions(run=True, approve_lipsync_test=True), runner=runner,
    )
    assert result["status"] == "ok"
    assert "--approve-test" in runner.commands[0].argv
    data = store.load()
    clip = data["shots"][1]["clips"][0]
    assert clip["status"] == "RENDERED__TEST_ONLY__NOT_APPROVED"
    assert clip["output_sha256"] == row["output_sha256"]
    assert clip["duration_verification"] == "EXPECTED_WHOLE_FRAME_QUANTIZATION__NOT_MEASURED"
    assert data["shots"][1]["status"] == "lipsync_rendered_test_only_not_approved"
    assert data["inputs"]["lipsync_result"]["sha256"] == sha256(result_path)


def test_draft_estimate_uses_current_file_and_tool_case_sensitive_kind(song):
    store = configure(song)
    payload = shotlist_payload()
    shots = payload["shot_list"]["sections"][0]["shots"]
    shots[0]["kind"] = "STILL"
    shots[1]["kind"] = "LIP_SYNC"
    shots[1]["image_prompt"] = "Actual case-sensitive tool counts this; preflight must reject the variant"
    song["shotlist"].write_text(json.dumps(payload), encoding="utf-8")
    command = build_command("draft-stills", store.load(), ToolOptions(), for_run=False)
    assert command.estimate_usd is None  # no invented dollar figure without an explicit reserve
    command = build_command("draft-stills", store.load(), ToolOptions(estimate_per_image_usd=0.25), for_run=False)
    assert command.estimate_usd == 0.5  # explicit reserve x the tool's actual filtered set
    shots[0]["kind"] = None
    shots[0]["image_prompt"] = None
    shots[1]["image_prompt"] = None
    song["shotlist"].write_text(json.dumps(payload), encoding="utf-8")
    command = build_command("draft-stills", store.load(), ToolOptions(estimate_per_image_usd=0.25), for_run=False)
    assert command.estimate_usd == 0.0  # null is empty, never the string "None"


def test_invalid_generated_shotlist_is_recorded_as_post_spend_failure(song, monkeypatch):
    store = configure(song)
    asked = build_command("shotlist", store.load(), ToolOptions(), for_run=True)
    store.update(
        "fixture", "dry-run-estimate",
        lambda data: data["tools"].update({"shotlist-maker": {
            "action": "preview", "details": {"max_usd_total": 1.0},
            "command": [*asked.argv, "--dry-run"], "no_spend_evidence": asked.no_spend_evidence,
        }}),
    )
    monkeypatch.setattr(
        "pipeline_bridges.preflight.preflight_job",
        lambda job, stage: {"ok": True, "errors": [], "checks": {}},
    )
    payload = shotlist_payload()
    payload["shot_list"]["sections"][0]["shots"][1]["shot"] = 1
    out_dir = song["folder"] / "shotlists"

    def generate_invalid(command):
        out_dir.mkdir()
        result = out_dir / "generated.json"
        result.write_text(json.dumps(payload), encoding="utf-8")
        return ProcessResult(0, json.dumps({
            "dry_run": False, "songs": [{"status": "written", "files": [result.name]}],
        }), "")

    runner = FakeRunner(generate_invalid)
    with pytest.raises(ToolError, match="Shot numbers must be unique"):
        execute_tool(
            "shotlist", song["job"],
            ToolOptions(run=True, approve_spend=True, spend_ceiling_usd=2.0), runner=runner,
        )
    data = store.load()
    assert len(runner.commands) == 1  # fake process only; no real API or money
    assert data["tools"]["shotlist-maker"]["status"] == "failed"
    failure = next(row for row in data["history"] if row["action"] == "run-failed")
    assert "Shot numbers must be unique" in failure["details"]["error"]


def test_both_known_ways_draft_stills_writes_its_manifest_are_described_and_others_refused(song):
    job = configure(song).load()
    source = Path(job["tool_paths"]["draft_stills"]) / "draft_stills" / "cli.py"
    old = source.read_text(encoding="utf-8")
    behaviour = lambda: build_command("draft-stills", job, ToolOptions(), for_run=False).no_spend_evidence["overwrite_behavior"]  # noqa: E731
    assert "rewrite is a labeled hazard" in behaviour()
    source.write_text(old.replace('manifest_path.write_text("{}")', "_write_manifest(manifest_path, b'{}')"), encoding="utf-8")
    assert "keeps the earlier manifest" in behaviour()
    source.write_text(old.replace('manifest_path.write_text("{}")', "something_new(manifest_path)"), encoding="utf-8")
    with pytest.raises(ValueError, match="not recognized"):
        behaviour()


@pytest.mark.parametrize("statuses, expected", [
    (["written"], "ok"), (["partly_written"], "partial"), (["written", "not_started"], "partial"),
    (["not_started"], "failed"), (["held", "not_started"], "failed"),
])
def test_every_shotlist_result_is_understood(statuses, expected):
    command = Command(tool="shotlist", record_name="shotlist-maker", argv=[], cwd=Path("."),
                      paid=True, estimate_usd=1.0, estimate_basis="synthetic", no_spend_evidence={})
    assert _payload_status(command, {"songs": [{"status": s} for s in statuses]}, True) == expected


def test_draft_run_payload_must_explicitly_report_run_mode():
    command = Command(
        tool="draft-stills", record_name="draft-stills", argv=[], cwd=Path("."),
        paid=True, estimate_usd=1.0, estimate_basis="synthetic", no_spend_evidence={},
    )
    with pytest.raises(ValueError, match="mode=run"):
        _validate_payload(command, {}, for_run=True)
    with pytest.raises(ValueError, match="mode=run"):
        _validate_payload(command, {"mode": "preview"}, for_run=True)
    _validate_payload(command, {"mode": "run"}, for_run=True)


# Signed: Vibe Computer Code.


def test_a_tool_that_worked_is_not_broken_by_an_odd_character():
    import sys
    from types import SimpleNamespace
    from pipeline_bridges.adapters import SubprocessRunner
    argv = [sys.executable, "-c", r"import sys; sys.stdout.buffer.write(b'made \xff.txt')"]
    result = SubprocessRunner().run(SimpleNamespace(argv=argv, cwd=None))
    assert result.returncode == 0 and result.stdout.startswith("made ") and result.stdout.endswith(".txt")
