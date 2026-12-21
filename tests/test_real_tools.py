"""The bridge with the real Shot List Maker and Draft Stills source checked out beside this repository, so a change in
either tool that the bridge would refuse is found here. Previews and made-up pictures only: no key, no API, no real ledger.

Set BRIDGE_TOOLS to the folder that holds shotlist-maker and draft-stills if they are not beside this repository."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from pipeline_bridges.adapters import SubprocessRunner, ToolOptions, build_command, execute_tool
from pipeline_bridges.job import JobStore
from pipeline_bridges.paths import path_entry
from pipeline_bridges.timeline import plan_timeline
from test_timeline import timeline_song  # noqa: F401

TOOLS = Path(os.environ.get("BRIDGE_TOOLS") or Path(__file__).resolve().parents[2])
pytestmark = pytest.mark.skipif(not all((TOOLS / name).is_dir() for name in ("shotlist-maker", "draft-stills")),
                                reason="Shot List Maker and Draft Stills are not checked out beside this repository")

PAID_WITH_A_FAKE_PROVIDER = """
import sys
sys.path.insert(0, sys.argv.pop(1))
from draft_stills import cli, core
core.PRICE_PER_MTOK["test-image"] = (1.0, 2.0)
usage = {"input_tokens": 10, "output_tokens": 10, "total_tokens": 20}
cli.call_image_api = lambda *a: (b"this is not a picture", usage)
sys.exit(cli.main(sys.argv[1:]))
"""


@pytest.fixture
def real(timeline_song, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("CLAUDE_CREDIT_TOOLS_HOME", str(tmp_path / "ledger"))
    for name in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "BACKGROUND_ANTHROPIC_API_KEY", "BACKGROUND_OPENAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    timeline_song["store"].set_output("shotlist_dir", timeline_song["folder"] / "shotlists")
    timeline_song["store"].update("fixture", "real-tools", lambda data: data["tool_paths"].update(
        draft_stills=str(TOOLS / "draft-stills"), shotlist_maker=str(TOOLS / "shotlist-maker")))
    return timeline_song


@pytest.mark.parametrize("tool", ["shotlist", "draft-stills"])
def test_the_bridge_accepts_the_real_source_and_its_preview(real, tmp_path, tool):
    evidence = build_command(tool, real["store"].load(), ToolOptions(), for_run=False).no_spend_evidence
    assert evidence["status"].startswith("VERIFIED_FROM_SOURCE")
    execute_tool(tool, real["job"], ToolOptions(preview=True), runner=SubprocessRunner())
    data = JobStore(real["job"]).load()
    state = data["tools"][{"shotlist": "shotlist-maker"}.get(tool, tool)]
    assert state["status"] == "ok", state
    assert not (tmp_path / "ledger" / "usage.jsonl").exists()
    if tool == "draft-stills":
        assert plan_timeline(data)["shots"][0]["stills"]["status"] == "planned_not_generated"
    else:
        assert state["details"]["max_usd_total"] > 0


def test_a_shotlist_preview_with_a_damaged_log_is_accepted_and_says_the_month_is_unknown(real, tmp_path):
    ledger = tmp_path / "ledger" / "usage.jsonl"
    ledger.parent.mkdir()
    ledger.write_text('{"cut\n', encoding="utf-8")
    execute_tool("shotlist", real["job"], ToolOptions(preview=True), runner=SubprocessRunner())
    details = JobStore(real["job"]).load()["tools"]["shotlist-maker"]["details"]
    assert details["reported_month_usd_unverified"] is None and "can't be read" in details["month_error"]
    assert ledger.read_text(encoding="utf-8") == '{"cut\n'


def test_a_picture_that_was_not_usable_leaves_a_folder_the_timeline_can_read(real, tmp_path, monkeypatch):
    source = (TOOLS / "draft-stills/draft_stills/cli.py").read_text(encoding="utf-8")
    key = source.split('KEY_ENV = "')[1].split('"')[0]
    monkeypatch.setenv(key, "synthetic")
    stills = real["folder"] / "stills"
    run = subprocess.run([sys.executable, "-c", PAID_WITH_A_FAKE_PROVIDER, str(TOOLS / "draft-stills"),
                          "--shotlist", str(real["shotlist"].resolve()), "--output", str(stills), "--run", "--json",
                          "--model", "test-image", "--estimate-per-image-usd", "0.25"], capture_output=True, text=True, timeout=60)
    assert run.returncode == 1, run.stderr
    payload = json.loads(run.stdout.strip().splitlines()[-1])
    assert payload["failed"] and not payload["saved"]
    current = real["store"].load()["inputs"]["shotlist"]
    real["store"].update("fixture", "attach", lambda data: data["inputs"].update(stills_manifest={
        **path_entry(stills / "run-manifest.json"), "data": payload, "only": None,
        "shotlist_path": current["path"], "shotlist_sha256": current["sha256"]}))
    still = plan_timeline(real["store"].load())["shots"][0]["stills"]
    assert still["status"] == "failed__no_still_claimed" and still["path"] is None
