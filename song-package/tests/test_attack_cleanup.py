from types import SimpleNamespace

import pytest

from song_package import cli


def test_losing_builder_must_not_remove_winners_work(tmp_path, monkeypatch):
    attempted = []

    def concurrent_start(args, staging):
        staging.mkdir()  # Another builder won after make() checked exists().
        raise cli.Problem("Already in use")

    monkeypatch.setattr(cli, "ready", lambda: None)
    monkeypatch.setattr(cli, "build", concurrent_start)
    monkeypatch.setattr(cli.shutil, "rmtree", lambda path, **kw: attempted.append(path))
    with pytest.raises(cli.Problem):
        cli.make(SimpleNamespace(out=tmp_path / "Nest"))
    assert not attempted
