"""The shared-month checker: all three programs or none. Made-up packages only."""
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1] / "packages" / "shared-month"


@pytest.fixture
def check():
    spec = importlib.util.spec_from_file_location("shared_month_check", HERE / "check.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), "-c", "user.name=T", "-c", "user.email=t@example.invalid", *args],
                          capture_output=True, text=True, check=True).stdout.strip()


def test_two_out_of_three_is_not_ready(check, tmp_path, capsys):
    wanted = {}
    for name in check.WANTED:
        package = tmp_path / name / "pkg"
        package.mkdir(parents=True)
        (package / "a.py").write_bytes(b"x = 1\ny = 2\n")
        git(tmp_path / name, "init", "-q")
        git(tmp_path / name, "add", ".")
        git(tmp_path / name, "commit", "-q", "-m", "synthetic")
        wanted[name] = {"package": "pkg", "commit": git(tmp_path / name, "rev-parse", "HEAD"), "python_sha256": check.digest(package)}
    check.WANTED.clear()
    check.WANTED.update(wanted)
    assert check.main(["source", str(tmp_path)]) == 0
    changed = tmp_path / "draft-stills" / "pkg" / "a.py"
    changed.write_bytes(b"x = 1\r\ny = 2\r\n")
    assert check.main(["source", str(tmp_path)]) == 0, "Windows line endings are not a different version"
    changed.write_bytes(b"x = 1\ny = 3\n")
    assert check.main(["source", str(tmp_path)]) == 1
    assert "draft-stills: its program files are not the tested ones" in capsys.readouterr().out


def test_the_first_version_is_kept_as_it_was():
    first = json.loads((HERE / "history" / "versions-1.json").read_text(encoding="utf-8"))["programs"]
    assert [p["commit"][:7] for p in first.values()] == ["b42be5e", "6dc1f78", "d21556e"]
    now = json.loads((HERE / "versions.json").read_text(encoding="utf-8"))
    assert now["version"] == 2 and now["earlier"] == ["history/versions-1.json"]
    assert now["programs"]["draft-stills"] == first["draft-stills"]


def test_the_plan_and_the_version_list_name_the_same_commits():
    versions, plan = json.loads((HERE / "versions.json").read_text(encoding="utf-8")), (HERE / "README.md").read_text(encoding="utf-8")
    assert set(versions["programs"]) == {"shotlist-maker", "sync-pitch-kit", "draft-stills"}
    for want in versions["programs"].values():
        assert want["commit"] in plan and want["goes_back_to"][:7] in plan
