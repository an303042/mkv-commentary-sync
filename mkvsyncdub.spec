# -*- mode: python ; coding: utf-8 -*-
#
# Build:  pyinstaller mkvsyncdub.spec
# Output: Windows  dist/mkvsyncdub.exe                (single file)
#         Linux    dist/mkvsyncdub                    (single file)
#         macOS    dist/MKV Commentary Sync.app       (app bundle)
#
# console=False  →  no console window for GUI launches.
# On Windows, CLI mode allocates its own console window at runtime via AllocConsole().

from pathlib import Path
import os
import re
import sys

project_root = Path.cwd()
icons_dir = project_root / "assets" / "icons"
# Only the window icon is needed at runtime (core/app_assets.py prefers the PNG).
# The .ico/.icns files are used at build time for the executable / app icon.
runtime_icon = icons_dir / "app_icon.png"
icon_datas = [(str(runtime_icon), "assets/icons")] if runtime_icon.is_file() else []

# Version for the macOS app's Info.plist: taken from a release tag like v1.3.2.
_tag = os.environ.get("GITHUB_REF_NAME", "")
app_version = _tag[1:] if re.fullmatch(r"v\d+(\.\d+)*", _tag) else "0.0.0"

if sys.platform == "win32":
    build_icon = icons_dir / "app_icon.ico"
elif sys.platform == "darwin":
    build_icon = icons_dir / "app_icon.icns"
else:
    build_icon = None

build_icon = str(build_icon) if build_icon and build_icon.is_file() else None

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=[],
    datas=icon_datas,
    hiddenimports=[
        "numpy",
        "rich",
        "rich.console",
        "rich.table",
        "core.detect_offset",
        "core.mux",
        "core.track_utils",
        "core.downloader",
        "gui.main_window",
        "gui.worker",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Never needed at runtime; excluded so a stray install can't bloat the build.
    excludes=["scipy", "tkinter", "PySide6.QtNetwork"],
    noarchive=False,
)

# Qt files the app never uses (it's an English-only QtWidgets app that draws no
# 3D, makes no Qt network calls and loads only PNG/ICO images). Matched on the
# bundled path so the same rules work for Windows, macOS and Linux builds.
_UNUSED_QT = (
    "opengl32sw",                   # software OpenGL fallback (~20 MB)
    "/translations/",               # Qt's own UI translations
    "qt6network", "qtnetwork",      # Qt networking (downloads use urllib)
    "/plugins/tls/",
    "/plugins/networkinformation/",
    "qdirect2d",                    # alternative Windows renderer
    "qtuiotouchplugin",
    "qt6svg", "/plugins/iconengines/qsvgicon", "/plugins/iconengines/libqsvgicon",
    "/plugins/imageformats/qsvg", "/plugins/imageformats/libqsvg",
) + tuple(
    f"/plugins/imageformats/{fmt}"
    for fmt in ("qwebp", "libqwebp", "qtiff", "libqtiff", "qjpeg", "libqjpeg",
                "qgif", "libqgif", "qwbmp", "libqwbmp", "qtga", "libqtga",
                "qicns", "libqicns")
)


def _keep(entry):
    path = "/" + entry[0].replace("\\", "/").lower()
    return not (path.startswith("/pyside6/") and any(p in path for p in _UNUSED_QT))


a.binaries = [e for e in a.binaries if _keep(e)]
a.datas = [e for e in a.datas if _keep(e)]

pyz = PYZ(a.pure)

if sys.platform == "darwin":
    # A proper .app bundle (onedir inside, as PyInstaller recommends for .app):
    # double-clickable from Finder, has the app icon, and keeps its executable
    # bit when the release workflow zips it.
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="mkvsyncdub",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        icon=build_icon,
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        name="mkvsyncdub",
    )
    app = BUNDLE(
        coll,
        name="MKV Commentary Sync.app",
        icon=build_icon,
        bundle_identifier="io.github.an303042.mkvsyncdub",
        version=app_version,
        info_plist={
            "CFBundleDisplayName": "MKV Commentary Sync",
            "NSHighResolutionCapable": True,
            # Follow the system light/dark appearance.
            "NSRequiresAquaSystemAppearance": False,
        },
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.zipfiles,
        a.datas,
        [],
        name="mkvsyncdub",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,  # UPX isn't installed on the CI runners and trips antivirus
        upx_exclude=[],
        runtime_tmpdir=None,
        console=False,
        icon=build_icon,
    )
