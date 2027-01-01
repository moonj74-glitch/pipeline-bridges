from song_package.words import sheet


def test_parenthetical_sung_response_is_not_a_heading():
    parts = sheet(["Call the clouds", "(we never end)"])
    assert [s for p in parts for _, s in p["lines"]] == ["Call the clouds", "(we never end)"]
