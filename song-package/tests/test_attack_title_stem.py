from song_package.cli import part_of


def test_title_removal_does_not_damage_part_label():
    assert part_of("Rum (Drums).wav", "Rum") == "drums"
