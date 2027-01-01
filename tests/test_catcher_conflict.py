from test_clip_catcher import pc


def test_conflict(pc):
    pc.clip("a.mp4", b"abc")
    pc.order("3 | first.mp4", "4 | first.mp4", "3 | second.mp4")
    pc.go("--run")
    assert not (pc.cut / "second.mp4").exists(), pc.record()
