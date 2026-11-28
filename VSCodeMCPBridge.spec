# PyInstaller one-folder build for the Windows manager.
from pathlib import Path

project_root = Path(SPECPATH)

a = Analysis(
    [str(project_root / "run_manager.py")],
    pathex=[str(project_root)],
    binaries=[],
    datas=[
        (str(project_root / "assets" / "app.ico"), "assets"),
        # The tunnel-client starts this file as a standalone Python script.
        # It must exist on disk beside the bundled bridge_manager package;
        # collecting it as a Python import would place it inside the PYZ archive.
        (str(project_root / "bridge_manager" / "mcp_launcher.py"), "bridge_manager"),
    ],
    hiddenimports=[
        "pystray._win32",
        "PIL.Image",
        "PIL._tkinter_finder",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "IPython", "notebook"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="VSCodeMCPBridge",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    icon=str(project_root / "assets" / "app.ico"),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    name="VSCodeMCPBridge",
)
