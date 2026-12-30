from pipeline_bridges import suite


def test_incomplete_new_check_never_runs_stale_copy(tmp_path, monkeypatch):
    monkeypatch.setattr(suite, "SURGE", tmp_path)
    for version in (1, 2):
        folder = tmp_path / f"PROGRAM P09 - Demo - v{version}"
        folder.mkdir()
        if version == 1:
            (folder / "demo.py").write_text("print('old')")
    assert "P09" not in suite.checks()
