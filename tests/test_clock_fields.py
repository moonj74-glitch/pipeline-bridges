import pytest
from pipeline_bridges.timeutils import parse_time


def test_fraction_belongs_only_on_seconds():
    with pytest.raises(ValueError):
        parse_time("1.5:30")
    assert parse_time("1:30.5") == 90.5
