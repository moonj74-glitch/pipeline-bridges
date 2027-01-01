from song_package.words import sheet


def test_changed_spanish_word_is_not_a_repeat():
    parts = sheet(["[Chorus]", "Mi papa", "[Chorus]", "Mi papá"])
    assert parts[1]["lines"] == [[[3], "Mi papá"]]
