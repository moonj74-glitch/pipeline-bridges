import os

import pytest

from test_clip_catcher import pc


@pytest.mark.skipif(os.name != "nt", reason="only Windows can say who has a file open")
def test_paused(pc):
    source = pc.clip("live.mp4", b"abc", age=11)
    pc.order("3 | short.mp4", "6 | long.mp4")
    with source.open("ab") as writer:
        pc.go("--run")
        writer.write(b"def")
    assert not (pc.cut / "short.mp4").exists(), pc.record()
