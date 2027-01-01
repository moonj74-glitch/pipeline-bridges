from test_clip_catcher import pc

from test_clip_catcher import box


def test_two_songs(pc):
    other = pc.cut.parents[1] / "Song B" / "03 Cut"
    other.mkdir(parents=True)
    pc.clip("one.mp4", box(b"mdat", b"abcd") + box(b"uuid", bytes(16)))
    pc.order("12 | first.mp4", f"TO: {other}", "36 | second.mp4")
    pc.go("--run")
    assert not any(pc.cut.iterdir()) and not any(other.iterdir()), pc.record()
