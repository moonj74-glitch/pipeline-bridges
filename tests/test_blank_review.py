import pytest
from pipeline_bridges.job import JobStore, path_entry


def test_whitespace_is_not_a_review(song):
    store = JobStore(song["job"])
    lrc = song["folder"] / "a.lrc"
    lrc.write_text("[00:00.00]aa", encoding="utf-8")
    before = store.update("fixture", "attach", lambda j: j["inputs"].update(lrc=path_entry(lrc)))
    with pytest.raises(ValueError, match="review"):
        store.set_timing(jason_review_note="   ")
    assert store.load() == before
