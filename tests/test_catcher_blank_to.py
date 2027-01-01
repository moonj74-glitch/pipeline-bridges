from test_clip_catcher import pc


def test_blank_to(pc):
    pc.clip("new.mp4", b"next")
    pc.order("1 | first.mp4", "TO:", "4 | second.mp4")
    pc.go("--run")
    assert not (pc.cut / "second.mp4").exists(), pc.record()
