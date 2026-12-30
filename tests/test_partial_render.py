from types import SimpleNamespace
from pipeline_bridges.adapters import _payload_status


def test_unrun_clip_prevents_success():
    result = {"completed": [{"id": "A"}], "failed": [], "not_run": [{"id": "B"}]}
    assert _payload_status(SimpleNamespace(tool="lipsync"), result, True) == "partial"
