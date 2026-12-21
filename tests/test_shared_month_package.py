"""The shared-month checker: all three programs or none. Made-up packages only."""
import hashlib
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1] / "packages" / "shared-month"
VERSIONS = json.loads((HERE / "versions.json").read_text(encoding="utf-8"))


@pytest.fixture
def check():
    spec = importlib.util.spec_from_file_location("shared_month_check", HERE / "check.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), "-c", "user.name=T", "-c", "user.email=t@example.invalid", *args],
                          capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def folder(check, tmp_path):
    """Made-up copies of all four, each with one test file that holds the tests a race must not end without."""
    for name, want in [*check.WANTED.items(), *check.COMPARED.items()]:
        root = tmp_path / name
        (root / "pkg").mkdir(parents=True)
        (root / "pkg" / "a.py").write_bytes(b"x = 1\ny = 2\n")
        (root / "tests").mkdir()
        named = sorted(check.TOGETHER.get(name, {"test_it"}) | ({check.ALL_FOUR} if name in ("shotlist-maker", "sync-pitch-kit") else set()))
        (root / "tests" / "test_money_files.py").write_text("".join(f"def {t}():\n    pass\n\n" for t in named), encoding="utf-8")
        git(root, "init", "-q")
        accept(check, want, root)
    return tmp_path


def accept(check, want, root):
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "synthetic")
    want.update(package="pkg", commit=git(root, "rev-parse", "HEAD"), python_sha256=check.digest(root / "pkg"), race_tests=["test_money_files"])


def test_two_out_of_three_is_not_ready(check, folder, capsys):
    assert check.main(["source", str(folder)]) == 0
    changed = folder / "draft-stills" / "pkg" / "a.py"
    changed.write_bytes(b"x = 1\ny = 3\n")
    assert check.main(["source", str(folder)]) == 1
    assert "draft-stills: its program files are not the tested ones" in capsys.readouterr().out


@pytest.mark.parametrize("autocrlf", ["true", "false"])
def test_windows_line_endings_are_not_a_different_version(check, folder, autocrlf):
    root = folder / "draft-stills"
    git(root, "config", "core.autocrlf", autocrlf)
    (root / "pkg" / "a.py").write_bytes(b"x = 1\r\ny = 2\r\n")
    assert check.main(["source", str(folder)]) == 0


@pytest.mark.parametrize("name", sorted(VERSIONS["programs"]))
@pytest.mark.parametrize("key", ["commit", "python_sha256"])
def test_each_pin_is_checked_on_its_own(check, folder, capsys, name, key):
    good = check.WANTED[name][key]
    check.WANTED[name][key] = ("0" if good[0] != "0" else "1") + good[1:]
    for command in ("source", "race"):
        assert check.main([command, str(folder)]) == 1
        out = capsys.readouterr().out
        assert f"NOT READY  {name}: " in out and "passed" not in out, "nothing may be run against the wrong version"


@pytest.mark.parametrize("name", sorted(VERSIONS["programs"]))
def test_a_missing_program_or_a_later_commit_is_not_ready(check, folder, name):
    git(folder / name, "commit", "-q", "--allow-empty", "-m", "one more")
    assert check.main(["source", str(folder)]) == 1
    (folder / name).rename(folder / "elsewhere")
    assert check.main(["source", str(folder)]) == 1


@pytest.mark.parametrize("staged", [False, True])
def test_a_changed_test_is_not_ready(check, folder, capsys, staged):
    (folder / "shotlist-maker" / "tests" / "test_money_files.py").write_text("def test_nothing(): pass\n", encoding="utf-8")
    if staged:
        git(folder / "shotlist-maker", "add", ".")
    assert check.main(["race", str(folder)]) == 1
    assert "shotlist-maker: a file has been changed since that commit" in capsys.readouterr().out


@pytest.mark.parametrize("damage", [
    lambda w: w.pop("draft-stills"), lambda w: w["draft-stills"].pop("commit"), lambda w: w["draft-stills"].update(commit=""),
    lambda w: w["draft-stills"].update(commit="121e251"), lambda w: w["draft-stills"].update(python_sha256=None)])
def test_a_damaged_version_list_never_matches(check, folder, damage):
    damage(check.WANTED)
    assert [check.main(a) for a in (["source", str(folder)], ["race", str(folder)], ["installed"])] == [1, 1, 1]


def test_a_race_with_and_without_status_board(check, folder, capsys, monkeypatch):
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k nothing_at_all")  # a leftover setting must not quietly leave tests out
    assert check.main(["race", str(folder)]) == 0
    assert "Status Board gives the same answers." in capsys.readouterr().out
    git(folder / "status-board", "commit", "-q", "--allow-empty", "-m", "another version")
    assert check.main(["source", str(folder)]) == 0, "Status Board is not one of the three"
    assert check.main(["race", str(folder)]) == 1
    assert "status-board: at " in capsys.readouterr().out
    (folder / "status-board").rename(folder / "elsewhere")
    assert check.main(["race", str(folder)]) == 0
    assert "it was not compared" in capsys.readouterr().out


@pytest.mark.parametrize("text, says", [
    ("import pytest\n@pytest.mark.skip\ndef test_racing_the_real_shot_list_maker_and_pitch_kit(): pass\n", "was not complete"),
    ("def test_something_else(): pass\n", "did not run test_racing_the_real_shot_list_maker_and_pitch_kit"),
    ("def test_racing_the_real_shot_list_maker_and_pitch_kit(): assert 0\n", "did not pass"), ("not python", "did not pass")])
def test_a_race_that_did_not_really_happen_is_not_a_pass(check, folder, capsys, text, says):
    root = folder / "draft-stills"
    (root / "tests" / "test_money_files.py").write_text(text, encoding="utf-8")
    accept(check, check.WANTED["draft-stills"], root)
    assert check.main(["race", str(folder)]) == 1
    assert says in capsys.readouterr().out


def test_earlier_versions_are_kept_as_they_were():
    kept = {
        "versions-1.json": "e49524d0312a4d342c8ab95b89614f9a238a28766c12c6bd916016cdb19c11a3",
        "README-1.md": "757e6daca4e943e6bd2c80d4f7490a5354e36b301882f35d9ffc3d32a73820ef",
        "versions-2.json": "4fe75e2965c0c2656902425c844188f1bb289ce9afcf6d127c549da7d2829a92",
        "README-2.md": "6fe05007ba09ec6881d5bfd94ef204a4458f5e1a5680101306a0520a8f9dca54",
    }
    for name, sha in kept.items():
        assert hashlib.sha256((HERE / "history" / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() == sha, name
    assert VERSIONS["version"] == 3 and VERSIONS["earlier"] == ["history/versions-1.json", "history/versions-2.json"]


def test_the_plan_and_the_version_list_name_the_same_commits():
    plan = (HERE / "README.md").read_text(encoding="utf-8")
    assert set(VERSIONS["programs"]) == {"shotlist-maker", "sync-pitch-kit", "draft-stills"} and set(VERSIONS["compared_with"]) == {"status-board"}
    for want in [*VERSIONS["programs"].values(), *VERSIONS["compared_with"].values()]:
        assert want["commit"] in plan and want["goes_back_to"][:7] in plan
