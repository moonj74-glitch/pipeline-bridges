"""The page with every tool: right words to the right tool, no spending, and no answer to anyone else."""
import http.client
import json
import sys
import threading
import time

import pytest

from pipeline_bridges import suite, suite_page as page

FAKE = '''import sys, time
print("words:", "|".join(sys.argv[1:]))
if "slow" in sys.argv: time.sleep(30)
if "made" in sys.argv: print(sys.argv[-1])
raise SystemExit(5 if "bad" in sys.argv else 0)
'''


@pytest.fixture
def shop(tmp_path, monkeypatch):
    (tmp_path / "tool.py").write_text(FAKE)
    monkeypatch.setattr(suite, "ROOT", tmp_path)
    for name in suite.TOOLS:
        if not suite.TOOLS[name][1].startswith("https:"):
            monkeypatch.setitem(suite.TOOLS, name, (tmp_path, "tool.py", *suite.TOOLS[name][2:]))
    check = tmp_path / "surge" / "PROGRAM P12 - Listening ZIP Check"
    check.mkdir(parents=True)
    (check / "listening_zip_check.py").write_text(FAKE)
    (check / "test_listening_zip_check.py").write_text("raise SystemExit(9)")
    monkeypatch.setattr(suite, "SURGE", tmp_path / "surge")
    server = page.serve(0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def ask(server, path, body=None, key=None, host=None, raw=None):
    link = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=20)
    head = {"X-Suite": server.key if key is None else key}
    if host:
        head["Host"] = host
    link.request("GET" if body is None and raw is None else "POST", path, None if body is None and raw is None else raw or json.dumps(body), head)
    answer = link.getresponse()
    text = answer.read().decode()
    link.close()
    return answer.status, (json.loads(text) if text.startswith(("{", "[")) else text)


def wait(server, job):
    for _ in range(200):
        _code, seen = ask(server, "/look", {"job": job})
        if seen["code"] is not None:
            return seen
        time.sleep(0.05)
    raise AssertionError("it never ended")


def test_every_tool_has_a_place_a_name_and_a_card():
    assert set(page.ACTIONS) == set(suite.TOOLS) == set(page.NAMES)
    placed = [t for tools in page.GROUPS.values() for t in tools]
    assert sorted(placed) == sorted(suite.TOOLS)


def test_every_box_is_used_and_every_word_has_a_box():
    import re
    for tool, actions in page.ACTIONS.items():
        for label, template, boxes, how in actions:
            flat = [p for part in template for p in (part if isinstance(part, tuple) else (part,))]
            assert {m[1] for p in flat if (m := re.fullmatch(r"\{(\w+)\}", p))} == set(boxes), (tool, label)
            assert how in ("", page.WINDOW, page.SHOW) and all(k in ("file", "folder", "save", "text", "words") for _w, k in boxes.values())


def test_no_button_can_spend_money(tmp_path):
    for tool, actions in page.ACTIONS.items():
        for number, (label, _template, boxes, _how) in enumerate(actions):
            values = {}
            for name, (_words, kind) in boxes.items():
                spot = tmp_path / f"{tool}{number}{name}"
                if kind == "file":
                    spot.write_text("x")
                elif kind == "folder":
                    spot.mkdir()
                values[name] = "reverb mix=0.3" if kind == "words" else "hello" if kind == "text" else str(spot)
            args = page.arguments(tool, number, values)[0]
            assert not suite.spends(tool, args), (tool, label)
            assert suite.YES not in args


def test_a_run_shows_the_tools_words_and_its_end(shop, tmp_path):
    (tmp_path / "a b.json").write_text("{}")
    code, got = ask(shop, "/run", {"tool": "shotlist", "action": 0, "values": {"list": f'"{tmp_path / "a b.json"}"'}})
    assert code == 200
    seen = wait(shop, got["job"])
    assert seen["text"].strip() == f"words: check|{tmp_path / 'a b.json'}" and seen["code"] == 0 and seen["place"]


@pytest.mark.parametrize("values,why", [
    ({}, "Fill in"), ({"list": "a.json"}, "whole path"), ({"list": "{here}/no.json"}, "not found"), ({"list": "{here}"}, "not found"),
    ({"list": "{here}/OneDrive/a.json"}, "OneDrive"), ({"list": "{here}/a\nb"}, "line break")])
def test_a_wrong_box_is_told_in_plain_words(shop, tmp_path, values, why):
    values = {k: v.replace("{here}", str(tmp_path)) for k, v in values.items()}
    code, got = ask(shop, "/run", {"tool": "shotlist", "action": 0, "values": values})
    assert code == 400 and why in got["error"] and not shop.jobs.all


def test_a_new_file_never_lands_on_an_old_one(shop, tmp_path):
    (tmp_path / "old.html").write_text("mine")
    code, got = ask(shop, "/run", {"tool": "status-board", "action": 0, "values": {"notes": str(tmp_path), "out": str(tmp_path / "old.html")}})
    assert code == 400 and "already something called old.html" in got["error"]


def test_an_empty_optional_box_leaves_its_words_out(tmp_path):
    args = page.arguments("drift", 0, {"one": str(tmp_path)})[0]
    assert args == ["scan", "--roots", str(tmp_path)]


def test_typed_words_run_free_commands_only(shop):
    code, got = ask(shop, "/words", {"tool": "qc", "words": 'scan --folder "C:\\My Videos\\new one"'})
    assert code == 200 and wait(shop, got["job"])["text"].strip() == "words: scan|--folder|C:\\My Videos\\new one"
    for tool, words in (("shotlist", "make song.txt"), ("shotlist", f"{suite.YES} make song.txt"), ("draft-stills", "--run"), ("plaud", "--verbose"),
                        ("bridges", "run --approve-spend"), ("lipsync-queue", "q.json --approve-test"), ("nothing", "x"), ("mileage", "x"), (None, "x"), ("qc", 'a "b')):
        before = len(shop.jobs.all)
        assert ask(shop, "/words", {"tool": tool, "words": words})[0] == 400, (tool, words)
        assert len(shop.jobs.all) == before
    code, got = ask(shop, "/words", {"tool": "manuscript-review", "words": ""})
    assert wait(shop, got["job"])["text"].strip() == "words: --help"


def test_a_tool_that_needs_settings_says_so_and_starts_beside_them(shop, tmp_path):
    code, got = ask(shop, "/run", {"tool": "archive-index", "action": 0, "values": {}})
    assert code == 400 and "no settings file" in got["error"]
    (tmp_path / "config.toml").write_text("")
    (tmp_path / "tool.py").write_text("import os; print(os.getcwd())")
    code, got = ask(shop, "/run", {"tool": "archive-index", "action": 0, "values": {}})
    assert wait(shop, got["job"])["text"].strip() == str(tmp_path)


def test_the_small_checks_are_found_and_run(shop, capsys):
    groups = {g["group"]: g["tools"] for g in ask(shop, "/tools", {})[1]}
    assert [(t["tool"], t["name"]) for t in groups["Small checks"]] == [("P12", "Listening ZIP Check")]
    assert "words: my.zip" in wait(shop, ask(shop, "/words", {"tool": "P12", "words": "my.zip"})[1]["job"])["text"]
    assert suite.main(["check"]) == 0 and "P12   Listening ZIP Check" in capsys.readouterr().out
    assert suite.main(["check", "p12", "bad"]) == 5 and suite.main(["check", "P99"]) == 2


def test_the_newest_folder_is_used(tmp_path):
    for name in ("PROGRAM P09 - Pick Board", "PROGRAM P09 - Pick Board - v2 Claude Duet", "PROGRAM P09 - Pick Board - v3.2 Claude Duet", "PROGRAM P09 - Pick Board - v3.10 Claude Duet"):
        (tmp_path / name).mkdir()
    assert suite.newest(tmp_path, "PROGRAM P09 - *").name.endswith("v3.10 Claude Duet")
    for name in ("LAI APPv4 - Version 0.1.2", "LAI APPv4 - Version 0.1.9"):
        (tmp_path / name).mkdir()
    assert suite.newest(tmp_path, "LAI APPv* - Version *").name == "LAI APPv4 - Version 0.1.9"


def test_stop_ends_a_run(shop):
    job = ask(shop, "/words", {"tool": "qc", "words": "slow"})[1]["job"]
    time.sleep(0.4)
    ask(shop, "/stop", {"job": job})
    seen = wait(shop, job)
    assert seen["stopped"] and seen["code"] != 0 and seen["seconds"] < 20


def test_a_page_is_opened_only_from_the_tools_folder(shop, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(page, "reveal", opened.append)
    good, other = tmp_path / "studio.html", tmp_path.parent / "elsewhere.html"
    good.write_text("x"), other.write_text("x")
    for spot in (good, other, tmp_path / "gone.html"):
        job = shop.jobs.start([sys.executable, str(tmp_path / "tool.py"), "made", str(spot)], {}, show=True)
        assert wait(shop, job)["code"] == (0 if spot == good else 1)
    assert opened == [good]


def test_a_tool_with_its_own_window_is_only_opened(shop, monkeypatch):
    calls = []
    monkeypatch.setattr(page.subprocess, "Popen", lambda argv, **k: calls.append(argv))
    assert ask(shop, "/run", {"tool": "books", "action": 0, "values": {}})[1] == {"window": True}
    assert calls[0][-1] == "start" and not shop.jobs.all


def test_nobody_else_gets_an_answer(shop):
    port = shop.server_address[1]
    assert ask(shop, "/", host="evil.example")[0] == 403
    assert ask(shop, "/", host=f"evil.example:{port}")[0] == 403
    assert ask(shop, "/")[0] == 200 and ask(shop, "/", host=f"localhost:{port}")[0] == 200
    for key in ("", "wrong", "\u00e9"):
        assert ask(shop, "/tools", {}, key=key)[0] == 403
    assert ask(shop, "/tools", {}, host="evil.example")[0] == 403
    assert ask(shop, "/tools", raw="nope")[0] == 400 and ask(shop, "/tools", raw="[1]")[0] == 400
    assert ask(shop, "/etc", {})[0] == 400 and ask(shop, "/etc")[0] == 404
    for body in ({}, {"tool": "qc"}, {"tool": "qc", "action": "0"}, {"tool": ["qc"], "action": 0}, {"tool": "qc", "action": 99}, {"tool": "qc", "action": -1}):
        assert ask(shop, "/run", body)[0] == 400, body
    assert ask(shop, "/look", {"job": "x"})[0] == 400
    assert shop.server_address[0] == "127.0.0.1" and not shop.jobs.all


def test_the_mileage_log_is_a_link(capsys):
    assert suite.main(["mileage", "--print"]) == 0 and capsys.readouterr().out.startswith("https://moonj74-glitch.github.io/mileage-log/")
