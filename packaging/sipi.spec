# -*- mode: python ; coding: utf-8 -*-
# PyInstaller tarifi:  python -m PyInstaller --noconfirm --clean packaging/sipi.spec
# Cikti: dist/altium-sipi/ icinde sipi.exe (konsol) ve SIPI-Panel.exe (pencere).
# Not: PyInstaller capraz derleme yapmaz; Windows exe'si Windows'ta uretilir
# (EXE_YAP.bat ya da .github/workflows/windows-exe.yml).
import os
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = os.path.dirname(SPECPATH)

hidden = (
    collect_submodules("sipi")
    + collect_submodules("uvicorn")
    + collect_submodules("watchdog.observers")
    + collect_submodules("skrf", filter=lambda m: ".tests" not in m and "notebook" not in m)
    # scikit-rf bazi scipy modullerini fonksiyon icinde (gec) yukler; PyInstaller
    # bunlari kendiliginden goremez.
    + ["scipy.signal", "scipy.interpolate", "scipy.special", "scipy.sparse.linalg",
       "scipy.optimize", "scipy.integrate", "scipy.linalg", "scipy.fft"]
)
datas = collect_data_files("skrf")

a = Analysis(
    [os.path.join(SPECPATH, "entry.py")],
    pathex=[ROOT],
    hiddenimports=hidden,
    datas=datas,
    excludes=["tkinter", "matplotlib", "pytest", "IPython", "notebook", "pandas"],
    noarchive=False,
)
pyz = PYZ(a.pure)

cli = EXE(pyz, a.scripts, [], exclude_binaries=True, name="sipi", console=True,
          upx=False)
panel = EXE(pyz, a.scripts, [], exclude_binaries=True, name="SIPI-Panel", console=False,
            upx=False)

coll = COLLECT(cli, panel, a.binaries, a.datas, upx=False, name="altium-sipi")
