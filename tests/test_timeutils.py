"""Synthetic parser regressions. Signed: Vibe Computer Code; no real song or spend."""

from __future__ import annotations

import pytest

from pipeline_bridges.timeutils import parse_lrc, parse_time


def test_parse_time_accepts_seconds_minutes_and_hours():
    assert parse_time(None) is None
    assert parse_time("") is None
    assert parse_time(12.5) == 12.5
    assert parse_time("1:02.5") == 62.5
    assert parse_time("1:02:03.5") == 3723.5


@pytest.mark.parametrize("value", [True, -1, float("nan"), float("inf"), "abc", "1:75", "1:2:3:4", "-1:00"])
def test_parse_time_rejects_invalid_values(value):
    with pytest.raises(ValueError):
        parse_time(value)


def test_parse_lrc_retains_multiple_stamps_and_ignores_metadata():
    rows = parse_lrc(
        "[ar:Synthetic Artist]\n"
        "[00:01.25][00:05.50]Repeated line\n"
        "plain untimed text\n"
        "[01:02:03]Colon fraction\n"
    )
    assert [(row["start"], row["text"], row["source_line"]) for row in rows] == [
        (1.25, "Repeated line", 2),
        (5.5, "Repeated line", 2),
        (62.03, "Colon fraction", 4),
    ]


@pytest.mark.parametrize(
    "text",
    [
        "[00:123.00]Three-digit seconds must not disappear\n",
        "[00:75.00]Seconds above 59 are invalid\n",
        "[00:01.00][00:123.00]Malformed second stamp\n",
        "[00:01.00Missing closing bracket\n",
        "[00:aa.00]Non-numeric seconds\n",
    ],
)
def test_parse_lrc_refuses_malformed_timestamp_lines(text):
    with pytest.raises(ValueError, match="LRC line 1"):
        parse_lrc(text)


def test_parse_lrc_empty_input_has_no_timed_lines():
    assert parse_lrc("") == []
    assert parse_lrc("[ar:Metadata only]\nplain text\n") == []


# Signed: Vibe Computer Code.
