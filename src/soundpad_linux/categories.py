import hashlib
import shutil
import zlib
from pathlib import Path

from .config import CONFIG_DIR

PALETTE = [
    "#ff6b6b", "#ffa94d", "#ffd43b", "#69db7c", "#38d9a9",
    "#4dabf7", "#748ffc", "#b197fc", "#f783ac", "#a1887f",
]

ICONS = [
    "🎵", "🎶", "🔊", "📢", "📣", "🎤", "🎙️", "🎧", "📻", "🔔",
    "🥁", "🎺", "🎷", "🎸", "🎹", "🎻", "💿", "😂", "🤣", "😎",
    "😏", "🙃", "🤪", "🤓", "🥺", "😭", "😤", "😡", "🤬", "😈",
    "😱", "🤯", "🥵", "🥶", "😴", "🙄", "🤔", "🫡", "🤡", "💀",
    "👻", "🤖", "👽", "👾", "🗿", "👏", "👍", "🙏", "👀", "🧠",
    "👑", "💯", "💢", "💤", "💬", "❤️", "💩", "💸", "💎", "🐸",
    "🐱", "🐶", "🦆", "🐐", "🐷", "🐒", "🦍", "🐔", "🐧", "🦊",
    "🐻", "🦄", "🦖", "🐍", "🦈", "🦀", "🍕", "🍔", "🍟", "🌮",
    "🧀", "🥨", "🍿", "🎂", "🍺", "☕", "🔥", "💥", "⚡", "❄️",
    "🌈", "🌙", "☀️", "🌊", "🌟", "🎮", "🕹️", "🎯", "🎲", "🧩",
    "🏆", "🏁", "⚽", "🏀", "⚔️", "💣", "🧨", "🚨", "🚓", "🚗",
    "🚀", "🛸", "🏠", "📱", "💻", "📺", "🎬", "🎥", "📞", "🎨",
    "📚", "🧻", "🪦", "⏰", "🎉", "✅", "❌", "⚠️", "❓", "🇩🇪",
]

DEFAULT_ICON = "🎵"

ICON_DIR = CONFIG_DIR / "icons"
CUSTOM_PREFIX = "file:"
IMAGE_EXT = frozenset({".png", ".jpg", ".jpeg", ".svg", ".webp", ".gif", ".bmp", ".ico"})


def is_custom_icon(icon):
    return isinstance(icon, str) and icon.startswith(CUSTOM_PREFIX)


def custom_icon_name(icon):
    return Path(icon[len(CUSTOM_PREFIX):]).name if is_custom_icon(icon) else ""


def custom_icon_path(icon, icon_dir=None):
    name = custom_icon_name(icon)
    return Path(icon_dir or ICON_DIR) / name if name else None


def import_icon(src, icon_dir=None):
    src = Path(src)
    suffix = src.suffix.lower()
    if suffix not in IMAGE_EXT:
        raise ValueError(f"unsupported image type: {suffix or src.name}")
    data = src.read_bytes()
    name = hashlib.sha1(data).hexdigest()[:16] + suffix
    folder = Path(icon_dir or ICON_DIR)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    if not target.exists():
        shutil.copyfile(src, target)
    return CUSTOM_PREFIX + name


def default_color(name):
    return PALETTE[zlib.crc32(name.encode("utf-8")) % len(PALETTE)]


class Categories:
    def __init__(self, data=None):
        self.data = data if data is not None else {}

    def color(self, name):
        return (self.data.get(name) or {}).get("color") or default_color(name)

    def icon(self, name):
        return (self.data.get(name) or {}).get("icon") or DEFAULT_ICON

    def names(self, sounds):
        used = {s["category"] for s in sounds if s["category"]}
        return sorted(used | set(self.data), key=str.lower)

    def set(self, name, color=None, icon=None):
        entry = self.data.setdefault(name, {})
        if color:
            entry["color"] = color
        if icon:
            entry["icon"] = icon

    def rename(self, old, new, sounds):
        if old == new:
            return
        entry = self.data.pop(old, None)
        if entry is not None:
            self.data[new] = entry
        for s in sounds:
            if s["category"] == old:
                s["category"] = new

    def delete(self, name, sounds):
        self.data.pop(name, None)
        for s in sounds:
            if s["category"] == name:
                s["category"] = ""
