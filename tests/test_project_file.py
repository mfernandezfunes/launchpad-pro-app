import json
import pytest
from pathlib import Path
from models.project import PadConfig, Bank, Settings, Project
from config.project_file import save_project, load_project


@pytest.fixture
def project_with_pads():
    p = Project.new()
    p.banks[0].pads[11] = PadConfig(audio_file="/audio/kick.wav", color=3)
    p.banks[0].pads[12] = PadConfig(audio_file="/audio/snare.wav", color=5)
    return p


def test_save_and_load_roundtrip(tmp_path, project_with_pads):
    path = tmp_path / "test.lpsampler"
    save_project(project_with_pads, path)
    loaded = load_project(path)
    assert loaded.banks[0].name == "Banco 1"
    assert loaded.banks[0].pads[11].audio_file == "/audio/kick.wav"
    assert loaded.banks[0].pads[11].color == 3
    assert loaded.settings.volume == pytest.approx(0.8)
    assert loaded.settings.play_mode == "oneshot"


def test_file_is_valid_json(tmp_path, project_with_pads):
    path = tmp_path / "test.lpsampler"
    save_project(project_with_pads, path)
    content = json.loads(path.read_text())
    assert "banks" in content
    assert "settings" in content


def test_load_missing_file_raises_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_project(tmp_path / "missing.lpsampler")


def test_multiple_banks_roundtrip(tmp_path):
    p = Project.new()
    p.banks.append(Bank(name="B"))
    p.banks[1].pads[21] = PadConfig(audio_file="/audio/hihat.wav", color=9)
    path = tmp_path / "test.lpsampler"
    save_project(p, path)
    loaded = load_project(path)
    assert len(loaded.banks) == 2
    assert loaded.banks[1].pads[21].audio_file == "/audio/hihat.wav"


def test_load_clamps_invalid_active_bank(tmp_path):
    import json
    from config.project_file import load_project
    path = tmp_path / "p.lpsampler"
    path.write_text(json.dumps({
        "active_bank_index": 5,
        "banks": [{"name": "A", "pads": {}}],
        "settings": {"midi_input": "", "midi_output": "", "audio_output": "",
                     "volume": 3, "play_mode": "loop"},
    }), encoding="utf-8")
    loaded = load_project(path)
    assert loaded.active_bank_index == 0
    assert loaded.settings.volume == 1.0


def test_non_ascii_paths_roundtrip(tmp_path):
    from config.project_file import save_project, load_project
    from models.project import Project, PadConfig
    p = Project.new()
    p.banks[0].pads[11] = PadConfig(audio_file="/música/años/ñandú.wav", color=5)
    path = tmp_path / "p.lpsampler"
    save_project(p, path)
    assert load_project(path).banks[0].pads[11].audio_file == "/música/años/ñandú.wav"


def test_old_letter_bank_names_become_banco_n(tmp_path):
    from config.project_file import load_project, save_project
    from models.project import Bank, Project
    p = Project.new()
    p.banks = [Bank(name="A"), Bank(name="Batería"), Bank(name="C")]
    path = tmp_path / "viejo.lpsampler"
    save_project(p, path)
    loaded = load_project(path)
    # A y C eran nombres por defecto; "Batería" lo puso el usuario
    assert [b.name for b in loaded.banks] == ["Banco 1", "Batería", "Banco 3"]
