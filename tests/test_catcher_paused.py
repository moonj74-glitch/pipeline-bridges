from test_clip_catcher import pc


def test_paused(pc):
    source = pc.clip("live.mp4", b"abc", age=11)
    pc.order("3 | short.mp4", "6 | long.mp4")
    with source.open("ab") as writer:
        pc.go("--run")
        writer.write(b"def")
    assert not (pc.cut / "short.mp4").exists(), pc.record()
