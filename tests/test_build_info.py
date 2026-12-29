import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build_info  # noqa: E402
from config.version import __version__  # noqa: E402


def test_read_version_matches_app():
    assert build_info.read_version() == __version__


def test_version_tuple_pads_to_four():
    assert build_info.version_tuple("1.3.0") == (1, 3, 0, 0)
    assert build_info.version_tuple("2.10") == (2, 10, 0, 0)


def _check(tag):
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_info.py"), "--check-tag", tag],
        capture_output=True, text=True,
    )


def test_check_tag_accepts_matching_tag():
    assert _check(f"v{__version__}").returncode == 0


def test_check_tag_rejects_mismatch():
    result = _check("v99.0.0")
    assert result.returncode != 0
    assert "no coincide" in result.stderr


@pytest.mark.skipif(sys.platform != "win32", reason="versioninfo de PyInstaller solo carga en Windows")
def test_windows_version_info_serializes():
    pytest.importorskip("PyInstaller")
    vi = build_info.windows_version_info(__version__)
    assert len(vi.toRaw()) > 0
    assert __version__ in str(vi)
