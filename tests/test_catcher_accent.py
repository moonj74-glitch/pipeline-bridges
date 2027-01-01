from test_clip_catcher import pc


def test_accent(pc):
    pc.clip("a.mp4", b"abc")
    data = f"TO: {pc.cut}\n3 | ".encode() + "Café.mp4".encode("cp1252")
    (pc.lists / "CLIP LIST - one.txt").write_bytes(data)
    pc.go("--run")
    assert not (pc.cut / "Caf\ufffd.mp4").exists(), pc.record()
