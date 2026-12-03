import pytest
import numpy as np
from unittest.mock import patch, MagicMock
from engine.audio_engine import AudioEngine, _Voice


class FakeStream:
    """Simula sd.OutputStream: guarda callbacks y permite terminar a mano."""

    instances: list["FakeStream"] = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.callback = kwargs["callback"]
        self.finished_callback = kwargs["finished_callback"]
        self.started = False
        self.aborted = False
        FakeStream.instances.append(self)

    def start(self):
        self.started = True

    def abort(self):
        self.aborted = True
        self.finished_callback()

    def close(self):
        pass


@pytest.fixture
def engine():
    FakeStream.instances = []
    with patch("engine.audio_engine.sd") as mock_sd, \
         patch("engine.audio_engine.sf") as mock_sf:
        mock_sd.OutputStream = FakeStream
        mock_sd.CallbackStop = type("CallbackStop", (Exception,), {})
        mock_sf.read.return_value = (
            np.array([[0.0], [1.0], [1.0]], dtype=np.float32), 44100
        )
        yield AudioEngine(), mock_sd, mock_sf


def test_play_oneshot_opens_stream(engine):
    m, _, _ = engine
    assert m.play("/audio/kick.wav", volume=0.8, mode="oneshot", pad_id=11,
                  on_complete=None) is True
    assert len(FakeStream.instances) == 1
    assert FakeStream.instances[0].started
    assert m.is_playing(11)


def test_play_adjusts_volume(engine):
    m, mock_sd, _ = engine
    m.play("/audio/kick.wav", volume=0.5, mode="oneshot", pad_id=11, on_complete=None)
    out = np.zeros((3, 1), dtype=np.float32)
    FakeStream.instances[0].callback(out, 3, None, None)
    assert out.max() == pytest.approx(0.5)


def test_pads_play_polyphonically(engine):
    m, _, _ = engine
    m.play("/a.wav", volume=1.0, mode="oneshot", pad_id=11, on_complete=None)
    m.play("/b.wav", volume=1.0, mode="oneshot", pad_id=12, on_complete=None)
    assert m.is_playing(11) and m.is_playing(12)
    assert not FakeStream.instances[0].aborted


def test_stop_pad(engine):
    m, _, _ = engine
    m.play("/audio/kick.wav", volume=1.0, mode="loop", pad_id=11, on_complete=None)
    m.stop(pad_id=11)
    assert FakeStream.instances[0].aborted
    assert not m.is_playing(11)


def test_loop_press_again_stops(engine):
    m, _, _ = engine
    m.play("/a.wav", volume=1.0, mode="loop", pad_id=11, on_complete=None)
    assert m.play("/a.wav", volume=1.0, mode="loop", pad_id=11, on_complete=None) is False
    assert not m.is_playing(11)


def test_retrigger_keeps_new_voice_and_skips_old_callback(engine):
    m, _, _ = engine
    done = []
    m.play("/a.wav", volume=1.0, mode="oneshot", pad_id=11, on_complete=done.append)
    m.play("/a.wav", volume=1.0, mode="oneshot", pad_id=11, on_complete=done.append)
    # La voz vieja terminó (abortada) pero no debe borrar a la nueva
    assert m.is_playing(11)
    assert done == []
    FakeStream.instances[1].finished_callback()
    assert done == [11]
    assert not m.is_playing(11)


def test_device_is_passed_to_stream(engine):
    m, _, _ = engine
    m.play("/a.wav", volume=1.0, mode="oneshot", pad_id=11, on_complete=None,
           device="Built-in Output")
    assert FakeStream.instances[0].kwargs["device"] == "Built-in Output"


def test_decoded_files_are_cached(engine):
    m, _, mock_sf = engine
    m.play("/a.wav", volume=1.0, mode="oneshot", pad_id=11, on_complete=None)
    m.play("/a.wav", volume=1.0, mode="oneshot", pad_id=12, on_complete=None)
    assert mock_sf.read.call_count == 1


def test_play_missing_file_does_not_raise(engine):
    m, _, mock_sf = engine
    mock_sf.read.side_effect = FileNotFoundError
    assert m.play("/no/existe.wav", volume=1.0, mode="oneshot", pad_id=99,
                  on_complete=None) is False
    assert not m.is_playing(99)


def test_voice_loops_over_end():
    with patch("engine.audio_engine.sd") as mock_sd:
        mock_sd.OutputStream = FakeStream
        data = np.array([[1.0], [2.0]], dtype=np.float32)
        voice = _Voice(data, 44100, loop=True, device=None, on_finished=lambda v: None)
        out = np.zeros((5, 1), dtype=np.float32)
        voice._callback(out, 5, None, None)
        assert out[:, 0].tolist() == [1.0, 2.0, 1.0, 2.0, 1.0]
