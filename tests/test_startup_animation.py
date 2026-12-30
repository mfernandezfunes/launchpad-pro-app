from unittest.mock import MagicMock

from engine.launchpad_models import pad_to_note
from engine.startup_animation import (
    FRAME_MS, TRAIL, frame_updates, frames, ring,
)
from ui.startup_animation import StartupAnimation


def test_rings_go_from_center_to_border():
    assert ring(3, 3) == ring(4, 4) == 0
    assert ring(0, 0) == ring(7, 7) == ring(0, 4) == 3
    assert ring(2, 5) == 1


def test_first_frame_lights_only_the_center_in_red():
    first = frames()[0]
    center = {pad_to_note(r, c) for r in (3, 4) for c in (3, 4)}
    assert {p for p, c in first.items() if c} == center
    assert all(first[p] == TRAIL[0] for p in center)


def test_animation_ends_dark_and_covers_whole_grid():
    all_frames = frames()
    assert all(len(f) == 64 for f in all_frames)
    assert all(c == 0 for c in all_frames[-1].values())
    lit = {p for f in all_frames for p, c in f.items() if c}
    assert len(lit) == 64  # las ondas llegan a todo el borde


def test_updates_send_only_changes():
    all_frames = frames()
    updates = frame_updates(all_frames)
    assert len(updates[0]) == 64
    state = {}
    for u in updates:
        state.update(u)
    assert state == all_frames[-1]
    for i in range(1, len(all_frames)):
        changed = {p for p in all_frames[i] if all_frames[i][p] != all_frames[i - 1][p]}
        assert set(updates[i]) == changed


def test_rate_stays_under_launchpad_mini_limit():
    # El Mini procesa ~400 mensajes/s; más rápido pierde mensajes
    worst = max(len(u) for u in frame_updates(frames())[1:])
    assert worst * 1000 / FRAME_MS <= 400


def test_player_sends_all_frames_then_finishes(qapp, qtbot):
    send = MagicMock()
    anim = StartupAnimation(send)
    with qtbot.waitSignal(anim.finished, timeout=5000):
        anim.start()
    assert send.call_count == sum(len(u) for u in frame_updates(frames()))
    assert not anim.running


def test_player_stop_cuts_it_short(qapp, qtbot):
    send = MagicMock()
    anim = StartupAnimation(send)
    done = MagicMock()
    anim.finished.connect(done)
    anim.start()
    assert anim.running
    anim.stop()
    assert not anim.running
    done.assert_called_once()
    sent = send.call_count
    qtbot.wait(FRAME_MS * 2)
    assert send.call_count == sent  # no sigue mandando
