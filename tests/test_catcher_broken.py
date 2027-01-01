from test_clip_catcher import pc


def test_broken(pc):
    pc.clip("broken.mp4", b"\x00\x00\x10\x00mdat")  # 4096 bytes declared, only 8 present
    pc.order("8 | shot.mp4")
    pc.go("--run")
    assert not (pc.cut / "shot.mp4").exists(), pc.record()
