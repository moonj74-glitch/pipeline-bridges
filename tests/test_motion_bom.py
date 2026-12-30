from pipeline_bridges.cli import main


def test_windows_utf8_signature(tmp_path):
    plan = tmp_path / "plan.json"
    plan.write_text('{"fps":24,"duration_frames":24,"shots":[{"start":0,"end":24}]}',
                    encoding="utf-8-sig")
    assert main(["motion-check", "--plan", str(plan)]) == 0
