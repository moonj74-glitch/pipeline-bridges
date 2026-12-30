"""Time and LRC parsing shared by the bridges. Signed: Vibe Computer Code."""

from __future__ import annotations

import math
import re


def parse_time(value: object) -> float | None:
    """Parse seconds, m:ss, or h:mm:ss without discarding fractional seconds."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError(f"Invalid time: {value!r}")
    if isinstance(value, (int, float)):
        result = float(value)
    else:
        text = str(value).strip()
        try:
            fields = text.split(":")
            if any(not field.strip().isdecimal() for field in fields[:-1]):
                raise ValueError
            parts = [float(part) for part in fields]
        except ValueError as exc:
            raise ValueError(f"Invalid time: {value!r}") from exc
        if not 1 <= len(parts) <= 3 or any(not math.isfinite(part) or part < 0 for part in parts):
            raise ValueError(f"Invalid time: {value!r}")
        if len(parts) > 1 and any(part >= 60 for part in parts[1:]):
            raise ValueError(f"Minutes/seconds fields must be below 60: {value!r}")
        result = 0.0
        for part in parts:
            result = result * 60 + part
    if not math.isfinite(result) or result < 0:
        raise ValueError(f"Invalid time: {value!r}")
    return result


_LRC_LINE = re.compile(r"^\s*((?:\[\d+:\d{1,2}(?:[.:]\d+)?\])+)\s*(.*)$")
_LRC_STAMP = re.compile(r"\[(\d+):(\d{1,2})(?:[.:](\d+))?\]")
_LRC_LIKE = re.compile(r"^\s*\[\d")


def parse_lrc(text: str) -> list[dict]:
    """Parse start-stamped LRC lines, retaining source order and centiseconds.

    Standard LRC has no reliable line-end field. Multiple stamps on one line are
    retained as separate starts; they are NOT reinterpreted as end timestamps.
    """
    lines: list[dict] = []
    for number, raw in enumerate(text.splitlines(), 1):
        match = _LRC_LINE.match(raw)
        if not match:
            if _LRC_LIKE.match(raw):
                raise ValueError(f"LRC line {number}: malformed timestamp; refusing to drop a possible lyric line")
            continue
        if _LRC_LIKE.match(match.group(2)):
            raise ValueError(f"LRC line {number}: malformed additional timestamp; refusing to drop a possible lyric line")
        stamps = _LRC_STAMP.findall(match.group(1))
        for minutes, seconds, fraction in stamps:
            if int(seconds) >= 60:
                raise ValueError(f"LRC line {number}: seconds must be below 60")
            start = int(minutes) * 60 + int(seconds) + (float(f"0.{fraction}") if fraction else 0.0)
            lines.append({"start": start, "text": match.group(2).strip(), "source_line": number})
    return lines
