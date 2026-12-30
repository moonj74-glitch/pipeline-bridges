from pipeline_bridges.motion import check_plan


def test_duplicate_numeric_zero_shot_id():
    plan = {"fps": 24, "duration_frames": 48,
            "shots": [{"id": 0, "start": 0, "end": 24}, {"id": 0, "start": 24, "end": 48}]}
    assert not check_plan(plan)["ok"]
