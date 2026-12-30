"""Real-motion plan check (GPT work queue G1-06). Signed: Claude Duet.

A pure, read-only check of a motion plan for one song: which shots truly move, which are stills,
and which planned effects would fake motion. It renders nothing, changes no file, calls nothing
outside this computer, and does not touch offline-music-animator-v2.

Rules it applies (Jason's I2 rule for graphics):
- Never fake motion by stretching, squashing, bending, rippling, wobbling or warping a still,
  and never by whole-frame optical flow or frame interpolation.
- Holds, pans and zooms never count as animation. A camera move on one flat still is a still.
- Separated layers that move at different rates (parallax), animated footage or a rendered
  animation count as true motion. Particles, film grain and light leaks are overlays: the
  picture under them stays a still.
- Blur is allowed only for genuine fast action, confined to the background.
- A protected hold is never animated: no effect of any kind is planned on it.
- Every time is a whole frame on the plan's frame rate; shots run in order with no overlap;
  beat cuts land on a shot boundary inside the song.

Plan format (JSON):
{
  "fps": "24" or "24000/1001",
  "duration_frames": 4800,
  "sources": {"name": {"path": "...", "sha256": "..."}},
  "shots": [{"id": "S1", "kind": "still", "start": 0, "end": 120, "hold": false,
             "source": "name", "layers": [{"name": "bg", "depth": 1.0}, ...],
             "effects": [{"type": "camera_move", ...}, ...]}],
  "beat_cuts": [120, 240]
}
"""
from __future__ import annotations

import hashlib
import math
from fractions import Fraction
from pathlib import Path

FAKE_MOTION = {"warp", "stretch", "squash", "bend", "ripple", "wobble", "morph", "liquify",
               "optical_flow", "frame_interpolation", "whole_frame_warp", "puppet_warp"}
OVERLAYS = {"particles", "film_grain", "light_leak"}
CAMERA = {"camera_move", "pan", "zoom", "push_in", "pull_out", "tilt"}
KNOWN = FAKE_MOTION | OVERLAYS | CAMERA | {"parallax", "lyric_card", "blur", "footage", "animation"}
TRUE_MOTION_KINDS = {"hero_motion", "lip_sync"}
KINDS = {"still", "still_with_moves", "hero_motion", "lip_sync", "title_card"}


def parse_fps(value) -> Fraction:
    try:
        fps = Fraction(str(value))
    except (ValueError, ZeroDivisionError):
        raise ValueError(f"frame rate {value!r} is not a number like 24 or 24000/1001")
    if fps <= 0 or fps > 240:
        raise ValueError(f"frame rate {value!r} is out of range")
    return fps


def _frame(value, label, errors):
    if isinstance(value, bool) or not isinstance(value, int):
        errors.append(f"{label} must be a whole frame number, not {value!r}")
        return None
    if value < 0:
        errors.append(f"{label} is before the start of the song")
        return None
    return value


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _depth(layer):
    """A layer depth must be a real, finite number; NaN would make any two layers look
    'different' and let one flat picture pass as parallax."""
    value = layer.get("depth", 0)
    if isinstance(value, bool):
        return None
    try:
        depth = float(value)
    except (TypeError, ValueError):
        return None
    return round(depth, 6) if math.isfinite(depth) else None


def check_sources(sources: dict) -> list[str]:
    """Read-only: each source must exist and still match the hash recorded for it."""
    errors = []
    if not isinstance(sources or {}, dict):
        return ["the plan's sources must be a list of named entries (a JSON object)"]
    for name, entry in sorted((sources or {}).items()):
        if not isinstance(entry or {}, dict):
            errors.append(f"source {name}: entry must have a path and a sha256")
            continue
        path = Path(str((entry or {}).get("path", "")))
        want = str((entry or {}).get("sha256", "")).lower()
        if not want:
            errors.append(f"source {name}: no recorded hash, so it cannot be checked")
        elif not path.is_file():
            errors.append(f"source {name}: file not found")
        elif _sha256(path) != want:
            errors.append(f"source {name}: the file changed since the plan recorded it")
    return errors


def _classify(shot, label, errors, notes, start=None, end=None):
    kind = shot.get("kind", "still")
    if not isinstance(kind, str) or kind not in KINDS:
        errors.append(f"{label}: unknown shot kind {kind!r}")
        return "rejected"
    effects = shot.get("effects") or []
    if not isinstance(effects, list):
        errors.append(f"{label}: effects must be a list")
        return "rejected"
    types = []
    for i, eff in enumerate(effects):
        if not isinstance(eff, dict):
            errors.append(f"{label}: effect {i + 1} must be an object with a type")
            continue
        t = str(eff.get("type", "")).strip().lower()
        if t not in KNOWN:
            errors.append(f"{label}: effect {i + 1} has unknown type {t!r}")
            continue
        types.append((t, eff))

    if shot.get("hold"):
        if kind in TRUE_MOTION_KINDS:
            errors.append(f"{label}: protected hold must not be animated (kind {kind})")
            return "rejected"
        if types:
            errors.append(f"{label}: protected hold must not be animated "
                          f"(planned: {', '.join(t for t, _ in types)})")
            return "rejected"
        notes.append(f"{label}: protected hold, kept still")
        return "hold"

    bad = False
    layers = shot.get("layers") or []
    if not isinstance(layers, list):
        errors.append(f"{label}: layers must be a list")
        return "rejected"
    for t, eff in types:
        if t in FAKE_MOTION:
            errors.append(f"{label}: '{t}' fakes motion by distorting the picture (I2); "
                          "use real movement, or hold or cut")
            bad = True
        elif t == "blur":
            if not eff.get("fast_action") or eff.get("region") != "background":
                errors.append(f"{label}: blur is allowed only for genuine fast action, "
                              "confined to the background")
                bad = True
        elif t == "parallax":
            depths = [_depth(l) for l in layers if isinstance(l, dict)]
            if any(d is None for d in depths):
                errors.append(f"{label}: every layer depth must be a finite number")
                bad = True
            elif len(layers) < 2 or len(set(depths)) < 2:
                errors.append(f"{label}: parallax needs at least two separated layers at "
                              "different depths; one flat picture cannot have parallax")
                bad = True
        elif t == "lyric_card":
            s, e = eff.get("start"), eff.get("end")
            if not (isinstance(s, int) and isinstance(e, int) and not isinstance(s, bool)
                    and not isinstance(e, bool)
                    and start is not None and end is not None and start <= s < e <= end):
                errors.append(f"{label}: lyric card times must be whole frames inside the shot")
                bad = True
    if bad:
        return "rejected"

    names = {t for t, _ in types}
    moving = (kind in TRUE_MOTION_KINDS or "footage" in names or "animation" in names
              or "parallax" in names)
    if moving:
        notes.append(f"{label}: true motion ({kind}"
                     + (", layered parallax" if "parallax" in names else "") + ")")
        return "true_motion"
    extras = sorted(names & (CAMERA | OVERLAYS | {"lyric_card"}))
    why = "camera moves and overlays do not count as animation" if extras else "no movement planned"
    notes.append(f"{label}: still ({why}"
                 + (f"; has {', '.join(extras)}" if extras else "") + ")")
    return "still"


def check_plan(plan: dict, verify_sources: bool = True) -> dict:
    """Return {"ok", "errors", "notes", "shots": {id: class}, "fps"}. Reads source files only to
    hash them when verify_sources is True; never writes."""
    errors: list[str] = []
    notes: list[str] = []
    if not isinstance(plan, dict):
        return {"ok": False, "errors": ["the plan must be a JSON object"], "notes": [],
                "shots": {}, "fps": None}
    try:
        fps = parse_fps(plan.get("fps"))
    except ValueError as e:
        return {"ok": False, "errors": [str(e)], "notes": [], "shots": {}, "fps": None}
    duration = _frame(plan.get("duration_frames"), "song length", errors)

    shots = plan.get("shots") or []
    if not isinstance(shots, list):
        errors.append("the plan's shots must be a list")
        shots = []
    elif not shots:
        errors.append("the plan has no shots")
    classes: dict[str, str] = {}
    boundaries = {0}
    previous_end = 0
    for n, shot in enumerate(shots):
        if not isinstance(shot, dict):
            errors.append(f"shot {n + 1}: must be an object, not {type(shot).__name__}")
            continue
        sid = str(shot["id"]) if shot.get("id") not in (None, "") else f"shot {n + 1}"
        label = f"shot {sid}"
        if sid in classes:
            errors.append(f"{label}: the same shot id is used twice")
        start = _frame(shot.get("start"), f"{label} start", errors)
        end = _frame(shot.get("end"), f"{label} end", errors)
        if start is not None and end is not None:
            if end <= start:
                errors.append(f"{label}: ends before it starts")
            if start < previous_end:
                errors.append(f"{label}: overlaps the shot before it")
            elif start > previous_end:
                errors.append(f"{label}: leaves a gap of {start - previous_end} frames after the shot before it")
            if duration is not None and end > duration:
                errors.append(f"{label}: runs past the end of the song")
            previous_end = max(previous_end, end)
            boundaries.add(end)
        src = shot.get("source")
        listed = plan.get("sources") or {}
        if src is not None and (not isinstance(listed, dict) or not isinstance(src, str)
                                or src not in listed):
            errors.append(f"{label}: source {src!r} is not listed in the plan's sources")
        classes[sid] = _classify(shot, label, errors, notes, start, end)
    if duration is not None and shots and previous_end < duration:
        errors.append(f"the shots stop {duration - previous_end} frames before the end of the song")

    cuts = plan.get("beat_cuts") or []
    if not isinstance(cuts, list):
        errors.append("beat cuts must be a list of frame numbers")
        cuts = []
    for i, cut in enumerate(cuts):
        f = _frame(cut, f"beat cut {i + 1}", errors)
        if f is None:
            continue
        if duration is not None and f > duration:
            errors.append(f"beat cut {i + 1} at frame {f} is past the end of the song")
        elif f not in boundaries:
            errors.append(f"beat cut {i + 1} at frame {f} does not fall on a shot boundary")

    if verify_sources:
        errors.extend(check_sources(plan.get("sources") or {}))
    return {"ok": not errors, "errors": errors, "notes": notes, "shots": classes,
            "fps": f"{fps.numerator}/{fps.denominator}"}
