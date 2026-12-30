# PyInstaller recipe, run by build.py: one folder holding the desktop app and the CLI, which
# share their libraries. A folder rather than a single exe: it starts faster, and Qt's DLLs stay
# separate, replaceable files, as its LGPL licence asks.
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, copy_metadata

HERE = Path(SPECPATH)
GENERATED = HERE.parent / "build" / "generated"  # the icon and version files, from build.py

# Qt extras a widgets app painted in software never loads.
UNUSED = ("opengl32sw.dll", "translations", "Qt6Quick", "Qt6Qml", "Qt6Pdf", "Qt6VirtualKeyboard")


def is_used(entry):
    return not any(name in entry[0] for name in UNUSED)


def program(script, name, console):
    analysis = Analysis(
        [str(HERE / script)],
        pathex=[str(HERE.parent / "src")],
        # The icons, and the metadata that desk_rain.__version__ reads.
        datas=collect_data_files("desk_rain") + copy_metadata("desk-rain"),
        excludes=["tkinter"],
    )
    exe = EXE(
        PYZ(analysis.pure),
        analysis.scripts,
        exclude_binaries=True,
        name=name,
        console=console,
        icon=str(GENERATED / "desk-rain.ico"),
        version=str(GENERATED / f"{name}-version.txt"),
        upx=False,  # compressed exes set off virus scanners
    )
    return exe, [e for e in analysis.binaries if is_used(e)], [e for e in analysis.datas if is_used(e)]


gui = program("gui_entry.py", "desk-rain-gui", console=False)
cli = program("cli_entry.py", "desk-rain", console=True)
COLLECT(*gui, *cli, name="desk-rain", upx=False)
