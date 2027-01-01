from test_clip_catcher import pc

from pipeline_bridges import clip_catcher as cc


def test_resumed(pc, monkeypatch):
    pc.clip("live.mp4", b"abc")
    pc.order("3 | short.mp4", "6 | long.mp4")
    copy = cc.copy

    def resume(source, target):
        with source.open("ab") as stream:
            stream.write(b"def")
        return copy(source, target)

    monkeypatch.setattr(cc, "copy", resume)
    pc.go("--run")
    assert not (pc.cut / "short.mp4").exists(), pc.record()
