import os
import shutil
import subprocess
from pathlib import Path

from . import __version__
from .constants import APP_ID, APP_NAME


def data_home():
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def entry_path():
    return data_home() / "applications" / f"{APP_ID}.desktop"


def icon_path():
    return data_home() / "icons" / "hicolor" / "256x256" / "apps" / f"{APP_ID}.png"


def quote_exec(path):
    """Quotes a path for the Exec line of a .desktop file, escaping what the spec requires."""
    escaped = str(path).replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$")
    return f'"{escaped}"'


def render(exec_path):
    """The content of the app menu entry that starts the given program."""
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        f"Name={APP_NAME}",
        "GenericName=Soundboard",
        "Comment=Soundboard with a virtual microphone",
        "Comment[de]=Soundboard mit virtuellem Mikrofon",
        f"Exec={quote_exec(exec_path)}",
        f"Icon={APP_ID}",
        "Terminal=false",
        "Categories=AudioVideo;Audio;",
        "Keywords=soundpad;soundboard;",
        f"StartupWMClass={APP_ID}",
        f"X-AppImage-Version={__version__}",
        "",
    ])


def is_installed(exec_path):
    """Whether the app menu entry exists and points to this program."""
    try:
        return quote_exec(exec_path) in entry_path().read_text("utf-8")
    except OSError:
        return False


def _refresh():
    """Updates the desktop database, so the menu picks up the change. Optional, if the tool is installed."""
    tool = shutil.which("update-desktop-database")
    if tool:
        subprocess.run([tool, str(entry_path().parent)], capture_output=True, timeout=10)


def install(exec_path, icon_source):
    """Adds TuxMeeter to the app menu with its icon. Returns the path of the menu entry."""
    icon_path().parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(icon_source, icon_path())
    entry_path().parent.mkdir(parents=True, exist_ok=True)
    entry_path().write_text(render(exec_path), "utf-8")
    _refresh()
    return entry_path()


def retarget(old, new):
    """Points the menu entry to the new path, e.g. after an update renamed the AppImage."""
    if is_installed(old):
        entry_path().write_text(render(new), "utf-8")
        _refresh()


def remove():
    for path in (entry_path(), icon_path()):
        path.unlink(missing_ok=True)
    _refresh()
