import pytest
from test_paths import _fake_windows_fs, _ROOT_ENTRIES
from pipeline_bridges.paths import approved_path


@pytest.mark.parametrize("name", ["NUL.txt", "con.wav", "LPT1.json", "mix?.wav"])
def test_windows_bad_output_name(name):
    calls = []
    with _fake_windows_fs(dict(_ROOT_ENTRIES), calls):
        with pytest.raises(ValueError):
            approved_path("C:/Users/jason/" + name, exists=False)
    assert not calls
