from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from ..categories import DEFAULT_ICON, custom_icon_path, is_custom_icon

EMOJI_DIR = Path(__file__).resolve().parent.parent / "resources" / "emoji"


def emoji_file(emoji):
    """The bundled SVG for the emoji, or None if there is none. Variation selectors are ignored."""
    name = "-".join(f"{ord(c):x}" for c in emoji if ord(c) != 0xFE0F)
    path = EMOJI_DIR / f"{name}.svg"
    return path if name and path.is_file() else None


def _scale():
    """The pixel ratio to render at, at least 2, so icons stay sharp on scaled screens."""
    app = QApplication.instance()
    screen = app.primaryScreen() if app is not None else None
    return max(2.0, screen.devicePixelRatio() if screen is not None else 1.0)


def _fit(w, h, box):
    """The rectangle that fits w × h into a square box, centered and keeping the aspect ratio."""
    if w <= 0 or h <= 0:
        return QRectF(0, 0, box, box)
    f = box / max(w, h)
    return QRectF((box - w * f) / 2, (box - h * f) / 2, w * f, h * f)


def _render(path, size):
    """Renders an SVG or image file into a square pixmap. None if the file can't be read."""
    scale = _scale()
    box = size * scale
    renderer = image = None
    if path.suffix.lower() == ".svg":
        renderer = QSvgRenderer(str(path))
        if not renderer.isValid():
            return None
        target = _fit(renderer.defaultSize().width(), renderer.defaultSize().height(), box)
    else:
        image = QImage(str(path))
        if image.isNull():
            return None
        target = _fit(image.width(), image.height(), box)
    px = QPixmap(round(box), round(box))
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    if renderer is not None:
        renderer.render(p, target)
    else:
        p.drawImage(target, image)
    p.end()
    px.setDevicePixelRatio(scale)
    return px


def image_ok(path):
    """Whether the file can be used as a category icon."""
    return _render(Path(path), 22) is not None


@lru_cache(maxsize=256)
def emoji_pixmap(emoji, size=18):
    """The pixmap for an emoji or custom icon, cached. A missing custom icon falls back to the default.
    None if there's no image for the emoji, then it's drawn as text.
    """
    if is_custom_icon(emoji):
        path = custom_icon_path(emoji)
        px = _render(path, size) if path is not None and path.is_file() else None
        return px if px is not None else emoji_pixmap(DEFAULT_ICON, size)
    path = emoji_file(emoji)
    if path is None:
        return None
    return _render(path, size)


def emoji_icon(emoji, size=18):
    """The emoji as a QIcon, empty if there's no image for it."""
    px = emoji_pixmap(emoji, size)
    return QIcon(px) if px is not None else QIcon()


def draw_emoji(painter, rect, emoji, size=16, color=None):
    """Draws the emoji centered in the rectangle, as text if there's no image for it."""
    px = emoji_pixmap(emoji, size)
    if px is None:
        if color is not None:
            painter.setPen(color)
        painter.drawText(rect, Qt.AlignCenter, emoji)
        return
    x = rect.left() + (rect.width() - size) / 2
    y = rect.top() + (rect.height() - size) / 2
    painter.drawPixmap(round(x), round(y), px)
