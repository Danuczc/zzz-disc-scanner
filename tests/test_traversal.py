import pytest
from simulator import Sim, content_of

from zzz_inventory_scanner.calibration import REGIONS, Layout, LayoutError
from zzz_inventory_scanner.scanner import Control, GuardedGame
from zzz_inventory_scanner.traversal import ScanError, Stopped, Walker


def walk(sim, max_rows=None, **kwargs):
    seen = []
    walker = Walker(sim, Layout(sim.size), lambda r, c, d: seen.append((r, c, content_of(d))), sleep=sim.sleep,
                    clock=sim.clock, **kwargs)
    walker.walk(max_rows)
    assert len({s[:2] for s in seen}) == len(seen)
    return [s[2] for s in sorted(seen)], walker.evidence


@pytest.mark.parametrize("count", [1, 5, 9, 10, 36, 37, 121])
def test_every_disc_once(count):
    contents = list(range(count))
    seen, evidence = walk(Sim(contents))
    assert seen == contents
    assert evidence.visited == count and evidence.started_at_top and evidence.reached_bottom


@pytest.mark.parametrize("fault", [3, 9, 12, 13, 14, 25, 38])
def test_doubled_presses_never_skip_a_disc(fault):
    contents = list(range(60))
    sim = Sim(contents)
    sim.faults = {fault: 2}
    assert walk(sim)[0] == contents


@pytest.mark.parametrize("fault", [3, 11, 12, 19, 20, 29, 37, 38])
def test_doubled_press_that_wraps_to_another_row_is_right_or_refused(fault):
    contents = list(range(60))
    sim = Sim(contents, wraps=True)
    sim.faults = {fault: 2}
    try:
        assert walk(sim)[0] == contents
    except ScanError as exc:
        assert "left the row" in str(exc)


@pytest.mark.parametrize("fault", [5, 12, 13, 30])
def test_dropped_presses_are_repeated(fault):
    contents = list(range(60))
    sim = Sim(contents)
    sim.faults = {fault: 0, fault + 1: 0}
    assert walk(sim)[0] == contents


def test_identical_discs_are_all_kept():
    contents = list(range(60))
    contents[3:7] = [3] * 4
    contents[35] = contents[36] = 36
    assert walk(Sim(contents))[0] == contents


def test_a_whole_storage_of_identical_discs():
    assert walk(Sim([5] * 63))[1].visited == 63


def test_slow_details_gliding_scroll_and_pulsing_frame():
    contents = list(range(50))
    sim = Sim(contents, update_delay=0.2, glide=700)
    sim.pulse = True
    assert walk(sim)[0] == contents


@pytest.mark.parametrize("selected", [40, 79])
def test_starts_from_the_top_wherever_the_selection_is(selected):
    contents = list(range(80))
    assert walk(Sim(contents, selected=selected))[0] == contents


@pytest.mark.parametrize("size", [(2560, 1440), (1280, 720)])
def test_other_resolutions(size):
    contents = list(range(50))
    assert walk(Sim(contents, size=size))[0] == contents


def test_row_limit_and_cutoff_finish_their_row():
    assert walk(Sim(list(range(80))), max_rows=4)[0] == list(range(36))
    seen, evidence = walk(Sim(list(range(80))), row_done=lambda row: row < 2)
    assert seen == list(range(27)) and evidence.reached_cutoff and not evidence.reached_bottom


@pytest.mark.parametrize("dead_from", [1, 5, 10, 11, 30])
def test_dead_controller_is_an_error_not_the_end_of_the_list(dead_from):
    sim = Sim(list(range(200)))
    sim.dead_from = dead_from
    with pytest.raises(ScanError, match="does not react"):
        walk(sim)


def test_wrap_around_at_the_ends_is_never_followed():
    # One press too many at the last row would restart at the top and scan everything twice.
    for count in (9, 36, 40, 54):
        sim = Sim(list(range(count)))
        assert walk(sim)[1].visited == count
        assert sim.taps.count("down") == sim.rows - 1 + (sim.taps[0] == "down") and "up" not in sim.taps


def test_stop_interrupts():
    class Stopping(Sim):
        def tap(self, direction):
            if len(self.taps) >= 9:
                raise Stopped
            super().tap(direction)

    with pytest.raises(Stopped):
        walk(Stopping(list(range(80))))


def test_empty_grid_is_an_error_not_a_complete_scan():
    with pytest.raises(ScanError, match="No selected disc"):
        walk(Sim([]))


def test_hand_watch_reacts_to_the_mouse_but_not_to_one_jump():
    from zzz_inventory_scanner.windows import HandWatch
    position, now = [(0, 0)], [0.0]
    watch = HandWatch(lambda: position[0], lambda: now[0], lambda: 0)

    def move(x, y):
        position[0] = (x, y)
        now[0] += 0.07
        return watch.noticed()

    assert not any(move(0, 0) for _ in range(20))
    assert not move(960, 540) and not any(move(960, 540) for _ in range(20))
    assert [move(960 + 20 * i, 540) for i in range(1, 4)] == [False, False, True]


def test_hand_watch_works_while_the_game_holds_the_cursor():
    from zzz_inventory_scanner.windows import HandWatch
    now, tick = [0.0], [100]
    watch = HandWatch(lambda: (960, 540), lambda: now[0], lambda: tick[0])

    def after(events):
        now[0] += 0.07
        tick[0] += events
        return watch.noticed()

    assert not any(after(0) for _ in range(30))
    assert not after(5) and not any(after(0) for _ in range(20))  # one bump
    assert not any(after(i % 4 == 0) for i in range(60))  # a mouse at rest that reports a little now and then
    assert [after(8) for _ in range(6)][-1]
    watch.reset()
    assert not after(0)


def test_no_selection_at_the_start():
    sim = Sim(list(range(50)), selected=20)
    sim.hidden = True
    assert walk(sim)[0] == list(range(50))


@pytest.mark.parametrize("tap", [30, 33, 37, 38, 42, 46, 47, 50, 55])
def test_list_that_scrolls_by_itself_loses_nothing(tap):
    """Seen live: the tap after a step into the bottom row was ignored and the list scrolled a row instead."""
    contents = list(range(90))
    sim = Sim(contents)
    sim.scrolls = {tap}
    assert walk(sim)[0] == contents


def test_only_the_dpad_exists():
    from zzz_inventory_scanner.gamepad import DPAD
    assert DPAD == {"up": 1, "down": 2, "left": 4, "right": 8}


def test_odd_aspect_ratio_is_refused(monkeypatch, tmp_path):
    monkeypatch.setattr("zzz_inventory_scanner.calibration.home", lambda: tmp_path)
    with pytest.raises(LayoutError, match="16:9"):
        Layout.for_client((2560, 1080))


def test_calibrated_layout_reads_the_same_picture(monkeypatch, tmp_path):
    monkeypatch.setattr("zzz_inventory_scanner.calibration.home", lambda: tmp_path)
    fractions = {k: (a / 1920, b / 1080, c / 1920, d / 1080) for k, (a, b, c, d) in REGIONS.items()}
    Layout((1920, 1080), fractions).save()
    loaded = Layout.for_client((1920, 1080))
    frame = Sim(list(range(20))).frame()
    assert loaded.regions and (loaded.canvas(frame) == frame).all()


def scan_with_pauses(looks, count=40, while_paused=lambda sim: None):
    """Walk the simulator through the real pause handling. Each pause lasts a minute."""
    sim = Sim(list(range(count)))

    class Window:
        seen = 0

        def frame(self):
            self.seen += 1
            if self.seen in looks:
                control.pause()
            return sim.frame()

        def focus(self):
            pass

        guard = focus

    def wait():
        if not control.resume.is_set():
            sim.now += 60
            while_paused(sim)
            control.resume.set()

    control = Control()
    control.wait = wait
    seen = []
    game = GuardedGame(Window(), control, sim, sim.clock)
    game.hand.noticed = lambda: False
    game.walker = Walker(game, Layout(sim.size), lambda r, c, d: seen.append(content_of(d)), sleep=sim.sleep,
                         clock=game.clock)
    game.walker.walk()
    return seen, game


@pytest.fixture
def no_waiting(monkeypatch):
    monkeypatch.setattr("zzz_inventory_scanner.scanner.time.sleep", lambda _: None)


@pytest.mark.parametrize("first", range(0, 60, 10))
def test_pausing_at_any_moment_loses_nothing(first, no_waiting):
    """A pause used to end the scan when it came right after a tap or outlasted a waiting limit."""
    seen, game = scan_with_pauses(set(range(first + 1, 420, 23)))
    assert sorted(seen) == list(range(40)) and len(seen) == 40
    assert game.paused >= 60


def test_moving_the_selection_while_paused_ends_the_scan(no_waiting):
    def meddle(sim):
        sim.selected = (sim.selected + 13) % 40

    with pytest.raises(ScanError, match="changed while paused"):
        scan_with_pauses({60}, while_paused=meddle)
