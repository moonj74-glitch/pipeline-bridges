from test_clip_catcher import pc


def test_long_name(pc):
    name = "a" * 247 + ".mp4"  # 251 bytes; temp wrapper brings it to 256
    pc.clip("a.mp4", b"abc")
    pc.order(f"3 | {name}")
    assert pc.go() == 0
    assert pc.go("--run") == 0, pc.record()
