"""Are all three programs that share one monthly spending limit the exact tested versions? Reads only. Never opens the real
usage log, calls no service and installs nothing.

  python check.py source FOLDER    FOLDER holds shotlist-maker, sync-pitch-kit and draft-stills; compares each with versions.json
  python check.py race FOLDER      the same, then runs the three together on a made-up log (needs pytest)
  python check.py installed        compares the copies this Python would really run; use it straight after installing

Ends with 0 only when all three match. Two out of three is a failure: an older copy ignores the shared limit.
"""
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

WANTED = json.loads(Path(__file__).with_name("versions.json").read_text(encoding="utf-8"))["programs"]


def digest(package: Path) -> str:
    """One fingerprint for a package's Python files. Windows line endings don't change it."""
    whole = hashlib.sha256()
    for f in sorted(package.rglob("*.py"), key=lambda p: p.relative_to(package).as_posix()):
        whole.update(f.relative_to(package).as_posix().encode() + b"\0" + f.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return whole.hexdigest()


def source(folder: Path) -> list[str]:
    wrong = []
    for name, want in WANTED.items():
        root = folder / name
        if not (root / want["package"]).is_dir():
            wrong.append(f"{name}: not found in {folder}")
            continue
        head = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        if head != want["commit"]:
            wrong.append(f"{name}: at {head or 'an unknown commit'}, not {want['commit']}")
        if digest(root / want["package"]) != want["python_sha256"]:
            wrong.append(f"{name}: its program files are not the tested ones")
    return wrong


def installed() -> list[str]:
    wrong = []
    for name, want in WANTED.items():
        spec = importlib.util.find_spec(want["package"])
        if spec is None or not spec.submodule_search_locations:
            wrong.append(f"{name}: not installed for {sys.executable}")
        elif digest(Path(list(spec.submodule_search_locations)[0])) != want["python_sha256"]:
            wrong.append(f"{name}: a different version is installed")
    return wrong


def race(folder: Path) -> list[str]:
    wrong = []
    for name, tests in (("draft-stills", "tests/test_shared_month.py"), ("shotlist-maker", "tests/test_ledger_refusal.py"),
                        ("sync-pitch-kit", "tests/test_ledger_refusal.py")):
        with tempfile.TemporaryDirectory() as home:
            env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
            run = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", tests], cwd=folder / name,
                                 env={**env, "CLAUDE_CREDIT_TOOLS_HOME": home}, capture_output=True, text=True, timeout=300)
        last = (run.stdout.strip().splitlines() or ["no output"])[-1]
        print(f"{name}: {last}")
        if run.returncode or "skipped" in last:
            wrong.append(f"{name}: the joint test did not pass: {last}")
    return wrong


def main(args) -> int:
    if len(args) == 1 and args[0] == "installed":
        sys.path = [p for p in sys.path if p not in ("", str(Path(__file__).resolve().parent))]
        wrong = installed()
    elif len(args) == 2 and args[0] in ("source", "race"):
        folder = Path(args[1]).resolve()
        wrong = source(folder)
        if args[0] == "race" and not wrong:
            wrong = race(folder)
    else:
        print(__doc__)
        return 2
    print(*[f"NOT READY  {w}" for w in wrong] or ["All three match."], sep="\n")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
