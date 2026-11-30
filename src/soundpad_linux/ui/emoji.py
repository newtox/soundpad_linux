from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

EMOJI_DIR = Path(__file__).resolve().parent.parent / "resources" / "emoji"


def emoji_file(emoji):
    name = "-".join(f"{ord(c):x}" for c in emoji if ord(c) != 0xFE0F)
    path = EMOJI_DIR / f"{name}.svg"
    return path if name and path.is_file() else None


def _scale():
    app = QApplication.instance()
    screen = app.primaryScreen() if app is not None else None
    return max(2.0, screen.devicePixelRatio() if screen is not None else 1.0)


@lru_cache(maxsize=256)
def emoji_pixmap(emoji, size=18):
    path = emoji_file(emoji)
    if path is None:
        return None
    scale = _scale()
    px = QPixmap(round(size * scale), round(size * scale))
    px.fill(Qt.transparent)
    p = QPainter(px)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(str(path)).render(p, QRectF(0, 0, size * scale, size * scale))
    p.end()
    px.setDevicePixelRatio(scale)
    return px


def emoji_icon(emoji, size=18):
    px = emoji_pixmap(emoji, size)
    return QIcon(px) if px is not None else QIcon()


def draw_emoji(painter, rect, emoji, size=16, color=None):
    px = emoji_pixmap(emoji, size)
    if px is None:
        if color is not None:
            painter.setPen(color)
        painter.drawText(rect, Qt.AlignCenter, emoji)
        return
    x = rect.left() + (rect.width() - size) / 2
    y = rect.top() + (rect.height() - size) / 2
    painter.drawPixmap(round(x), round(y), px)
