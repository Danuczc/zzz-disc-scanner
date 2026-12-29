"""The window's logic, run without a window or the game."""
import io
import json
import threading
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

from zzz_inventory_scanner import catalog, languages, scanner, session as module, showcase, storage, updates
from zzz_inventory_scanner.art import cut_disc
from zzz_inventory_scanner.models import RawPanel, RawStat, Record
from zzz_inventory_scanner.scanner import Run
from zzz_inventory_scanner.session import Session, build_disc, explain, readable

CARD = Path(__file__).parent / "fixtures" / "card_monument_4_long_label.png"
GOOD = {"set": "Astral Voice", "slot": 4, "rarity": "S", "level": 15, "main": "crit_", "subs": [
    {"key": "atk_", "plus": 2}, {"key": "hp", "plus": 1}, {"key": "crit_dmg_", "plus": 2}, {"key": "def", "plus": 0}]}


opened, alerts = [], []


class Game:
    def rect(self):
        return 0, 0, 1920, 1080

    def focus(self):
        pass


class Own:
    hwnd = 0

    def __init__(self):
        self.calls = []

    def overlaps(self, _):
        return True

    def hide(self):
        self.calls.append("hide")

    def show(self):
        self.calls.append("show")


def record(folder, index, disc=True):
    image = f"crops/r001c{index + 1}.png"
    (folder / image).write_bytes(CARD.read_bytes())
    made = build_disc(GOOD) if disc else None
    raw = RawPanel("Astral V??ce [4]", "Lv. 15/15", "Sub-Stats", RawStat("CRIT Rate", "", "24%"), [RawStat("ATK", "+2", "9%")])
    return Record(index, 0, index, raw, made, [] if disc else ["unknown set 'Astral V??ce' (not guessed)"], [], image)


def finished_run(good=2, bad=1, mode="full", name=None):
    folder = module.home() / "scans" / name if name else None
    if folder:
        (folder / "crops").mkdir(parents=True)
    run = Run(mode, folder, top_only=True)
    run.records = [record(run.folder, i, i < good) for i in range(good + bad)]
    run.finished = run.evidence.started_at_top = run.evidence.reached_cutoff = True
    run.expected = 97
    run.save()
    return run


@pytest.fixture
def app(tmp_path, monkeypatch):
    (tmp_path / "scans").mkdir()
    for target in (storage, module, languages, updates):
        monkeypatch.setattr(target, "home", lambda: tmp_path)
    monkeypatch.setattr(module, "list_windows", lambda: [Game()])
    monkeypatch.setattr(module, "COUNTDOWN", 0)
    monkeypatch.setattr(module, "SETTLE", 0)
    monkeypatch.setattr(module, "newer_version", lambda: None)
    monkeypatch.setattr(module, "find_new_sets", lambda: [])
    monkeypatch.setattr(module.webbrowser, "open", lambda url: opened.append(url))
    monkeypatch.setattr(module, "alert", lambda _, title, text: alerts.append(title))
    opened.clear()
    alerts.clear()
    made = Session(Own())
    made._reader = object()
    yield made
    catalog.use_language("en")


def wait(app, phase, seconds=5):
    end = time.monotonic() + seconds
    while app._phase != phase:
        assert time.monotonic() < end, f"still {app._phase}"
        time.sleep(0.01)


def last_state(events):
    return [e for e in events if e["kind"] == "state"][-1]


def test_possible_disc_has_no_problems():
    assert explain(build_disc(GOOD)) == []


@pytest.mark.parametrize("change, words", [
    (lambda f: f["subs"][0].update(plus=4), "add up to 7. An S-rank level 15 disc has 4 or 5"),
    (lambda f: f["subs"][0].update(key=""), "has 4 substats"),
    (lambda f: f["subs"][1].update(key="atk_"), "listed twice"),
    (lambda f: f["subs"][1].update(key="crit_"), "repeats the main stat"),
])
def test_impossible_discs_are_explained(change, words):
    form = json.loads(json.dumps(GOOD))
    change(form)
    assert any(words in p for p in explain(build_disc(form)))


def test_flagged_disc_keeps_what_was_readable():
    raw = RawPanel("Astral Voice [4]", "Lv. 15/15", "Sub-Stats", RawStat("CRIT Rate", "", "24%"),
                   [RawStat("ATK", "+2", "9%"), RawStat("CRIT DMG", "", "1A.4%")])
    form = readable(raw)
    assert (form["set"], form["slot"], form["main"]) == ("Astral Voice", 4, "crit_")
    assert form["subs"] == [{"key": "atk_", "plus": 2}, {"key": "", "plus": 0}]
    assert readable(RawPanel())["set"] == ""


def test_check_lines_values_up_with_empty_rows(app):
    form = json.loads(json.dumps(GOOD))
    form["subs"][1]["key"] = ""
    result = app.check(form)
    assert result["main"] == "24%"
    assert result["subs"] == ["9%", "", "14.4%", "15"]


def test_saved_run_loads_back_the_same(app):
    run = finished_run()
    loaded = Run.load(run.folder)
    assert loaded.status == run.status == "complete except flagged"
    assert [r.to_dict() for r in loaded.records] == [r.to_dict() for r in run.records]


def test_starts_with_the_last_full_scan(app):
    finished_run()
    finished_run(mode="test")
    info = app.boot()
    events = app.poll()
    discs = next(e for e in events if e["kind"] == "discs")
    assert len(discs["discs"]) == 3 and discs["reset"]
    assert last_state(events)["flagged"] == 1 and not last_state(events)["exportable"]
    assert len(info["sets"]) == 32 and set(info["mains"]) == {1, 2, 3, 4, 5, 6}
    json.dumps([info, events])  # everything has to reach the page
    assert app.poll() == []


def test_discs_of_a_set_share_one_picture_and_keep_it_when_corrected(app):
    finished_run()
    app.boot()
    event = next(e for e in app.poll() if e["kind"] == "discs")
    assert len(event["pictures"]) == 2  # one for the set, one for the unread disc
    assert all(p.startswith("data:image/png;base64,") for p in event["pictures"].values())
    before = event["discs"][2]["picture"]
    app.correct("crops/r001c3.png", GOOD)
    after = next(e for e in app.poll() if e["kind"] == "discs")["discs"][0]
    assert after["picture"] == before and after["corrected"]


def test_correcting_the_flagged_disc_completes_the_export(app):
    run = finished_run()
    app.boot()
    app.poll()
    assert app.correct("crops/r001c3.png", GOOD) == {"problems": []}
    assert last_state(app.poll())["exportable"]
    assert len(json.loads((run.folder / "fae_zod.json").read_text("utf-8"))["discs"]) == 3
    assert not (run.folder / "fae_zod.partial.json").exists()


def test_a_correctly_read_disc_can_be_corrected_too(app):
    run = finished_run(bad=0)
    app.boot()
    app.correct("crops/r001c1.png", GOOD | {"set": "Swing Jazz"})
    assert json.loads((run.folder / "fae_zod.json").read_text("utf-8"))["discs"][0]["setKey"] == "SwingJazz"


def test_impossible_correction_changes_nothing(app):
    run = finished_run()
    app.boot()
    before = (run.folder / "records.json").read_bytes()
    assert app.correct("crops/r001c1.png", GOOD | {"slot": 1})["problems"]
    assert (run.folder / "records.json").read_bytes() == before


def test_scan_sends_each_disc_once_then_the_sorted_result(app, monkeypatch):
    def fake(window, reader, mode, control, progress, top_only):
        run = Run(mode, top_only=top_only)
        for i in (1, 0):
            run.records.append(record(run.folder, i))
            progress(run)
        run.records.sort(key=lambda r: r.col)
        run.finished = run.evidence.started_at_top = run.evidence.reached_cutoff = True
        run.save()
        return run

    monkeypatch.setattr(module, "scan", fake)
    assert app.start("full", True) == {}
    app._thread.join(5)
    events = app.poll()
    lists = [[d["col"] for d in e["discs"]] for e in events if e["kind"] == "discs"]
    assert lists == [[], [1], [0], [0, 1]]
    assert last_state(events)["exportable"] and last_state(events)["title"] == "All discs read"
    assert app._own.calls == ["hide", "show"]


def test_pause_brings_the_window_back_and_resume_hides_it(app, monkeypatch):
    def fake(window, reader, mode, control, progress, top_only):
        control.pause("Paused because the mouse moved.")
        control.wait()
        return Run(mode)

    monkeypatch.setattr(module, "scan", fake)
    app.start("full", True)
    wait(app, "pause")
    assert app._own.calls == ["hide", "show"]
    assert app.start("full", True)["error"]
    assert app.correct("x", GOOD)["problems"]
    app.resume()
    app._thread.join(5)
    assert app._own.calls == ["hide", "show", "hide", "show"] and app._phase == "ready"


def test_resuming_counts_down_too(app, monkeypatch):
    def fake(window, reader, mode, control, progress, top_only):
        control.pause("Paused.")
        control.wait()
        return Run(mode)

    monkeypatch.setattr(module, "scan", fake)
    app.start("full", True)
    wait(app, "pause")
    app.poll()
    monkeypatch.setattr(module, "COUNTDOWN", 2)
    app.resume()
    app._thread.join(5)
    counts = [(e["title"], e["count"]) for e in app.poll() if e["kind"] == "state"]
    assert counts[:3] == [("Resuming in", 2), ("Resuming in", 1), ("Scanning", 0)]


def test_stop_while_the_resume_countdown_runs(app, monkeypatch):
    def fake(window, reader, mode, control, progress, top_only):
        control.pause("Paused.")
        with pytest.raises(scanner.Stopped):
            control.wait()
        return Run(mode)

    monkeypatch.setattr(module, "scan", fake)
    app.start("full", True)
    wait(app, "pause")
    monkeypatch.setattr(module, "COUNTDOWN", 3)
    resuming = threading.Thread(target=app.resume)
    resuming.start()
    wait(app, "count")
    app.stop()
    resuming.join(3)
    app._thread.join(3)
    assert app._phase == "ready" and app._own.calls == ["hide", "show"] and not alerts


def test_alerts_when_a_scan_ends_or_needs_you(app, monkeypatch):
    def fake(window, reader, mode, control, progress, top_only):
        control.pause("The game lost focus. Press Resume to continue.")
        control.wait()
        return finished_run(bad=0)

    monkeypatch.setattr(module, "scan", fake)
    for expected in (["Paused", "All discs read"], []):
        app.start("full", True)
        wait(app, "pause")
        app.resume()
        app._thread.join(5)
        assert alerts == expected
        alerts.clear()
        app.set_setting("alerts", False)


def changes(app):
    return [e for e in app.poll() if e["kind"] == "changes"][-1]


def test_new_and_gone_discs_are_found(app):
    finished_run(good=3, bad=0, name="2026-01-01_100000")
    run = finished_run(good=3, bad=0, name="2026-01-02_100000")
    run.records[1].disc = build_disc(GOOD | {"set": "Swing Jazz"})
    run.save()
    app.boot()
    event = changes(app)
    assert event["since"] == "2026-01-01 at 10:00"
    assert event["fresh"] == ["crops/r001c2.png"]
    assert [d["name"] for d in event["gone"]] == ["Astral Voice"]
    json.dumps(event)
    app.correct("crops/r001c2.png", GOOD)  # it was misread, so nothing changed after all
    event = changes(app)
    assert not event["fresh"] and not event["gone"]


def test_incomplete_scans_are_never_compared(app):
    finished_run(good=2, bad=1, name="2026-01-01_100000")
    finished_run(good=3, bad=0, name="2026-01-02_100000")
    app.boot()
    assert changes(app)["since"] == ""
    app.open_scan("2026-01-01_100000")
    assert changes(app)["since"] == ""


def test_history_lists_and_opens_older_scans(app):
    finished_run(good=1, bad=0, name="2026-01-01_100000")
    finished_run(good=3, bad=0, name="2026-01-02_100000")
    app.boot()
    app.poll()
    listed = app.history()
    assert [(s["when"], s["discs"], s["open"]) for s in listed] == [
        ("2026-01-02 at 10:00", 3, True), ("2026-01-01 at 10:00", 1, False)]
    assert app.open_scan("2026-01-01_100000") == {}
    assert last_state(app.poll())["read"] == 1
    assert app.open_scan("../elsewhere")["error"]


def test_scans_from_an_older_version_are_copied_once(app, tmp_path):
    run = finished_run(good=1, bad=0, name="2026-01-01_100000")
    old = tmp_path / "old version" / "ZZZDiscScanner" / "scans"
    old.mkdir(parents=True)
    run.folder.rename(old / run.folder.name)
    app._pick_folder = lambda: str(tmp_path / "old version")
    assert app.add_scans() == {"added": 1} and app.add_scans() == {"added": 0}
    assert (old / run.folder.name / "records.json").exists()
    assert app.history()[0]["discs"] == 1


def test_import_to_fae_needs_a_complete_scan(app, monkeypatch):
    copied = []
    monkeypatch.setattr(module, "copy_text", lambda _, text: copied.append(text) or True)
    run = finished_run()
    app.boot()
    assert app.import_to_fae()["error"] and not opened
    app.correct("crops/r001c3.png", GOOD)
    assert app.import_to_fae()["copied"]
    assert copied == [str(run.folder / "fae_zod.json")] and opened == ["https://zfae.net"]


def test_settings_are_kept_and_checked(app, tmp_path):
    app.set_setting("theme", "mint")
    app.set_setting("alerts", "yes")
    app.set_setting("nonsense", True)
    assert Session(Own())._settings == storage.DEFAULTS | {"theme": "mint"}
    (tmp_path / "settings.json").write_text("[broken")
    assert Session(Own())._settings == storage.DEFAULTS


def test_setup_check_points_to_the_driver(app, monkeypatch):
    monkeypatch.setattr(module, "driver_installed", lambda: False)
    driver, game = app.setup()
    assert not driver["ok"] and driver["link"] == "driver" and game["ok"]
    app.open_link("driver")
    assert "ViGEmBus" in opened[0]


def test_screen_check_explains_the_wrong_page(app, monkeypatch):
    def wrong(*_):
        raise module.ScanError("expected its English title")

    monkeypatch.setattr(module, "prepare", wrong)
    assert "game language" in app.check_screen()["text"]
    monkeypatch.setattr(module, "prepare", lambda *_: (None, None, 97))
    assert app.check_screen() == {"ok": True, "name": "Disc storage", "link": None, "text": "Open, with 97 discs."}
    assert app._own.calls == ["hide", "show"] * 2


@pytest.mark.parametrize("tag, newer", [("v0.3.1", True), ("v1.0.0", True), ("v0.3.0", False), ("v0.2.9", False)])
def test_update_check_compares_versions(monkeypatch, tag, newer):
    monkeypatch.setattr(updates, "__version__", "0.3.0")
    monkeypatch.setattr(updates.urllib.request, "urlopen", lambda *_, **__: io.BytesIO(json.dumps({"tag_name": tag}).encode()))
    assert bool(updates.newer_version()) == newer


def test_update_check_survives_no_internet(monkeypatch):
    def offline(*_, **__):
        raise OSError("offline")

    monkeypatch.setattr(updates.urllib.request, "urlopen", offline)
    assert updates.newer_version() is None


def test_stop_during_the_countdown_never_scans(app, monkeypatch):
    monkeypatch.setattr(module, "COUNTDOWN", 3)
    monkeypatch.setattr(module, "scan", lambda *_: pytest.fail("scanned"))
    app.start("full", True)
    app.stop()
    app._thread.join(3)
    assert last_state(app.poll())["title"] == "Stopped"


def test_errors_reach_the_window(app, monkeypatch):
    def broken(*_):
        raise scanner.GamepadError("driver missing")

    monkeypatch.setattr(module, "scan", broken)
    app.start("full", True)
    app._thread.join(5)
    state = last_state(app.poll())
    assert state["phase"] == "ready" and state["text"] == "driver missing"


def test_reading_one_disc_saves_nothing(app, monkeypatch, tmp_path):
    card = cv2.imdecode(np.frombuffer(CARD.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    disc = build_disc(GOOD)
    monkeypatch.setattr(module, "read_selected", lambda *_: (Record(0, None, None, RawPanel(), disc), card))
    app.start("selected", True)
    app._thread.join(5)
    event = next(e for e in app.poll() if e["kind"] == "selected")
    assert event["disc"]["name"] == "Astral Voice" and event["picture"]
    assert not list((tmp_path / "scans").iterdir())


def test_without_the_game_nothing_starts(app, monkeypatch):
    monkeypatch.setattr(module, "list_windows", lambda: [])
    assert "Game not found" in app.start("full", True)["error"]
    assert not app.game()["found"]


def test_disc_picture_is_cut_out():
    card = cv2.imdecode(np.frombuffer(CARD.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    picture = cut_disc(card)
    assert picture.shape == (248, 312, 4)
    assert picture[0, 0, 3] == 0 and picture[120, 150, 3] == 255
