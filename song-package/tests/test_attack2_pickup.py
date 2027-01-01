import numpy as np

from song_package import beat


def test_two_beat_pickup_hides_wrong_downbeat(monkeypatch):
    # Pickup ticks on 3 and 4. Bell marks every 1 from 3 s; kick accents 3.
    rate = beat.RATE
    sound = np.zeros(42 * rate)
    ticks = np.arange(2, 41, .5)
    t = np.arange(rate // 2) / rate

    def tone(hz):
        return np.sin(2 * np.pi * hz * t)

    for i, b in enumerate(ticks):
        y = .08 * tone(3000) * np.exp(-50 * t)
        if i % 4 == 2:
            y += .12 * tone(1000) * np.exp(-12 * t)
        if b >= 5:
            root = [220, 330, 262, 392][i // 4 % 4]
            y += .13 * sum(tone(root * k) for k in (1, 1.25, 1.5)) * np.exp(-4 * t)
            if i % 4 == 0:
                y += .4 * tone(65) * np.exp(-15 * t)
        a = int(b * rate)
        sound[a:a + len(t)] = y

    monkeypatch.setattr(beat, "hear", lambda _: sound)
    grid, why = beat.find(None, ticks[8::4], 4, 120)
    if why or grid["weak"] or grid["odd"] or grid["agree"] < .7 or grid.get("opens_on", 1) != 1:
        return  # Same allowance for warnings as the revised first-round tests.
    ones = grid["beats"][grid["pos"] == 0]
    truth = ticks[6::4]
    hits = sum(np.min(abs(ones - b)) < .15 for b in truth)
    assert hits >= .9 * len(truth), (hits, len(truth), ones[:4])
