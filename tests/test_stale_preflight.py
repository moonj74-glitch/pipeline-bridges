from types import SimpleNamespace
import pytest
from pipeline_bridges import cli
from pipeline_bridges.job import JobStore


def test_preflight_cannot_certify_later_revision(song, monkeypatch):
    store = JobStore(song["job"])
    def concurrent_edit(job, stage):
        store.set_timing(duration_seconds=21)
        return {"ok": True}
    monkeypatch.setattr(cli, "preflight_job", concurrent_edit)
    with pytest.raises(ValueError, match="revision changed"):
        cli._preflight(SimpleNamespace(job=song["job"], stage="timeline", output=None, record=True))
    assert store.load()["timing"]["duration_seconds"] == 21
