import hashlib
import io
import os
import shutil
import stat
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest

from engine import updater
from engine.updater import UpdateError, UpdateInfo


def _release(tag="v1.3.0", assets=None, **extra):
    if assets is None:
        assets = [
            {"name": "Launchpad-Sampler-macOS.zip", "size": 10,
             "browser_download_url": "https://x/mac.zip",
             "digest": "sha256:" + "a" * 64},
            {"name": "Launchpad-Sampler-Windows.zip", "size": 20,
             "browser_download_url": "https://x/win.zip"},
        ]
    return {"tag_name": tag, "body": "notas", "html_url": "https://x/rel",
            "assets": assets, **extra}


# ── Versiones ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,expected", [
    ("v1.2.0", (1, 2, 0)), ("1.2", (1, 2, 0)), ("v2.0.10-beta", (2, 0, 10)),
])
def test_parse_version(text, expected):
    assert updater.parse_version(text) == expected


def test_is_newer_compares_numerically():
    assert updater.is_newer("v1.10.0", "1.9.0")
    assert not updater.is_newer("v1.2.0", "1.2.0")
    assert not updater.is_newer("v1.1.0", "1.2.0")


def test_parse_version_rejects_garbage():
    with pytest.raises(ValueError):
        updater.parse_version("latest")


# ── Comprobación ───────────────────────────────────────────────────────

def test_check_returns_none_when_up_to_date():
    with patch.object(updater, "fetch_latest_release", return_value=_release("v1.2.0")):
        assert updater.check_for_update("1.2.0", platform="darwin") is None


def test_check_finds_platform_asset():
    with patch.object(updater, "fetch_latest_release", return_value=_release()):
        info = updater.check_for_update("1.2.0", platform="darwin")
    assert info.version == "1.3.0"
    assert info.asset_url == "https://x/mac.zip"
    assert info.sha256 == "a" * 64

    with patch.object(updater, "fetch_latest_release", return_value=_release()):
        info = updater.check_for_update("1.2.0", platform="win32")
    assert info.asset_name == "Launchpad-Sampler-Windows.zip"
    assert info.sha256 is None


def test_check_errors_when_asset_missing():
    rel = _release(assets=[{"name": "otro.zip", "browser_download_url": "x"}])
    with patch.object(updater, "fetch_latest_release", return_value=rel):
        with pytest.raises(UpdateError):
            updater.check_for_update("1.2.0", platform="darwin")


def test_check_ignores_prereleases():
    with patch.object(updater, "fetch_latest_release",
                      return_value=_release(prerelease=True)):
        assert updater.check_for_update("1.2.0", platform="darwin") is None


def test_fetch_maps_network_errors():
    import urllib.error
    with patch.object(updater, "_open", side_effect=urllib.error.URLError("x")):
        with pytest.raises(UpdateError, match="conectar"):
            updater.fetch_latest_release()


# ── Descarga ───────────────────────────────────────────────────────────

class _FakeResponse(io.BytesIO):
    def __init__(self, data):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def _info(data: bytes, sha=True, size=None):
    return UpdateInfo(
        version="1.3.0", tag="v1.3.0", notes="", html_url="",
        asset_name="pkg.zip", asset_url="https://x/pkg.zip",
        asset_size=len(data) if size is None else size,
        sha256=hashlib.sha256(data).hexdigest() if sha else None,
    )


def test_download_verifies_sha256(tmp_path):
    data = b"x" * 1000
    progress = []
    with patch.object(updater, "_open", return_value=_FakeResponse(data)):
        path = updater.download(_info(data), tmp_path,
                                progress=lambda d, t: progress.append((d, t)))
    assert path.read_bytes() == data
    assert progress[-1] == (1000, 1000)


def test_download_rejects_bad_hash(tmp_path):
    data = b"x" * 10
    info = _info(data)
    info.sha256 = "0" * 64
    with patch.object(updater, "_open", return_value=_FakeResponse(data)):
        with pytest.raises(UpdateError, match="SHA-256"):
            updater.download(info, tmp_path)
    assert not (tmp_path / "pkg.zip").exists()


def test_download_rejects_incomplete(tmp_path):
    data = b"x" * 10
    with patch.object(updater, "_open", return_value=_FakeResponse(data)):
        with pytest.raises(UpdateError, match="incompleta"):
            updater.download(_info(data, sha=False, size=50), tmp_path)


def test_download_can_be_cancelled(tmp_path):
    cancel = threading.Event()
    cancel.set()
    with patch.object(updater, "_open", return_value=_FakeResponse(b"x")):
        with pytest.raises(UpdateError, match="cancelada"):
            updater.download(_info(b"x"), tmp_path, cancel=cancel)


# ── Instalación ────────────────────────────────────────────────────────

def test_installed_app_path_from_source_is_none():
    assert updater.installed_app_path() is None


def test_installed_app_path_frozen_mac(monkeypatch, tmp_path):
    exe = tmp_path / "Launchpad Sampler.app" / "Contents" / "MacOS" / "Launchpad Sampler"
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    assert updater.installed_app_path("darwin") == (tmp_path / "Launchpad Sampler.app").resolve()


def test_installed_app_path_frozen_windows(monkeypatch, tmp_path):
    exe = tmp_path / "Launchpad Sampler.exe"
    exe.write_text("")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    assert updater.installed_app_path("win32") == exe.resolve()


def test_extract_windows_zip(tmp_path):
    zpath = tmp_path / "w.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("Launchpad Sampler.exe", b"MZ")
    app = updater.extract(zpath, tmp_path / "out", platform="win32")
    assert app.name == "Launchpad Sampler.exe"
    assert app.read_bytes() == b"MZ"


def test_extract_blocks_path_traversal(tmp_path):
    zpath = tmp_path / "evil.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("../../fuera.exe", b"x")
    with pytest.raises(UpdateError, match="inválidas"):
        updater.extract(zpath, tmp_path / "out", platform="win32")


def test_extract_bad_zip(tmp_path):
    zpath = tmp_path / "bad.zip"
    zpath.write_bytes(b"no es un zip")
    with pytest.raises(UpdateError, match="dañado"):
        updater.extract(zpath, tmp_path / "out", platform="win32")


def test_windows_script_quotes_paths():
    content, ext = updater.build_replace_script(
        Path("C:/tmp/new.exe"), Path("C:/Users/O'Neil/Launchpad Sampler.exe"),
        pids=[1234, 99], platform="win32", work_dir=Path("C:/tmp/work"),
    )
    assert ext == ".ps1"
    assert "Wait-Process -Id 1234" in content
    assert "Wait-Process -Id 99" in content
    assert str(Path("C:/tmp/work")) in content
    expected = str(Path("C:/Users/O'Neil/Launchpad Sampler.exe")).replace("'", "''")
    assert f"'{expected}'" in content
    assert "Start-Process -FilePath $dest" in content


@pytest.mark.skipif(sys.platform == "win32", reason="requiere bash")
def test_mac_script_replaces_app_and_relaunches(tmp_path):
    """Ejecuta el script real de macOS sobre una instalación simulada."""
    installed = tmp_path / "Apps" / "Launchpad Sampler's.app"
    (installed / "Contents").mkdir(parents=True)
    (installed / "Contents" / "version").write_text("1.2.0")
    new_app = tmp_path / "work" / "nueva" / "Launchpad Sampler.app"
    (new_app / "Contents").mkdir(parents=True)
    (new_app / "Contents" / "version").write_text("1.3.0")

    # Stubs de `open` y `xattr` (solo existen en macOS)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    opened = tmp_path / "opened.txt"
    (bin_dir / "open").write_text(f'#!/bin/bash\necho "$1" > "{opened}"\n')
    (bin_dir / "xattr").write_text("#!/bin/bash\nexit 0\n")
    for f in bin_dir.iterdir():
        f.chmod(f.stat().st_mode | stat.S_IEXEC)

    # PID de un proceso que ya terminó
    proc = subprocess.Popen(["true"])
    proc.wait()

    content, ext = updater.build_replace_script(
        new_app, installed, [proc.pid], "darwin", work_dir=new_app.parent.parent
    )
    script = tmp_path / f"replace{ext}"
    script.write_text(content)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    subprocess.run(["/bin/bash", str(script)], check=True, env=env, timeout=30)

    assert (installed / "Contents" / "version").read_text() == "1.3.0"
    assert not new_app.exists()
    assert not new_app.parent.parent.exists()  # temporales borrados
    assert not script.exists()
    assert not installed.with_name(installed.name + ".old").exists()
    assert opened.read_text().strip() == str(installed)


# En Windows se usa el mismo intérprete que la app (Windows PowerShell 5.1)
PWSH = os.environ.get("PWSH") or (
    shutil.which("powershell") if sys.platform == "win32" else shutil.which("pwsh")
)
ON_WINDOWS = sys.platform == "win32"


def _fake_app(path: Path, label: str, marker: Path) -> None:
    """Crea una 'app' ejecutable. En Windows copia un .exe real del
    sistema (Start-Process necesita un ejecutable válido)."""
    if ON_WINDOWS:
        system32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
        src = system32 / ("hostname.exe" if label == "nueva" else "whoami.exe")
        shutil.copyfile(src, path)
    else:
        path.write_text(f'#!/bin/sh\necho {label} > "{marker}"\n')
        path.chmod(0o755)


def _is(path: Path, label: str, marker: Path) -> bool:
    if ON_WINDOWS:
        system32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
        src = system32 / ("hostname.exe" if label == "nueva" else "whoami.exe")
        return path.read_bytes() == src.read_bytes()
    return label in path.read_text()


def _run_windows_script(tmp_path, make_new=True, stale_backup=False):
    """Ejecuta el script .ps1 real sobre una instalación simulada con
    rutas con espacios, acentos y apóstrofo."""
    marker = tmp_path / "lanzada.txt"
    apps = tmp_path / "Programas de Martín"
    apps.mkdir()
    installed = apps / "Launchpad Sampler's.exe"
    _fake_app(installed, "vieja", marker)
    work = tmp_path / "trabajo"
    new_app = work / "nueva" / "Launchpad Sampler.exe"
    if make_new:
        new_app.parent.mkdir(parents=True)
        _fake_app(new_app, "nueva", marker)
    if stale_backup:
        # Un respaldo de una actualización anterior que no se puede borrar
        # (Remove-Item sin -Recurse falla con una carpeta no vacía)
        stale = installed.with_name(installed.name + ".old")
        stale.mkdir()
        (stale / "trabado").write_text("x")
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    content, ext = updater.build_replace_script(
        new_app, installed, [proc.pid], "win32", work_dir=work,
        log_path=tmp_path / "update.log", retry_seconds=30 if make_new else 2,
    )
    script = tmp_path / f"reemplazo{ext}"
    script.write_text(content, encoding="utf-8-sig")
    result = subprocess.run(
        [PWSH, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
        timeout=90, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    if not ON_WINDOWS:
        for _ in range(50):  # Start-Process no espera
            if marker.exists() and marker.read_text().strip():
                break
            time.sleep(0.1)
    return installed, new_app, work, script, marker


@pytest.mark.skipif(not PWSH, reason="requiere PowerShell")
def test_windows_script_replaces_exe_and_relaunches(tmp_path):
    installed, new_app, work, script, marker = _run_windows_script(tmp_path)
    assert _is(installed, "nueva", marker)
    assert not new_app.exists()
    assert not installed.with_name(installed.name + ".old").exists()
    assert not work.exists()
    assert not script.exists()
    if not ON_WINDOWS:
        assert marker.read_text().strip() == "nueva"


@pytest.mark.skipif(not PWSH, reason="requiere PowerShell")
def test_windows_script_keeps_old_app_if_replace_fails(tmp_path):
    # Sin app nueva: cada intento falla; la vieja tiene que quedar intacta
    installed, new_app, work, script, marker = _run_windows_script(tmp_path, make_new=False)
    assert _is(installed, "vieja", marker)
    assert not installed.with_name(installed.name + ".old").exists()
    assert not installed.with_name(installed.name + ".new").exists()
    assert work.exists() or not new_app.exists()  # no borra lo descargado
    log = (tmp_path / "update.log").read_text(encoding="utf-8-sig")
    assert "ERROR: no se pudo reemplazar" in log
    if not ON_WINDOWS:
        assert marker.read_text().strip() == "vieja"


def test_processes_to_wait_includes_onefile_launcher(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "_MEI123"), raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "app" / "X.exe"))
    assert updater.processes_to_wait() == [os.getpid(), os.getppid()]


def test_processes_to_wait_from_source():
    assert updater.processes_to_wait() == [os.getpid()]


def test_can_replace_writable_dir(tmp_path):
    exe = tmp_path / "X.exe"
    exe.write_text("")
    assert updater.can_replace(exe)


def test_can_replace_missing_dir(tmp_path):
    assert not updater.can_replace(tmp_path / "no-existe" / "X.exe")


def test_pick_newest_release_ignores_latest_flag_order():
    releases = [  # GitHub los ordena por fecha: un relanzamiento de v1.3.0 queda primero
        {"tag_name": "v1.3.0"}, {"tag_name": "v1.4.1"},
        {"tag_name": "v1.5.0", "prerelease": True}, {"tag_name": "v9.0.0", "draft": True},
        {"tag_name": "nightly"}, {"tag_name": "v1.4.0"},
    ]
    assert updater.pick_newest_release(releases)["tag_name"] == "v1.4.1"


def test_fetch_latest_release_uses_release_list():
    import json
    payload = json.dumps([{"tag_name": "v1.3.0"}, {"tag_name": "v1.4.1"}]).encode()
    with patch.object(updater, "_open", return_value=_FakeResponse(payload)) as op:
        assert updater.fetch_latest_release()["tag_name"] == "v1.4.1"
    assert "/releases?" in op.call_args.args[0]


def test_fetch_latest_release_without_releases():
    with patch.object(updater, "_open", return_value=_FakeResponse(b"[]")):
        with pytest.raises(UpdateError, match="No hay releases"):
            updater.fetch_latest_release()


def test_translocated_app_resolves_original(monkeypatch, tmp_path):
    original = tmp_path / "Downloads" / "Launchpad Sampler.app"
    original.mkdir(parents=True)
    trans = tmp_path / "private/var/folders/gz/T/AppTranslocation/ABC/d/Launchpad Sampler.app"
    exe = trans / "Contents" / "MacOS" / "Launchpad Sampler"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(updater, "translocation_original", lambda p: original)
    assert updater.installed_app_path("darwin") == original


def test_translocated_app_unresolved_cannot_replace(monkeypatch, tmp_path):
    trans = tmp_path / "AppTranslocation" / "ABC" / "d" / "Launchpad Sampler.app"
    exe = trans / "Contents" / "MacOS" / "Launchpad Sampler"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    monkeypatch.setattr(updater, "translocation_original", lambda p: None)
    app = updater.installed_app_path("darwin")
    assert updater.is_translocated(app)
    # aunque la carpeta sea escribible, una app translocada no se reemplaza
    assert not updater.can_replace(app)


def test_translocation_original_off_mac_is_none(tmp_path):
    if sys.platform == "darwin":
        pytest.skip("solo fuera de macOS")
    assert updater.translocation_original(tmp_path / "X.app") is None



@pytest.mark.skipif(not PWSH, reason="requiere PowerShell")
def test_windows_script_survives_stale_backup(tmp_path):
    installed, new_app, work, script, marker = _run_windows_script(
        tmp_path, stale_backup=True)
    assert _is(installed, "nueva", marker)
    leftovers = [p.name for p in installed.parent.iterdir()
                 if p.name.startswith(installed.name + ".old-")]
    assert leftovers == []
    assert "Reemplazo terminado" in (tmp_path / "update.log").read_text(encoding="utf-8-sig")


def _pending(tmp_path, installed, new_app):
    state = tmp_path / "estado"
    log = updater.record_pending("1.6.2", installed, new_app, base=state)
    return state, log


def test_update_result_ok_when_version_is_new(tmp_path):
    installed = tmp_path / "X.exe"
    installed.write_text("")
    state, _ = _pending(tmp_path, installed, tmp_path / "nueva.exe")
    result = updater.take_update_result("1.6.2", installed, base=state)
    assert result.ok and result.version == "1.6.2"
    assert updater.take_update_result("1.6.2", installed, base=state) is None  # una sola vez


def test_update_result_reports_failure_with_reason_and_download(tmp_path):
    installed = tmp_path / "X.exe"
    installed.write_text("")
    new_app = tmp_path / "trabajo" / "X.exe"
    new_app.parent.mkdir()
    new_app.write_text("")
    state, log = _pending(tmp_path, installed, new_app)
    log.write_text(
        "2026-12-31 10:00:00 Reintentando: El proceso no tiene acceso al archivo\n"
        "2026-12-31 10:03:00 ERROR: no se pudo reemplazar: El proceso no tiene acceso al archivo\n",
        encoding="utf-8-sig")
    result = updater.take_update_result("1.6.1", installed, base=state)
    assert not result.ok
    assert result.error == "no se pudo reemplazar: El proceso no tiene acceso al archivo"
    assert result.new_app == new_app


def test_update_result_ignores_other_installation(tmp_path):
    installed = tmp_path / "X.exe"
    state, _ = _pending(tmp_path, installed, tmp_path / "n.exe")
    assert updater.take_update_result("1.0.0", tmp_path / "otra.exe", base=state) is None
    assert updater.take_update_result("1.0.0", installed, base=tmp_path / "nada") is None
