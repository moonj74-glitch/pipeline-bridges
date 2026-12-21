"""Are all three programs that share one monthly spending limit the exact tested versions? Reads only. Never opens the real
usage log, calls no service and installs nothing.

  python check.py source FOLDER    FOLDER holds shotlist-maker, sync-pitch-kit and draft-stills; compares each with versions.json
  python check.py race FOLDER      the same, then runs the three together on a made-up log (needs pytest). With status-board
                                   there too, it must be the version in versions.json, and its answers are compared as well
  python check.py installed        compares the copies this Python would really run; use it straight after installing

Ends with 0 only when all three match. Two out of three is a failure: an older copy ignores the shared limit.
"""
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

VERSIONS = json.loads(Path(__file__).with_name("versions.json").read_text(encoding="utf-8"))
WANTED, COMPARED = VERSIONS["programs"], VERSIONS["compared_with"]
THREE = {"shotlist-maker", "sync-pitch-kit", "draft-stills"}
# The tests that really start the programs together. A race that ends without them passing proves nothing.
TOGETHER = {
    "draft-stills": {"test_racing_the_real_shot_list_maker_and_pitch_kit"},
    "shotlist-maker": {"test_all_three_programs_agree_on_every_line", "test_all_three_stop_when_a_line_is_damaged_while_they_are_running"},
    "sync-pitch-kit": {"test_all_three_programs_agree_on_every_line", "test_all_three_stop_when_a_line_is_damaged_while_they_are_running"},
}
ALL_FOUR = "test_all_four_programs_give_the_same_answer"


def digest(package: Path) -> str:
    """One fingerprint for a package's Python files. Windows line endings don't change it."""
    whole = hashlib.sha256()
    for f in sorted(package.rglob("*.py"), key=lambda p: p.relative_to(package).as_posix()):
        whole.update(f.relative_to(package).as_posix().encode() + b"\0" + f.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return whole.hexdigest()


def pins() -> list[str]:
    """A version list that is cut short or names no real version must not pass for a match."""
    wrong = [f"{name}: not in versions.json" for name in sorted(THREE - set(WANTED))]
    for name, want in {**WANTED, **COMPARED}.items():
        for key, length in (("commit", 40), ("python_sha256", 64)):
            if not re.fullmatch(f"[0-9a-f]{{{length}}}", str(want.get(key))):
                wrong.append(f"{name}: versions.json has no usable {key}")
    return wrong


def git(root: Path, *args: str) -> str | None:
    run = subprocess.run(["git", "--no-optional-locks", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8")
    return None if run.returncode else run.stdout.strip()


def compare(folder: Path, wanted: dict) -> list[str]:
    wrong = []
    for name, want in wanted.items():
        root = folder / name
        if not (root / want["package"]).is_dir():
            wrong.append(f"{name}: not found in {folder}")
            continue
        head = git(root, "rev-parse", "HEAD")
        if head != want["commit"]:
            wrong.append(f"{name}: at {head or 'an unknown commit'}, not {want['commit']}")
        if digest(root / want["package"]) != want["python_sha256"]:
            wrong.append(f"{name}: its program files are not the tested ones")
        elif git(root, "diff", "--quiet", "--no-ext-diff", "--ignore-cr-at-eol", "HEAD") is None:
            wrong.append(f"{name}: a file has been changed since that commit")
    return wrong


def source(folder: Path) -> list[str]:
    return compare(folder, WANTED)


def installed() -> list[str]:
    wrong = []
    for name, want in WANTED.items():
        spec = importlib.util.find_spec(want["package"])
        if spec is None or not spec.submodule_search_locations:
            wrong.append(f"{name}: not installed for {sys.executable}")
        elif digest(Path(list(spec.submodule_search_locations)[0])) != want["python_sha256"]:
            wrong.append(f"{name}: a different version is installed")
    return wrong


def run_tests(root: Path, tests: list[str], must_pass: set[str], leave_out: str | None) -> str | None:
    """Runs one program's shared-month tests. None when every one passed, otherwise what went wrong."""
    with tempfile.TemporaryDirectory() as home:
        # no key, no real log, and no setting left over in this window that could quietly skip a test
        env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY") and k not in ("PYTEST_ADDOPTS", "PYTHONSAFEPATH")}
        results = Path(home) / "results.xml"
        command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={results}",
                   *([f"--deselect=tests/{leave_out}"] if leave_out else []), *(f"tests/{t}.py" for t in tests)]
        try:
            run = subprocess.run(command, cwd=root, env={**env, "CLAUDE_CREDIT_TOOLS_HOME": home}, capture_output=True, text=True,
                                 encoding="utf-8", errors="replace", timeout=600)
        except subprocess.TimeoutExpired:
            return "the joint test took more than 10 minutes"
        last = (run.stdout.strip().splitlines() or ["no output"])[-1]
        print(f"{root.name}: {last}")
        if run.returncode or not results.is_file():
            return f"the joint test did not pass: {last}"
        cases = list(ET.parse(results).iter("testcase"))
        if any(c.find("skipped") is not None for c in cases):
            return f"the joint test was not complete: {last}"
        missing = sorted(must_pass - {c.get("name", "").split("[")[0] for c in cases})
        return f"the joint test did not run {', '.join(missing)}" if missing else None


def race(folder: Path) -> list[str]:
    board = (folder / "status-board").exists()
    if board and (wrong := compare(folder, COMPARED)):
        return wrong
    wrong = []
    for name, want in {**WANTED, **(COMPARED if board else {})}.items():
        tests, must_pass, leave_out = want["race_tests"], set(TOGETHER.get(name, ())), None
        if name in ("shotlist-maker", "sync-pitch-kit"):
            if board:
                must_pass.add(ALL_FOUR)
            else:
                leave_out = f"test_money_files.py::{ALL_FOUR}"
        if problem := run_tests(folder / name, tests, must_pass, leave_out):
            wrong.append(f"{name}: {problem}")
    if not wrong:
        print("Status Board gives the same answers." if board else "Status Board is not in that folder, so it was not compared.")
    return wrong


def main(args) -> int:
    wrong = pins()
    if len(args) == 1 and args[0] == "installed":
        sys.path = [p for p in sys.path if p not in ("", str(Path(__file__).resolve().parent))]
        wrong = wrong or installed()
    elif len(args) == 2 and args[0] in ("source", "race"):
        folder = Path(args[1]).resolve()
        wrong = wrong or source(folder)
        if args[0] == "race" and not wrong:
            wrong = race(folder)
    else:
        print(__doc__)
        return 2
    print(*[f"NOT READY  {w}" for w in wrong] or ["All three match."], sep="\n")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
