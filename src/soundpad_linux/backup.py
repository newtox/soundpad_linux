import json
import os
import re
import zipfile
from pathlib import Path

from . import __version__
from .categories import ICON_DIR, custom_icon_name, custom_icon_path

MANIFEST = "soundpad_linux_backup.json"
FORMAT = 1
SOUND_DIR = "sounds/"
ICON_MEMBER_DIR = "icons/"
DEVICE_SETTINGS = ("mic", "monitor_sink", "last_dir")
CHUNK = 1024 * 1024


class BackupError(Exception):
    pass


class Cancelled(BackupError):
    pass


def safe_name(name):
    """A file name without characters that aren't allowed or could leave the folder."""
    name = re.sub(r'[\x00-\x1f/\\:*?"<>|]+', "_", Path(name).name).strip(" .")
    return name or "sound"


def _copy(src, dst, done, total, progress, cancelled):
    """Copies in chunks, reports progress and stops if cancelled. Returns the new number of bytes done.

    Raises:
        Cancelled: If cancelled returns True.
    """
    while True:
        if cancelled is not None and cancelled():
            raise Cancelled("cancelled")
        chunk = src.read(CHUNK)
        if not chunk:
            return done
        dst.write(chunk)
        done += len(chunk)
        if progress is not None:
            progress(done, total)


def create_backup(path, settings, sounds, categories, progress=None, cancelled=None, icon_dir=None):
    """Saves all sounds with their files, the categories with their custom icons and the settings
    in a zip file. Device settings are left out, they differ per computer.
    The files are stored uncompressed, audio doesn't compress well.

    Args:
        path: Where to save the backup.
        settings: The settings.
        sounds: The sounds.
        categories: The category colors and icons.
        progress: Called with the bytes done and the total.
        cancelled: Returns True when the user cancelled.
        icon_dir: The folder of the custom icons, replaceable in tests.

    Returns:
        The number of files saved and the sounds whose files were missing.

    Raises:
        Cancelled: If the user cancelled.
    """
    files, missing, entries = {}, [], []
    for s in sounds:
        src = s["path"]
        if src not in files and os.path.isfile(src):
            files[src] = f"{SOUND_DIR}{len(files) + 1:05d}_{safe_name(src)}"
        elif src not in files:
            missing.append(s)
        entries.append({k: s.get(k) for k in ("title", "category", "duration", "plays")}
                       | {"file": files.get(src), "path": src})
    manifest = {
        "format": FORMAT,
        "app_version": __version__,
        "settings": {k: v for k, v in settings.items() if k not in DEVICE_SETTINGS},
        "categories": categories,
        "sounds": entries,
    }
    total = sum(os.path.getsize(p) for p in files) or 1
    path = Path(path)
    part = path.with_name(f".{path.name}.part")
    done = 0
    try:
        with zipfile.ZipFile(part, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
            z.writestr(MANIFEST, json.dumps(manifest, indent=2, ensure_ascii=False), zipfile.ZIP_DEFLATED)
            for src, member in files.items():
                with open(src, "rb") as f, z.open(member, "w", force_zip64=True) as out:
                    done = _copy(f, out, done, total, progress, cancelled)
            for meta in categories.values():
                icon_path = custom_icon_path((meta or {}).get("icon"), icon_dir)
                member = ICON_MEMBER_DIR + custom_icon_name(meta["icon"]) if icon_path else None
                if icon_path and icon_path.is_file() and member not in z.namelist():
                    z.write(icon_path, member)
        os.replace(part, path)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return len(files), missing


def read_backup(path):
    """Reads the list of sounds, categories and settings from a backup without extracting the files.

    Raises:
        BackupError: If it isn't a Soundpad_Linux backup.
    """
    try:
        with zipfile.ZipFile(path) as z:
            manifest = json.loads(z.read(MANIFEST).decode("utf-8"))
            members = set(z.namelist())
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as e:
        raise BackupError(str(e) or e.__class__.__name__) from e
    if not isinstance(manifest, dict) or not isinstance(manifest.get("sounds"), list):
        raise BackupError("not a Soundpad_Linux backup")
    sounds = []
    for raw in manifest["sounds"]:
        if not isinstance(raw, dict):
            continue
        member = raw.get("file")
        if member is not None and (member not in members or not str(member).startswith(SOUND_DIR)):
            member = None
        sounds.append({
            "title": str(raw.get("title") or ""),
            "category": str(raw.get("category") or ""),
            "duration": raw.get("duration") if isinstance(raw.get("duration"), (int, float)) else None,
            "plays": raw.get("plays") if isinstance(raw.get("plays"), int) else 0,
            "file": member,
            "path": str(raw.get("path") or ""),
        })
    categories = {
        str(name): {k: v for k, v in meta.items() if k in ("color", "icon") and isinstance(v, str)}
        for name, meta in (manifest.get("categories") or {}).items()
        if isinstance(meta, dict) and name
    }
    settings = manifest.get("settings") if isinstance(manifest.get("settings"), dict) else {}
    settings = {k: v for k, v in settings.items() if k not in DEVICE_SETTINGS}
    return {"sounds": sounds, "categories": categories, "settings": settings}


def _target_for(folder, member, size, used):
    """Where a sound file from the backup goes. Keeps an existing file of the same size,
    otherwise picks a free name.
    """
    name = safe_name(member.split("_", 1)[-1])
    stem, suffix = Path(name).stem, Path(name).suffix
    candidate, n = folder / name, 2
    while candidate in used or (candidate.exists() and candidate.stat().st_size != size):
        candidate = folder / f"{stem} ({n}){suffix}"
        n += 1
    return candidate


def restore_icons(path, icon_dir=None):
    """Restores the custom icons from the backup that don't exist yet. Returns how many there were."""
    folder = Path(icon_dir or ICON_DIR)
    restored = 0
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            if not info.filename.startswith(ICON_MEMBER_DIR) or info.is_dir():
                continue
            name = Path(info.filename).name
            if not name or name != info.filename[len(ICON_MEMBER_DIR):]:
                continue
            target = folder / name
            if not target.exists():
                folder.mkdir(parents=True, exist_ok=True)
                target.write_bytes(z.read(info))
            restored += 1
    return restored


def restore_files(path, backup, folder, progress=None, cancelled=None, icon_dir=None):
    """Extracts the sound files into the folder and the custom icons into the icon folder.
    Files that are already there with the same size are kept.

    Args:
        path: The backup file.
        backup: The content from read_backup().
        folder: Where to put the sound files.
        progress: Called with the bytes done and the total.
        cancelled: Returns True when the user cancelled.
        icon_dir: The folder of the custom icons, replaceable in tests.

    Returns:
        The sounds to add, pointing to the restored files. Sounds whose file wasn't in the backup
        keep their old path.
    """
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    targets, used, items = {}, set(), []
    with zipfile.ZipFile(path) as z:
        infos = {i.filename: i for i in z.infolist()}
        members = {s["file"] for s in backup["sounds"] if s["file"]}
        total = sum(infos[m].file_size for m in members) or 1
        done = 0
        for member in sorted(members):
            info = infos[member]
            target = _target_for(folder, member, info.file_size, used)
            used.add(target)
            if not (target.exists() and target.stat().st_size == info.file_size):
                part = target.with_name(f".{target.name}.part")
                try:
                    with z.open(info) as src, open(part, "wb") as out:
                        done = _copy(src, out, done, total, progress, cancelled)
                    os.replace(part, target)
                except BaseException:
                    part.unlink(missing_ok=True)
                    raise
            else:
                done += info.file_size
                if progress is not None:
                    progress(done, total)
            targets[member] = str(target)
    restore_icons(path, icon_dir)
    for s in backup["sounds"]:
        file_path = targets.get(s["file"]) if s["file"] else s["path"]
        if not file_path:
            continue
        items.append({"title": s["title"] or Path(file_path).stem, "path": file_path, "category": s["category"],
                      "duration": s["duration"], "plays": s["plays"]})
    return items
