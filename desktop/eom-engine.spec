# PyInstaller: модуль расчёта папкой, без распаковки во временную папку при запуске.
#   pyinstaller desktop/eom-engine.spec --noconfirm
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).parent

datas = collect_data_files("ezdxf") + collect_data_files("docx") + [
    (str(ROOT / "eom_core/tables/*.json"), "eom_core/tables"),
    (str(ROOT / "eom_engine/example.json"), "eom_engine"),
]
a = Analysis(
    [str(ROOT / "desktop/engine_entry.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=["openpyxl.cell._writer"],
    excludes=["matplotlib", "tkinter", "pytest", "scipy", "pandas", "PIL", "eom_engine.devserver"],
)
exe = EXE(PYZ(a.pure), a.scripts, [], exclude_binaries=True, name="eom-engine", console=True, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="engine", upx=False)
