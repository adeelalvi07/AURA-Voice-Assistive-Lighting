# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all, collect_data_files, copy_metadata

datas = [
    ("Dashboard/dashboard.py", "Dashboard"),
    ("Dashboard/.streamlit/config.toml", "Dashboard/.streamlit"),
    ("Arduino/Voice_Assistive_System/Voice_Assistive_System.ino", "Arduino/Voice_Assistive_System"),
]
binaries = []
hiddenimports = [
    "API",
    "API.main",
    "Python",
    "Python.main",
    "Python.database",
    "sqlite3",
    "serial",
    "serial.tools",
    "serial.tools.list_ports",
    "uvicorn",
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "streamlit.web.cli",
    "streamlit.runtime.scriptrunner.magic_funcs",
    "tkinter",
    "tkinter.ttk",
    "tkinter.scrolledtext",
]

for pkg in ("streamlit", "faster_whisper", "ctranslate2", "onnxruntime", "sounddevice", "plotly"):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(pkg)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

for pkg in ("altair", "pydeck"):
    datas += collect_data_files(pkg)

for pkg in (
    "streamlit",
    "faster-whisper",
    "huggingface-hub",
    "tokenizers",
    "tqdm",
    "requests",
    "packaging",
    "numpy",
    "pandas",
    "pyarrow",
    "fastapi",
    "uvicorn",
    "pydantic",
    "starlette",
    "click",
    "pillow",
    "plotly",
    "altair",
    "pydeck",
):
    datas += copy_metadata(pkg)

a = Analysis(
    ["aura_launcher.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["IPython", "ipykernel", "jupyter_client", "jupyter_core", "debugpy"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AURA",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="AURA",
)
