from song_package.cli import part_of


def test_sax_solo_is_not_lead_guitar():
    assert part_of("Sax Solo.wav") != "lead guitar"
