"""Cross-tool synthetic 4(d) smoke. Signed: Vibe Computer Code; no real song/render/API."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

SCRATCH = Path(r"C:\Users\jason\.vibe\scratch\5af1f46e-4ca5-46ea-bee8-a9aebd026693")
LSS = Path(r"C:\Users\jason\CodeTests\lip-sync-studio")
QUEUE = Path(sys.argv[1]).resolve()
REPORT = SCRATCH / "lipsync-cross-tool-dry-run-2026-12-18.json"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(root: Path) -> dict:
    rows = {}
    for path in sorted(root.rglob("*")):
        key = path.relative_to(root).as_posix()
        rows[key] = {"kind": "file", "sha256": sha(path)} if path.is_file() else {"kind": "dir"}
    return rows


def main() -> None:
    root = QUEUE.parent
    before = snapshot(root)
    command = [sys.executable, "-m", "lipsync.queue", str(QUEUE), "--dry-run"]
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    proc = subprocess.run(command, cwd=LSS, capture_output=True, text=True, timeout=120, env=env)
    after = snapshot(root)
    try:
        payload, end = json.JSONDecoder().raw_decode(proc.stdout)
        assert not proc.stdout[end:].strip(), "extra stdout after JSON"
    except Exception as exc:
        raise AssertionError(f"queue stdout was not exactly one JSON object: {exc}; stderr={proc.stderr}") from exc
    assert proc.returncode == 0, (proc.returncode, payload, proc.stderr)
    assert payload["schema"] == "aaa-lipsync-result-v1"
    assert payload["signed_by"] == "Vibe Computer Code"
    assert payload["mode"] == "dry-run" and payload["renders"] == 0
    assert payload["ok"] is True and payload["valid"] is True
    assert payload["local_only"] is True and payload["api_calls"] == 0
    assert len(payload["entries"]) == 3
    assert all(entry["valid"] is True and entry["files_verified"] == 14 for entry in payload["entries"])
    assert payload["runtime_ready"] is False
    missing = " ".join(payload["missing_prerequisites"])
    assert "Pillow" in missing and "Rhubarb" in missing
    assert before == after, "native dry-run changed the cutter tree"
    assert not (root / "result-manifest.json").exists()
    assert not list(root.glob("*/work")) and not list(root.glob("*/output"))
    report = {
        "signed_by": "Vibe Computer Code",
        "date": "2026-12-18",
        "scope": "SYNTHETIC ONLY; cutter output consumed by native LSS dry-run; no real song/render/API/spend",
        "queue": str(QUEUE),
        "queue_sha256": sha(QUEUE),
        "command": command,
        "python": sys.version,
        "returncode": proc.returncode,
        "mode": payload["mode"],
        "valid": payload["valid"],
        "entries_valid": len(payload["entries"]),
        "files_verified_per_entry": [entry["files_verified"] for entry in payload["entries"]],
        "runtime_ready": payload["runtime_ready"],
        "missing_prerequisites": payload["missing_prerequisites"],
        "tree_byte_and_directory_snapshot_unchanged": before == after,
        "tree_snapshot_scope": "cutter queue root only; LSS repo bytecode disabled with PYTHONDONTWRITEBYTECODE=1",
        "tool_repo_bytecode_disabled": True,
        "result_manifest_created": False,
        "real_render": "DO NOT KNOW / NOT RUN",
        "frame_duration_note": payload.get("note"),
    }
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
