from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QAbstractItemView, QApplication, QLabel, QListWidget, QSlider, QStyle, QTableView

from ..models import SOUND_IDS_MIME, decode_ids

VALUE_ROLE = Qt.UserRole
COUNT_ROLE = Qt.UserRole + 1
COLOR_ROLE = Qt.UserRole + 2
ICON_ROLE = Qt.UserRole + 3
ALL = "\x00all"


ICON_PATH = Path(__file__).resolve().parent.parent / "resources" / "icon.png"


def app_icon():
    """The app icon: the bundled one, else the icon theme's, else a generic speaker."""
    if ICON_PATH.is_file():
        return QIcon(str(ICON_PATH))
    icon = QIcon.fromTheme("soundpad_linux")
    if icon.isNull():
        icon = QApplication.style().standardIcon(QStyle.SP_MediaVolume)
    return icon


class SoundTable(QTableView):
    playRequested = Signal()
    deleteRequested = Signal()
    deleteFileRequested = Signal()

    def __init__(self):
        super().__init__()
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragOnly)
        self.setDefaultDropAction(Qt.MoveAction)

    def keyPressEvent(self, event):
        """Enter plays the selection, Delete removes it from the list and Shift+Delete also deletes the files.
        While editing a cell the keys work as usual.
        """
        if self.state() != QAbstractItemView.EditingState:
            if event.key() in (Qt.Key_Return, Qt.Key_Enter):
                self.playRequested.emit()
                return
            if event.key() == Qt.Key_Delete:
                if event.modifiers() & Qt.ShiftModifier:
                    self.deleteFileRequested.emit()
                else:
                    self.deleteRequested.emit()
                return
        super().keyPressEvent(event)


class CategoryList(QListWidget):
    soundsDropped = Signal(list, str)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setMouseTracking(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)

    def _target(self, event):
        """The category under the mouse that sounds can be dropped on. "All" isn't one."""
        item = self.itemAt(event.position().toPoint())
        if item is None or item.data(VALUE_ROLE) == ALL:
            return None
        return item

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(SOUND_IDS_MIME):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        """Highlights the category under the mouse while sounds are dragged over it."""
        item = self._target(event) if event.mimeData().hasFormat(SOUND_IDS_MIME) else None
        if item is None:
            event.ignore()
            return
        self.setCurrentItem(item)
        event.acceptProposedAction()

    def dropEvent(self, event):
        """Reports the dropped sounds and the category they were dropped on."""
        item = self._target(event) if event.mimeData().hasFormat(SOUND_IDS_MIME) else None
        if item is None:
            event.ignore()
            return
        self.soundsDropped.emit(decode_ids(event.mimeData()), item.data(VALUE_ROLE))
        event.acceptProposedAction()


class VolumeSlider(QSlider):
    def __init__(self, value, on_change):
        super().__init__(Qt.Horizontal)
        self.setRange(0, 150)
        self.setValue(int(value))
        self.label = QLabel(f"{self.value()} %")
        self.label.setMinimumWidth(50)
        self.valueChanged.connect(lambda v: (self.label.setText(f"{v} %"), on_change(v)))
