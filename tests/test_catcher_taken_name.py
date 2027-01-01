from test_clip_catcher import pc


def test_taken_name(pc):
    (pc.cut / "shot.mp4").write_bytes(b"old")
    pc.clip("incoming.mp4", b"new")
    pc.order("3 | shot.mp4")
    pc.go("--run")
    assert (pc.cut / "shot.mp4").read_bytes() == b"old"
    assert "LOOK" in pc.record(), "Different bytes, no warning"
