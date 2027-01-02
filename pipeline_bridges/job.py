"""Per-song job.json schema and revision-checked storage.

Signed: Vibe Computer Code. The job file is intentionally mutable song state;
media and generated outputs remain exclusive-create. No credentials belong here.
"""

from __future__ import annotations

import copy
import json
import math
import os
import re
import stat
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from . import MANIFEST_TYPE, SCHEMA_VERSION, SIGNED_BY
from .paths import IMAGE_EXTS, approved_path, path_entry, sha256
from .timeutils import parse_time

DEFAULT_TOOL_PATHS = {
    "shotlist_maker": r"C:\Users\jason\api-programs\shotlist-maker",
    "lyric_timer": r"C:\Users\jason\api-programs\lyric-timer",
    "draft_stills": r"C:\Users\jason\api-programs\draft-stills",
    "offline_music_animator": r"C:\Users\jason\api-programs\offline-music-animator-v2",
    "lip_sync_studio": r"C:\Users\jason\CodeTests\lip-sync-studio",
}
INPUT_KEYS = ("audio", "vocal_stem", "lyrics", "lrc", "shotlist", "stills_manifest", "reference_dir", "lipsync_result")
OUTPUT_KEYS = (
    "shotlist", "shotlist_dir", "lrc", "lrc_report", "stills_dir", "animation_timeline",
    "lipsync_dir", "lipsync_queue", "lipsync_result", "animator_manifest", "render", "qc_result",
)
SHOT_SETTINGS = ("character", "face_reference", "mouth", "mouths_folder", "lip_sync_route")  # what Jason set for a shot
SHOT_RESULTS = ("status", "still_file", "clips")  # what was made for it
SHOT_CONTENT = (
    "kind", "framing", "description", "lyric_line", "image_prompt", "end_frame_prompt", "motion_prompt",
    "start_seconds", "end_seconds",
)
_SECRET_KEYS = {
    "apikey", "authorization", "auth", "secret", "password", "token",
    "accesstoken", "backgroundanthropicapikey", "backgroundopenaiapikey",
    "xapikey",
}
_SECRET_PATTERNS = (
    re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}"),
    re.compile(r"\bsk-proj-[A-Za-z0-9_-]{16,}"),
    re.compile(r"\bsk-[A-Za-z0-9]{20,}"),
    re.compile(r"\bAKIA[A-Z0-9]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bAIza[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._~-]{16,}", re.IGNORECASE),
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def assert_no_secrets(value: object) -> None:
    """Refuse credential-like keys and common secret value patterns."""
    if isinstance(value, dict):
        for key, item in value.items():
            normalized = re.sub(r"[-_\s]", "", str(key).lower())
            if normalized in _SECRET_KEYS or normalized.endswith("apikey"):
                raise ValueError(f"Credential-like field is not allowed in job.json: {key}")
            assert_no_secrets(item)
    elif isinstance(value, list):
        for item in value:
            assert_no_secrets(item)
    elif isinstance(value, str):
        if any(pattern.search(value) for pattern in _SECRET_PATTERNS):
            raise ValueError("Credential-like value is not allowed in job.json")


def validate_job(data: object) -> dict:
    if not isinstance(data, dict):
        raise ValueError("job.json must contain an object")
    if data.get("manifest_type") != MANIFEST_TYPE or data.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"Not an {MANIFEST_TYPE} v{SCHEMA_VERSION} manifest; refusing a different job.json")
    if data.get("signed_by") != SIGNED_BY:
        raise ValueError(f"job.json must be signed by {SIGNED_BY}")
    if not isinstance(data.get("revision"), int) or isinstance(data.get("revision"), bool) or data["revision"] < 1:
        raise ValueError("job.json revision must be a positive integer")
    if not str(data.get("song_title", "")).strip():
        raise ValueError("job.json needs a song_title")
    song_folder = data.get("song_folder")
    if not isinstance(song_folder, str) or not song_folder.strip():
        raise ValueError("job.json.song_folder must be a non-empty absolute path string")
    try:
        approved_path(song_folder, exists=True, folder=True)
    except (ValueError, OSError) as exc:
        raise ValueError(f"job.json.song_folder is not an approved existing folder: {exc}") from exc
    for key in ("created_at", "updated_at"):
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"job.json.{key} must be an ISO-8601 timestamp")
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"job.json.{key} must be an ISO-8601 timestamp") from exc
        if parsed.tzinfo is None:
            raise ValueError(f"job.json.{key} must include a timezone")
    for key in ("inputs", "outputs", "characters", "tools", "tool_paths", "runtimes", "timing"):
        if not isinstance(data.get(key), dict):
            raise ValueError(f"job.json.{key} must be an object")
    for key, entry in data["inputs"].items():
        if entry is None:
            continue
        if not isinstance(entry, dict) or not str(entry.get("path", "")).strip():
            raise ValueError(f"job.json.inputs.{key} must be null or an object with a path")
        digest = entry.get("sha256")
        if key != "reference_dir" and digest is not None and not re.fullmatch(r"[0-9a-f]{64}", str(digest)):
            raise ValueError(f"job.json.inputs.{key}.sha256 must be a lowercase SHA-256")
    for key, entry in data["outputs"].items():
        if entry is None:
            continue
        if isinstance(entry, str):
            if not entry.strip():
                raise ValueError(f"job.json.outputs.{key} must not be empty")
            continue
        if not isinstance(entry, dict) or not str(entry.get("path", "")).strip():
            raise ValueError(f"job.json.outputs.{key} must be null, a path string, or an object with a path")
        digest = entry.get("sha256")
        if digest is not None and not re.fullmatch(r"[0-9a-f]{64}", str(digest)):
            raise ValueError(f"job.json.outputs.{key}.sha256 must be a lowercase SHA-256")
    for key in ("duration_seconds", "last_line_end_seconds"):
        value = data["timing"].get(key)
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or value <= 0
        ):
            raise ValueError(f"job.json.timing.{key} must be null or a positive finite number")
    if not isinstance(data["timing"].get("reviewed", False), bool):
        raise ValueError("job.json.timing.reviewed must be boolean")
    reviewed_hash = data["timing"].get("reviewed_lrc_sha256")
    if reviewed_hash is not None and (
        not isinstance(reviewed_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", reviewed_hash)
    ):
        raise ValueError("job.json.timing.reviewed_lrc_sha256 must be null or a lowercase SHA-256")
    for key in ("shots", "history"):
        if not isinstance(data.get(key), list):
            raise ValueError(f"job.json.{key} must be an array")
    numbers: list[int] = []
    for shot in data["shots"]:
        if not isinstance(shot, dict) or not isinstance(shot.get("shot"), int) or isinstance(shot.get("shot"), bool):
            raise ValueError("Every shot needs an integer shot number")
        if not str(shot.get("kind", "")).strip() or not str(shot.get("status", "")).strip():
            raise ValueError(f"Shot {shot.get('shot')} needs kind and status")
        numbers.append(shot["shot"])
    if len(numbers) != len(set(numbers)):
        raise ValueError("Shot numbers must be unique in job.json")
    for key in DEFAULT_TOOL_PATHS:
        if not str(data["tool_paths"].get(key, "")).strip():
            raise ValueError(f"job.json.tool_paths.{key} is required")
    for key in ("python", "node", "ffmpeg", "ffprobe"):
        value = data["runtimes"].get(key)
        if value is not None and not str(value).strip():
            raise ValueError(f"job.json.runtimes.{key} must be null or a non-empty string")
    assert_no_secrets(data)
    return data


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {path}: line {exc.lineno}, column {exc.colno}: {exc.msg}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object: {path}")
    return value


def _atomic_write(path: Path, data: dict) -> None:
    descriptor, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    temp = Path(temp_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def _exclusive_atomic_write(path: Path, data: dict) -> None:
    """Publish a complete new file with an atomic hard link; never replace."""
    descriptor, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    temp = Path(temp_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temp, path)
        except FileExistsError as exc:
            raise ValueError(f"Output already exists; refusing to overwrite: {path}") from exc
    finally:
        if temp.exists():
            temp.unlink()


@contextmanager
def _job_lock(path: Path, lock_suffix: str = ".lock"):
    lock_path = path.with_name(path.name + lock_suffix)
    if lock_path.is_symlink() or (lock_path.exists() and not lock_path.is_file()):
        raise ValueError(f"Job lock is not a regular file: {lock_path}")
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(lock_path, flags, 0o600)
    except OSError as exc:
        raise ValueError(f"Could not open a safe regular job lock: {lock_path}: {exc}") from exc
    acquired = False
    try:
        opened = os.fstat(descriptor)
        try:
            linked = lock_path.lstat()
        except OSError as exc:
            raise ValueError(f"Job lock disappeared during open: {lock_path}") from exc
        if (
            lock_path.is_symlink()
            or not stat.S_ISREG(opened.st_mode)
            or not stat.S_ISREG(linked.st_mode)
            or (opened.st_dev, opened.st_ino) != (linked.st_dev, linked.st_ino)
        ):
            raise ValueError(f"Job lock is not the same regular file that was opened: {lock_path}")
        if opened.st_size == 0:
            os.write(descriptor, b"0")
        os.lseek(descriptor, 0, os.SEEK_SET)
        if os.name == "nt":
            import msvcrt
            try:
                msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
                acquired = True
            except OSError as exc:
                raise ValueError("Another process is using this job; wait for it to finish.") from exc
        else:  # pragma: no cover - Jason's target is Windows
            import fcntl
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
            except OSError as exc:
                raise ValueError("Another process is using this job; wait for it to finish.") from exc
        yield
    finally:
        if acquired:
            os.lseek(descriptor, 0, os.SEEK_SET)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
            else:  # pragma: no cover
                import fcntl
                fcntl.flock(descriptor, fcntl.LOCK_UN)
        os.close(descriptor)


def merge_shotlist(data: dict, imported: dict) -> list[int]:
    """Merge normalized shots while preserving per-shot job metadata. Returns the shots whose earlier results no longer count.

    A number alone does not make it the same shot. Settings stay with the same kind of shot with the same words or
    picture; what was made for a shot stays only while nothing about the shot has changed.
    """
    old = {shot["shot"]: shot for shot in data.get("shots", [])}
    shots = copy.deepcopy(imported["shots"])
    changed = []
    for shot in shots:
        previous = old.get(shot["shot"], {})
        same = {key for key in SHOT_CONTENT if previous.get(key) == shot[key]}
        keep = []
        if "kind" in same and ("description" in same or "lyric_line" in same and shot["lyric_line"]):
            keep += SHOT_SETTINGS
        if len(same) == len(SHOT_CONTENT):
            keep += SHOT_RESULTS
        elif previous.get("still_file") or previous.get("clips") or previous.get("status", "planned") != "planned":
            changed.append(shot["shot"])
        for key in keep:
            if previous.get(key) not in (None, "", []):
                shot[key] = copy.deepcopy(previous[key])
    data["shots"] = shots
    data["inputs"]["shotlist"] = imported["entry"]
    if imported.get("song_title"):
        data["song_title"] = imported["song_title"]
    if imported.get("duration_seconds") is not None and data["timing"].get("duration_seconds") is None:
        data["timing"]["duration_seconds"] = imported["duration_seconds"]
        data["timing"].update({
            "reviewed": False, "reviewed_by": None, "reviewed_at": None,
            "review_note": None, "reviewed_lrc_sha256": None,
        })
    return changed


def _check_same_song(data: dict, imported: dict) -> None:
    """A list with another title is taken only when its words are this song's words."""
    def plain(text: object) -> str:
        return re.sub(r"[\W_]+", "", str(text).casefold()) or str(text)

    title = imported.get("song_title")
    if not title or plain(title) == plain(data["song_title"]):
        return
    sections = imported["data"]["sections"]
    sung = " ".join([str(s.get("lyrics") or "") for s in sections] + [s["lyric_line"] for s in imported["shots"]])
    sung = set(re.findall(r"[^\W_]+", sung.casefold()))
    try:
        raw = approved_path(data["inputs"]["lyrics"]["path"], exists=True).read_bytes()
        ours = set(re.findall(r"[^\W_]+", raw.decode("utf-8-sig", errors="ignore").casefold()))
    except (KeyError, TypeError, ValueError, OSError):
        ours = set()
    if not sung or len(sung & ours) < 0.6 * len(sung):
        raise ValueError(
            f"This shot list is for {title!r} and this job is for {data['song_title']!r}, and the words do not match. "
            "Nothing was changed. Use the list of this song, or start a new job for the other one."
        )


class JobStore:
    """Load and atomically update one signed per-song manifest."""

    def __init__(self, path: str | os.PathLike[str]):
        self.raw_path = Path(path)

    @property
    def path(self) -> Path:
        return approved_path(self.raw_path, exists=True)

    def create(self, data: dict) -> dict:
        path = approved_path(self.raw_path, exists=False)
        data = copy.deepcopy(data)
        data.setdefault("signed_by", SIGNED_BY)
        data["revision"] = 1
        data.setdefault("created_at", utc_now())
        data["updated_at"] = data["created_at"]
        data.setdefault("history", [])
        data["history"].append({
            "at": data["created_at"], "by": SIGNED_BY, "tool": "job",
            "action": "created", "revision": 1, "details": {},
        })
        validate_job(data)
        _exclusive_atomic_write(path, data)
        return data

    def load(self) -> dict:
        return validate_job(_read_json(self.path))

    @contextmanager
    def execution_lock(self):
        """Serialize tool execution separately from short manifest-write locks."""
        path = self.path
        with _job_lock(path, ".run.lock"):
            yield

    def update(
        self,
        tool: str,
        action: str,
        mutate: Callable[[dict], None],
        *,
        details: dict | None = None,
        expected_revision: int | None = None,
        allow_running: bool = False,
    ) -> dict:
        path = self.path
        with _job_lock(path):
            current = validate_job(_read_json(path))
            running = [
                name for name, state in current.get("tools", {}).items()
                if isinstance(state, dict) and state.get("status") == "running"
            ]
            if running and not allow_running:
                raise ValueError(
                    f"Tool run is marked running ({', '.join(running)}); manual edits are refused until recovery"
                )
            if expected_revision is not None and current["revision"] != expected_revision:
                raise ValueError(
                    f"Job revision changed: expected {expected_revision}, found {current['revision']}; nothing written"
                )
            data = copy.deepcopy(current)
            mutate(data)
            if data["history"] != current["history"]:
                raise ValueError("job.json history is append-only; existing entries cannot be changed")
            data["revision"] = current["revision"] + 1
            data["updated_at"] = utc_now()
            data.setdefault("history", []).append({
                "at": data["updated_at"], "by": SIGNED_BY, "tool": tool,
                "action": action, "revision": data["revision"], "details": details or {},
            })
            validate_job(data)
            _atomic_write(path, data)
            return data

    def record(
        self,
        tool: str,
        action: str,
        status: str,
        details: dict | None = None,
        *,
        allow_running: bool = False,
    ) -> dict:
        if not tool.strip() or not action.strip() or not status.strip():
            raise ValueError("tool, action, and status are required")

        def mutate(data: dict) -> None:
            data.setdefault("tools", {})[tool] = {
                "status": status, "action": action,
                "updated_at": utc_now(), "details": details or {},
            }

        return self.update(
            tool, action, mutate,
            details={"status": status, **(details or {})}, allow_running=allow_running,
        )

    def set_output(
        self,
        key: str,
        raw_path: str | os.PathLike[str],
        *,
        exists: bool = False,
        folder: bool | None = None,
    ) -> dict:
        if key not in OUTPUT_KEYS:
            raise ValueError(f"Unknown output key {key!r}; expected one of {', '.join(OUTPUT_KEYS)}")
        is_folder = key.endswith("_dir") if folder is None else folder
        path = approved_path(raw_path, exists=exists, folder=is_folder)

        def mutate(data: dict) -> None:
            data.setdefault("outputs", {})[key] = str(path)

        return self.update("job", "set-output", mutate, details={"key": key, "path": str(path), "exists": exists})

    def set_lipsync_dir(self, raw_path: str | os.PathLike[str]) -> dict:
        root, queue, result = lipsync_output_paths(raw_path)

        def mutate(data: dict) -> None:
            data.setdefault("outputs", {}).update({
                "lipsync_dir": str(root), "lipsync_queue": str(queue),
                "lipsync_result": str(result),
            })

        return self.update("job", "set-lipsync-dir", mutate, details={
            "lipsync_dir": str(root), "lipsync_queue": str(queue), "lipsync_result": str(result),
        })

    def import_shotlist(self, raw_path: str | os.PathLike[str]) -> dict:
        imported = read_shotlist(raw_path)
        details = {"shotlist": imported["entry"]["path"], "shots": len(imported["shots"])}

        def mutate(data: dict) -> None:
            _check_same_song(data, imported)
            changed = merge_shotlist(data, imported)
            if changed:
                details["changed_shots_whose_earlier_results_no_longer_count"] = changed

        return self.update("shotlist-maker", "import-shotlist", mutate, details=details)

    def set_input(self, key: str, raw_path: str | os.PathLike[str]) -> dict:
        """Name the song's lyrics or sound again, after they were changed on purpose. The timing needs a new review."""
        if key not in ("audio", "vocal_stem", "lyrics"):
            raise ValueError("Only audio, vocal_stem and lyrics can be set this way")
        entry = path_entry(raw_path)

        def mutate(data: dict) -> None:
            data["inputs"][key] = entry
            data["timing"].update({
                "reviewed": False, "reviewed_by": None, "reviewed_at": None,
                "review_note": None, "reviewed_lrc_sha256": None,
            })

        return self.update("job", "set-input", mutate, details={"key": key, "path": entry["path"]})

    def set_face(self, number: int, raw_path: str | os.PathLike[str], character: str | None = None) -> dict:
        path = approved_path(raw_path, exists=True)
        if path.suffix.lower() not in IMAGE_EXTS:
            raise ValueError(f"Face reference must be PNG/JPEG/WebP: {path}")

        def mutate(data: dict) -> None:
            shot = get_shot(data, number)
            if character:
                shot["character"] = character
                data.setdefault("characters", {}).setdefault(character, {})["face_reference"] = str(path)
                shot["face_reference"] = None  # the shot's own setting would win over this one
            else:
                shot["face_reference"] = str(path)

        return self.update("job", "set-face-reference", mutate, details={"shot": number, "path": str(path)})

    def set_mouth(
        self,
        number: int,
        x: float,
        y: float,
        mouths_folder: str | os.PathLike[str],
        character: str | None = None,
        scale: float = 1.0,
        anchor: str = "center",
    ) -> dict:
        folder = approved_path(mouths_folder, exists=True, folder=True)
        if not all(math.isfinite(value) and value >= 0 for value in (x, y)):
            raise ValueError("Mouth x/y must be finite, non-negative pixel coordinates")
        if not math.isfinite(scale) or scale <= 0:
            raise ValueError("Mouth scale must be positive")
        if anchor not in ("center", "top-left"):
            raise ValueError("Mouth anchor must be center or top-left")
        mouth = {"x": float(x), "y": float(y), "scale": float(scale), "anchor": anchor}

        def mutate(data: dict) -> None:
            shot = get_shot(data, number)
            if character:
                shot["character"] = character
                target = data.setdefault("characters", {}).setdefault(character, {})
                target["mouth"] = mouth
                target["mouths_folder"] = str(folder)
                shot["mouth"] = shot["mouths_folder"] = None  # the shot's own settings would win over these
            else:
                shot["mouth"] = mouth
                shot["mouths_folder"] = str(folder)

        return self.update("job", "set-mouth", mutate, details={"shot": number, "mouth": mouth})

    def set_timing(
        self,
        *,
        duration_seconds: float | None = None,
        last_line_end_seconds: float | None = None,
        jason_review_note: str | None = None,
    ) -> dict:
        if jason_review_note is not None and not jason_review_note.strip():
            raise ValueError("The timing review note cannot be blank")
        if duration_seconds is None and last_line_end_seconds is None and not jason_review_note:
            raise ValueError("Give a timing value or Jason's review note")
        for name, value in (("duration", duration_seconds), ("last line end", last_line_end_seconds)):
            if value is not None and (not math.isfinite(value) or value <= 0):
                raise ValueError(f"{name} must be a positive finite number")

        def mutate(data: dict) -> None:
            if duration_seconds is not None:
                data["timing"]["duration_seconds"] = float(duration_seconds)
            if last_line_end_seconds is not None:
                data["timing"]["last_line_end_seconds"] = float(last_line_end_seconds)
            if jason_review_note:
                entry = data.get("inputs", {}).get("lrc")
                if not isinstance(entry, dict) or not entry.get("path"):
                    raise ValueError("Jason's timing review requires a current inputs.lrc file")
                reviewed_hash = sha256(approved_path(entry["path"], exists=True))
                if entry.get("sha256") != reviewed_hash:  # corrected by hand: lyric-timer's report was about the old lines
                    entry.update(sha256=reviewed_hash, report=None, doubtful_lines=[])
                data["timing"]["reviewed"] = True
                data["timing"]["reviewed_by"] = "Jason Moon"
                data["timing"]["review_note"] = jason_review_note
                data["timing"]["reviewed_at"] = utc_now()
                data["timing"]["reviewed_lrc_sha256"] = reviewed_hash
            elif duration_seconds is not None or last_line_end_seconds is not None:
                # Changing any timing boundary invalidates the earlier review.
                data["timing"].update({
                    "reviewed": False, "reviewed_by": None, "reviewed_at": None,
                    "review_note": None, "reviewed_lrc_sha256": None,
                })

        return self.update("job", "set-timing", mutate)


def get_shot(data: dict, number: int) -> dict:
    matches = [shot for shot in data.get("shots", []) if shot.get("shot") == number]
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one shot {number}; found {len(matches)}")
    return matches[0]


def shot_face_reference(data: dict, shot: dict) -> str | None:
    direct = shot.get("face_reference")
    if direct:
        return str(direct)
    character = shot.get("character")
    if character:
        value = data.get("characters", {}).get(str(character), {}).get("face_reference")
        return str(value) if value else None
    return None


def shot_mouth(data: dict, shot: dict) -> dict | None:
    if shot.get("mouth"):
        return shot["mouth"]
    character = shot.get("character")
    if character:
        return data.get("characters", {}).get(str(character), {}).get("mouth")
    return None


def shot_mouths_folder(data: dict, shot: dict) -> str | None:
    if shot.get("mouths_folder"):
        return str(shot["mouths_folder"])
    character = shot.get("character")
    if character:
        value = data.get("characters", {}).get(str(character), {}).get("mouths_folder")
        return str(value) if value else None
    return None


def read_shotlist(raw_path: str | os.PathLike[str]) -> dict:
    path = approved_path(raw_path, exists=True)
    before = sha256(path)
    payload = _read_json(path)
    entry = path_entry(path)
    if entry["sha256"] != before:
        raise ValueError(f"The shot list changed while it was being read; try again: {path}")
    data = payload.get("shot_list", payload)
    if not isinstance(data, dict) or not isinstance(data.get("sections"), list):
        raise ValueError(f"Not a Shot List Maker JSON (no sections): {path}")
    shots: list[dict] = []
    for section in data["sections"]:
        if not isinstance(section, dict) or not isinstance(section.get("shots", []), list):
            raise ValueError(f"Invalid section in {path}")
        for raw in section.get("shots", []):
            if not isinstance(raw, dict):
                raise ValueError(f"Invalid shot in {path}")
            try:
                number = int(raw.get("shot"))
                if isinstance(raw["shot"], bool) or isinstance(raw["shot"], float) and number != raw["shot"]:
                    raise ValueError("not a whole number")
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f"Invalid shot number: {raw.get('shot')!r}") from exc
            start = parse_time(raw.get("start"))
            end = parse_time(raw.get("end"))
            if start is None or end is None or end <= start:
                raise ValueError(f"Shot {number} needs start/end with end later than start")
            def text(key: str, default: str = "") -> str:
                value = raw.get(key)
                return default if value is None else str(value)

            shot = {
                "shot": number,
                "section": str(section.get("section") or ""),
                "start": text("start"),
                "end": text("end"),
                "start_seconds": start,
                "end_seconds": end,
                "kind": text("kind", "still"),
                "framing": text("framing"),
                "description": text("description"),
                "lyric_line": text("lyric_line"),
                "image_prompt": text("image_prompt"),
                "end_frame_prompt": text("end_frame_prompt"),
                "motion_prompt": text("motion_prompt"),
                "notes": text("notes"),
                "character": raw.get("character"),
                "face_reference": raw.get("face_reference"),
                "mouth": raw.get("mouth"),
                "mouths_folder": raw.get("mouths_folder"),
                "status": text("status", "planned"),
                "still_file": raw.get("still_file"),
                "clips": raw.get("clips") or [],
                "lip_sync_route": raw.get("lip_sync_route"),
            }
            shots.append(shot)
    meta = payload.get("meta", {}) if isinstance(payload.get("meta"), dict) else {}
    title = data.get("song_title") or meta.get("title")
    duration = None
    duration_text = meta.get("duration_text")
    if duration_text and duration_text != "estimated (no audio given)":
        try:
            duration = parse_time(duration_text)
        except ValueError:
            duration = None
    return {
        "entry": entry, "shots": shots,
        "song_title": str(title) if title else None, "duration_seconds": duration,
        "data": data, "payload": payload,
    }


def lipsync_output_paths(raw_path: str | os.PathLike[str]) -> tuple[Path, Path, Path]:
    """Approve a new cutter root and derive its contained queue/result paths."""
    root = approved_path(raw_path, exists=False, folder=True)
    return root, root / "queue.json", root / "result-manifest.json"


def create_job(
    *,
    job_path: str | os.PathLike[str],
    song_folder: str | os.PathLike[str],
    song_title: str | None,
    audio: str | os.PathLike[str],
    lyrics: str | os.PathLike[str],
    vocal_stem: str | os.PathLike[str] | None = None,
    shotlist: str | os.PathLike[str] | None = None,
    lrc: str | os.PathLike[str] | None = None,
    reference_dir: str | os.PathLike[str] | None = None,
    duration_seconds: float | None = None,
    stills_dir: str | os.PathLike[str] | None = None,
    lipsync_dir: str | os.PathLike[str] | None = None,
    tool_paths: dict | None = None,
) -> dict:
    folder = approved_path(song_folder, exists=True, folder=True)
    path = approved_path(job_path, exists=False)
    if not path.is_relative_to(folder) or path == folder:
        raise ValueError("job.json must be a new file inside the song folder")
    imported = read_shotlist(shotlist) if shotlist else None
    title = song_title or (imported or {}).get("song_title") or Path(audio).stem
    if duration_seconds is None and imported:
        duration_seconds = imported.get("duration_seconds")
    if duration_seconds is not None and (not math.isfinite(duration_seconds) or duration_seconds <= 0):
        raise ValueError("duration_seconds must be positive and finite")
    inputs = {key: None for key in INPUT_KEYS}
    inputs["audio"] = path_entry(audio)
    inputs["lyrics"] = path_entry(lyrics)
    if vocal_stem:
        inputs["vocal_stem"] = path_entry(vocal_stem)
    if shotlist:
        inputs["shotlist"] = imported["entry"]
    if lrc:
        inputs["lrc"] = {**path_entry(lrc), "report": None, "doubtful_lines": []}
    if reference_dir:
        inputs["reference_dir"] = path_entry(reference_dir, folder=True)
    outputs = {key: None for key in OUTPUT_KEYS}
    if stills_dir:
        outputs["stills_dir"] = str(approved_path(stills_dir, exists=False, folder=True))
    if lipsync_dir:
        root, queue, result = lipsync_output_paths(lipsync_dir)
        outputs["lipsync_dir"] = str(root)
        outputs["lipsync_queue"] = str(queue)
        outputs["lipsync_result"] = str(result)
    data = {
        "manifest_type": MANIFEST_TYPE,
        "schema_version": SCHEMA_VERSION,
        "revision": 1,
        "song_title": str(title),
        "song_folder": str(folder),
        "signed_by": SIGNED_BY,
        "created_at": utc_now(),
        "updated_at": utc_now(),
        "inputs": inputs,
        "timing": {
            "duration_seconds": duration_seconds,
            "last_line_end_seconds": None,
            "reviewed": False,
            "reviewed_by": None,
            "reviewed_at": None,
            "review_note": None,
            "reviewed_lrc_sha256": None,
        },
        "outputs": outputs,
        "shots": copy.deepcopy(imported["shots"]) if imported else [],
        "characters": {},
        "tool_paths": {**DEFAULT_TOOL_PATHS, **(tool_paths or {})},
        "runtimes": {"python": None, "node": "node", "ffmpeg": "ffmpeg", "ffprobe": "ffprobe"},
        "tools": {},
        "history": [],
    }
    return JobStore(path).create(data)
