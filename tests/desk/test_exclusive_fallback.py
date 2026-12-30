import os
import pytest
from dispatch_desk.desk import write_new


@pytest.mark.skipif(os.name != "posix", reason="POSIX rename replaces a competing file")
def test_no_replacing_rename_without_hard_links(tmp_path, monkeypatch):
    dest = tmp_path / "result.txt"
    def unavailable(*args):
        raise OSError("no hard links")
    original = os.rename
    def competing_writer(src, target):
        if target == dest:
            dest.write_bytes(b"other writer")
            pytest.fail("rename would overwrite the other writer")
        return original(src, target)
    monkeypatch.setattr(os, "link", unavailable)
    monkeypatch.setattr(os, "rename", competing_writer)
    with pytest.raises(OSError, match="no hard links"):
        write_new(dest, b"first writer")
