from song_package.words import sheet


def test_identical_outro_keeps_its_heading():
    parts = sheet(["[Chorus]", "Tin rain", "[Outro]", "Tin rain"])
    assert parts[1]["mark"] == "(Outro)"
