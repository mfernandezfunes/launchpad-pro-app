# -*- mode: python ; coding: utf-8 -*-
import os
import sys

sys.path.insert(0, os.path.join(SPECPATH, 'scripts'))
from build_info import APP_NAME, read_version, windows_version_info

VERSION = read_version()

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=['sounddevice', 'soundfile', 'rtmidi', '_sounddevice_data', '_soundfile_data', 'certifi'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Launchpad Sampler',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/icon.ico' if sys.platform == 'win32' else None,
    version=windows_version_info(VERSION) if sys.platform == 'win32' else None,
)

if sys.platform == 'darwin':
    app = BUNDLE(
        exe,
        name='Launchpad Sampler.app',
        icon='assets/icon.icns',
        bundle_identifier='com.mfernandezfunes.launchpad-sampler',
        version=VERSION,  # CFBundleShortVersionString
        info_plist={
            'CFBundleVersion': VERSION,
            'CFBundleName': APP_NAME,
            'NSHighResolutionCapable': True,
        },
    )
