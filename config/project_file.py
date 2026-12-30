from __future__ import annotations
import json
from pathlib import Path
from models.project import PadConfig, Bank, Settings, Project


def save_project(project: Project, path: Path) -> None:
    data = {
        "active_bank_index": project.active_bank_index,
        "banks": [
            {
                "name": bank.name,
                "pads": {
                    str(note): {"audio_file": pad.audio_file, "color": pad.color}
                    for note, pad in bank.pads.items()
                },
            }
            for bank in project.banks
        ],
        "settings": {
            "midi_input": project.settings.midi_input,
            "midi_output": project.settings.midi_output,
            "audio_output": project.settings.audio_output,
            "volume": project.settings.volume,
            "play_mode": project.settings.play_mode,
        },
    }
    path = Path(path)
    # Escritura atómica: si falla a mitad, no se pierde el archivo anterior
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def load_project(path: Path) -> Project:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    banks = [
        Bank(
            name=b["name"],
            pads={
                int(note): PadConfig(
                    audio_file=pad["audio_file"],
                    color=pad["color"],
                )
                for note, pad in b["pads"].items()
            },
        )
        for b in data["banks"]
    ]
    s = data["settings"]
    settings = Settings(
        midi_input=s.get("midi_input", ""),
        midi_output=s.get("midi_output", ""),
        audio_output=s.get("audio_output", ""),
        volume=max(0.0, min(1.0, float(s.get("volume", 0.8)))),
        play_mode=s.get("play_mode", "oneshot"),
    )
    if not banks:
        raise ValueError("El proyecto no contiene bancos")
    _rename_letter_banks(banks)
    active = data.get("active_bank_index", 0)
    if not isinstance(active, int) or not 0 <= active < len(banks):
        active = 0
    return Project(banks=banks, settings=settings, active_bank_index=active)


def _rename_letter_banks(banks: list[Bank]) -> None:
    """Hasta la v1.5 los bancos se llamaban A-H por defecto. Ahora llevan el
    número del botón del Launchpad que los elige: "Banco 1", "Banco 2"...
    Los nombres puestos a mano no se tocan."""
    used = {b.name for b in banks}
    for i, bank in enumerate(banks):
        new = f"Banco {i + 1}"
        if len(bank.name) == 1 and bank.name in "ABCDEFGH" and new not in used:
            bank.name = new
            used.add(new)
