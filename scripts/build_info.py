"""Datos de versión para el build (los usa launchpad-sampler.spec y CI).

Lee la versión de config/version.py sin importar la app, para que la
versión del ejecutable salga de la misma única fuente.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_NAME = "Launchpad Sampler"
COMPANY = "mfernandezfunes"


def read_version() -> str:
    text = (ROOT / "config" / "version.py").read_text(encoding="utf-8")
    m = re.search(r'^__version__\s*=\s*"([^"]+)"', text, re.MULTILINE)
    if not m:
        raise RuntimeError("No se encontró __version__ en config/version.py")
    return m.group(1)


def version_tuple(version: str) -> tuple[int, int, int, int]:
    parts = [int(p) for p in re.findall(r"\d+", version)[:4]]
    return tuple(parts + [0] * (4 - len(parts)))  # type: ignore[return-value]


def windows_version_info(version: str):
    """Recurso de versión del .exe (Propiedades → Detalles en Windows)."""
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo, StringFileInfo, StringStruct, StringTable,
        VarFileInfo, VarStruct, VSVersionInfo,
    )
    nums = version_tuple(version)
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=nums, prodvers=nums),
        kids=[
            StringFileInfo([
                StringTable("040904B0", [
                    StringStruct("CompanyName", COMPANY),
                    StringStruct("FileDescription", APP_NAME),
                    StringStruct("FileVersion", version),
                    StringStruct("InternalName", APP_NAME),
                    StringStruct("OriginalFilename", f"{APP_NAME}.exe"),
                    StringStruct("ProductName", APP_NAME),
                    StringStruct("ProductVersion", version),
                ]),
            ]),
            VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
        ],
    )


def check_tag(tag: str) -> None:
    """Falla si el tag del release no coincide con config/version.py."""
    version = read_version()
    if tag.lstrip("v") != version:
        sys.exit(
            f"El tag {tag!r} no coincide con config/version.py ({version!r}). "
            "Actualizá __version__ antes de publicar: si no, la app instalada "
            "se creería más vieja y ofrecería actualizar para siempre."
        )
    print(f"Versión OK: {tag} == {version}")


if __name__ == "__main__":
    # Uso: python scripts/build_info.py --check-tag v1.3.0
    #      python scripts/build_info.py            → imprime la versión
    if len(sys.argv) == 3 and sys.argv[1] == "--check-tag":
        check_tag(sys.argv[2])
    else:
        print(read_version())
