"""Builds the Windows release: a portable zip and, when Inno Setup is available, an installer.

    uv run --group package python installer/build.py

Everything lands in ``dist/``. The packaged programs are started before anything is archived,
so a bundle with a missing module or file fails here rather than on someone's computer.
"""

import argparse
import ctypes
import os
import shutil
import struct
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from importlib.metadata import distribution, version
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INSTALLER, DIST = ROOT / "installer", ROOT / "dist"
GENERATED = ROOT / "build" / "generated"
BUNDLE = DIST / "desk-rain"
APP_ICON = "partly-cloudy-day"
ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
WINDOW_TIMEOUT_SECONDS = 30
PROGRAMS = {"desk-rain-gui": "desk-rain", "desk-rain": "desk-rain (command line)"}
# Shipped inside the bundle, so their licences go with it.
BUNDLED = [
    "pyside6-essentials",
    "shiboken6",
    "httpx",
    "httpcore",
    "h11",
    "anyio",
    "idna",
    "certifi",
    "platformdirs",
    "rich",
    "pygments",
    "markdown-it-py",
    "mdurl",
    "tomlkit",
]

QT_PACKAGES = ("pyside6-essentials", "shiboken6")
QT_NOTICE = """Qt for Python and the Qt libraries, copyright The Qt Company Ltd. and contributors, are used
under the GNU Lesser General Public License version 3: see licenses/LGPL-3.0.txt and
licenses/GPL-3.0.txt. They are unmodified, and you may replace them: they are the separate files
in _internal/PySide6 and _internal/shiboken6. Source code: https://download.qt.io/official_releases/"""


def ico_file(images: Mapping[int, bytes]) -> bytes:
    """Pure: an .ico holding one PNG per size (0 in the header means 256)."""
    offset = 6 + 16 * len(images)
    header, body = struct.pack("<HHH", 0, 1, len(images)), b""
    for size, png in images.items():
        side = size % 256
        header += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(png), offset + len(body))
        body += png
    return header + body


def version_resource(name: str, description: str, app_version: str) -> str:
    """Pure: the details Windows shows in an exe's Properties, as PyInstaller reads them."""
    numbers = tuple(int(part) for part in app_version.split(".")[:3]) + (0,)
    strings = {
        "FileDescription": description,
        "FileVersion": app_version,
        "ProductName": "desk-rain",
        "ProductVersion": app_version,
        "OriginalFilename": f"{name}.exe",
    }
    table = ", ".join(f"StringStruct({key!r}, {value!r})" for key, value in strings.items())
    return (
        f"VSVersionInfo(ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}), kids=["
        f"StringFileInfo([StringTable('040904B0', [{table}])]),"
        " VarFileInfo([VarStruct('Translation', [1033, 1200])])])"
    )


def render_app_icon() -> bytes:
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QGuiApplication

    from desk_rain.gui.paint_kit import icon_pixmap

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QGuiApplication.instance() or QGuiApplication([])

    def png(size: int) -> bytes:
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        icon_pixmap(APP_ICON, size, 1.0).save(buffer, "PNG")
        return bytes(buffer.data().data())

    images = {size: png(size) for size in ICON_SIZES}
    del app
    return ico_file(images)


def third_party_notices(names: Sequence[str]) -> str:
    """Python's licence, then each bundled package's name, version, licence and licence text."""
    python_licence = (Path(sys.base_prefix) / "LICENSE.txt").read_text(encoding="utf-8")
    sections = [f"Python {sys.version.split()[0]}\n\n{python_licence}"]
    for name in names:
        package = distribution(name)
        metadata = package.metadata
        licence = metadata.get("License-Expression") or metadata.get("License") or "see below"
        if name in QT_PACKAGES:  # their wheels only include Qt's commercial terms
            sections.append(f"{name} {package.version}\nLicence: {licence}\n\n{QT_NOTICE}")
            continue
        texts = [
            package.locate_file(file).read_text(encoding="utf-8", errors="replace")
            for file in package.files or ()
            if ".dist-info" in str(file) and "licen" in str(file).lower() and file.suffix != ".py"
        ]
        sections.append("\n\n".join([f"{name} {package.version}\nLicence: {licence}", *texts]))
    rule = "\n\n" + "=" * 80 + "\n\n"
    return rule.join(sections) + "\n"


def write_generated(app_version: str) -> None:
    GENERATED.mkdir(parents=True, exist_ok=True)
    (GENERATED / "desk-rain.ico").write_bytes(render_app_icon())
    for name, description in PROGRAMS.items():
        text = version_resource(name, description, app_version)
        (GENERATED / f"{name}-version.txt").write_text(text, encoding="utf-8")


def bundle() -> None:
    command = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level=WARN"]
    paths = ["--distpath", str(DIST), "--workpath", str(ROOT / "build")]
    subprocess.run([*command, *paths, str(INSTALLER / "desk-rain.spec")], check=True)
    notices = third_party_notices(BUNDLED)
    (BUNDLE / "THIRD-PARTY-NOTICES.txt").write_text(notices, encoding="utf-8")
    shutil.copytree(INSTALLER / "licenses", BUNDLE / "licenses", dirs_exist_ok=True)


def window_titles(pid: int) -> list[str]:
    """The titles of a process's visible windows."""
    user32 = ctypes.windll.user32
    titles: list[str] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def visit(handle, _):
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(ctypes.c_void_p(handle), ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(ctypes.c_void_p(handle)):
            title = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(ctypes.c_void_p(handle), title, 256)
            titles.append(title.value)
        return True

    user32.EnumWindows(visit, None)
    return titles


def check_bundle(app_version: str) -> None:
    """Start both programs. The app must show its card: a windowed exe that fails to start
    stays alive showing an error box, so still running isn't enough."""
    shown = subprocess.run(
        [BUNDLE / "desk-rain.exe", "--version"], check=True, capture_output=True, text=True
    ).stdout
    if app_version not in shown:
        raise SystemExit(f"desk-rain --version printed {shown!r}, expected {app_version}")

    # Without the override that render_app_icon sets, or there would be no real window.
    environment = {key: value for key, value in os.environ.items() if key != "QT_QPA_PLATFORM"}
    app = subprocess.Popen([BUNDLE / "desk-rain-gui.exe"], env=environment)
    try:
        deadline = time.monotonic() + WINDOW_TIMEOUT_SECONDS
        titles: list[str] = []
        while not titles and app.poll() is None and time.monotonic() < deadline:
            time.sleep(0.2)
            titles = window_titles(app.pid)
        if titles != ["desk-rain"]:
            raise SystemExit(f"the app didn't start: windows {titles}, exit code {app.poll()}")
    finally:
        app.kill()
        app.wait()


def find_inno_setup() -> str | None:
    """Inno Setup's compiler: $ISCC, the PATH, or where its own installer puts it."""
    folders = [
        os.path.join(os.environ.get(variable, ""), *rest)
        for variable, rest in (
            ("ProgramFiles(x86)", ("Inno Setup 6",)),
            ("ProgramFiles", ("Inno Setup 6",)),
            ("LOCALAPPDATA", ("Programs", "Inno Setup 6")),
        )
    ]
    candidates = [os.environ.get("ISCC"), shutil.which("iscc")]
    candidates += [os.path.join(folder, "ISCC.exe") for folder in folders]
    return next((path for path in candidates if path and os.path.isfile(path)), None)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the Windows release into dist/.")
    parser.add_argument(
        "--require-installer", action="store_true", help="fail if Inno Setup isn't available"
    )
    args = parser.parse_args(argv)
    if sys.platform != "win32":
        parser.error("the release is built on Windows")
    inno_setup = find_inno_setup()
    if inno_setup is None and args.require_installer:
        parser.error("Inno Setup 6 not found; install it or set ISCC to ISCC.exe")

    app_version = version("desk-rain")
    write_generated(app_version)
    bundle()
    check_bundle(app_version)
    archive = shutil.make_archive(
        str(DIST / f"desk-rain-{app_version}-windows-x64"), "zip", DIST, "desk-rain"
    )
    print(f"Portable zip: {archive}")
    if inno_setup is None:
        print("No installer: Inno Setup 6 not found (https://jrsoftware.org/isinfo.php)")
        return 0
    script = str(INSTALLER / "desk-rain.iss")
    subprocess.run([inno_setup, "/Qp", f"/DAppVersion={app_version}", script], check=True)
    print(f"Installer: {DIST / f'desk-rain-{app_version}-setup.exe'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
