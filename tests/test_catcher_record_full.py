from test_clip_catcher import pc

import errno
from pathlib import Path

from pipeline_bridges import clip_catcher as cc


def test_record_full(pc, monkeypatch):
    pc.clip("a.mp4", b"abc" * 20)
    pc.order("60 | shot.mp4")
    original = Path.open

    def full(path, mode="r", *args, **kwargs):
        if path.name == cc.RECORD and mode == "a":
            raise OSError(errno.ENOSPC, "record disk full")
        return original(path, mode, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(Path, "open", full)
        try:
            pc.go("--run")
        except OSError as exc:
            assert exc.errno == errno.ENOSPC
    assert (pc.cut / "shot.mp4").exists()
    retry = pc.go("--run")
    assert retry != 0 or pc.record(), "Retry silently accepted an unrecorded copy"
