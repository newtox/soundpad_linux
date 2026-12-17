import os
import re
import stat
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

_UNSAFE = re.compile(r'[/\\:*?"<>|\x00-\x1f]')


def safe_filename(name):
    """Removes characters that aren't allowed in file names."""
    return _UNSAFE.sub("_", str(name)).strip().strip(".").strip()


def rename_target(path, title):
    """The new path for the file when renamed to the title, keeping its extension.
    None if the title gives no valid name or the name doesn't change.
    """
    path = Path(path)
    stem = safe_filename(title)
    if not stem:
        return None
    target = path.with_name(stem + path.suffix)
    return None if target == path else target


def _same_file(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def rename_file(path, title):
    """Renames the sound file to match its title.

    Returns:
        The new path, or None if nothing was renamed.

    Raises:
        FileExistsError: If another file already has that name.
    """
    path = Path(path)
    target = rename_target(path, title)
    if target is None or not path.is_file():
        return None
    if target.exists() and not _same_file(path, target):
        raise FileExistsError(str(target))
    path.rename(target)
    return target


def home_trash():
    data = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(data) / "Trash"


def mount_point(path):
    """The mount point of the drive the path is on."""
    p = Path(os.path.abspath(path)).parent
    while not os.path.ismount(p) and p != p.parent:
        p = p.parent
    return p


def _make_private_dir(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def _usable_shared_trash(top, uid):
    """The user's folder in a drive's shared .Trash, if the drive has one that's set up correctly
    (sticky, not a link). None otherwise.
    """
    shared = top / ".Trash"
    try:
        st = os.lstat(shared)
    except OSError:
        return None
    if not stat.S_ISDIR(st.st_mode) or not st.st_mode & stat.S_ISVTX:
        return None
    try:
        return _make_private_dir(shared / str(uid))
    except OSError:
        return None


def trash_dir(path):
    """The trash folder for the file, following the freedesktop trash spec: the home trash if the file
    is on the same drive, otherwise a trash on the file's drive.

    Returns:
        The trash folder and the drive's mount point, or None for the home trash.
    """
    device = os.stat(path).st_dev
    home = home_trash()
    try:
        _make_private_dir(home)
        if os.stat(home).st_dev == device:
            return home, None
    except OSError:
        pass
    top = mount_point(path)
    uid = os.getuid()
    return (_usable_shared_trash(top, uid) or _make_private_dir(top / f".Trash-{uid}")), top


def move_to_trash(path, now=None):
    """Moves the file to the trash, so it can be restored from the file manager.
    Picks a free name if the trash already has a file with the same name. Returns the new path.
    """
    path = Path(os.path.abspath(path))
    trash, top = trash_dir(path)
    files = _make_private_dir(trash / "files")
    info = _make_private_dir(trash / "info")
    original = path if top is None else path.relative_to(top)
    stamp = (now or datetime.now()).strftime("%Y-%m-%dT%H:%M:%S")
    name, n = path.name, 1
    while True:
        info_file = info / f"{name}.trashinfo"
        try:
            fd = os.open(info_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            n += 1
            name = f"{path.stem}.{n}{path.suffix}"
            continue
        if (files / name).exists():
            os.close(fd)
            os.unlink(info_file)
            n += 1
            name = f"{path.stem}.{n}{path.suffix}"
            continue
        break
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(f"[Trash Info]\nPath={quote(str(original))}\nDeletionDate={stamp}\n")
    try:
        os.rename(path, files / name)
    except OSError:
        os.unlink(info_file)
        raise
    return files / name
