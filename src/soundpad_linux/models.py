import os
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QByteArray, QMimeData, QModelIndex, QSortFilterProxyModel, Qt, Signal
from PySide6.QtGui import QColor, QFont

from .i18n import tr
from .theme import MISSING
from .util import fmt_duration

SORT_ROLE = Qt.UserRole + 1
SOUND_IDS_MIME = "application/x-soundpad-linux-ids"
MISSING_COLOR = QColor(MISSING)
CATEGORY_COLUMN = 2


def column_titles():
    return [tr("No."), tr("Title"), tr("Category"), tr("Duration"), tr("Played")]


def encode_ids(ids):
    """Packs sound IDs for drag and drop, e.g. onto a category."""
    mime = QMimeData()
    mime.setData(SOUND_IDS_MIME, QByteArray(",".join(str(i) for i in ids).encode()))
    return mime


def decode_ids(mime):
    """Unpacks the sound IDs from a drag and drop, see encode_ids()."""
    raw = bytes(mime.data(SOUND_IDS_MIME)).decode()
    return [int(x) for x in raw.split(",") if x.isdigit()]


class SoundModel(QAbstractTableModel):
    edited = Signal()
    renamed = Signal(int, str)

    def __init__(self, sounds):
        super().__init__()
        self.sounds = sounds
        self.playing = set()
        self.missing = set()
        self.refresh_missing()

    def refresh_missing(self):
        """Checks which sound files no longer exist, so they're shown in red."""
        self.missing = {s["id"] for s in self.sounds if not os.path.isfile(s["path"])}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.sounds)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else 5

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return column_titles()[section]
        return None

    @staticmethod
    def _display(s, col):
        """The text shown in a column."""
        return (
            str(s["id"]),
            s["title"],
            s["category"],
            fmt_duration(s.get("duration")),
            str(s.get("plays", 0)),
        )[col]

    @staticmethod
    def _sort_key(s, col):
        """The value a column sorts by: numbers for numbers, titles case-insensitively."""
        return (
            s["id"],
            s["title"].lower(),
            s["category"].lower(),
            s.get("duration") or 0.0,
            s.get("plays", 0),
        )[col]

    def data(self, index, role=Qt.DisplayRole):
        """Provides the table's text, sort keys, tooltips and styling. Missing files are red, playing sounds bold."""
        if not index.isValid():
            return None
        s = self.sounds[index.row()]
        col = index.column()
        if role in (Qt.DisplayRole, Qt.EditRole):
            return self._display(s, col)
        if role == SORT_ROLE:
            return self._sort_key(s, col)
        if role == Qt.ForegroundRole and s["id"] in self.missing:
            return MISSING_COLOR
        if role == Qt.FontRole and s["id"] in self.playing:
            f = QFont()
            f.setBold(True)
            return f
        if role == Qt.ToolTipRole:
            if s["id"] in self.missing:
                return tr("File not found:") + "\n" + s["path"]
            return s["path"]
        if role == Qt.TextAlignmentRole and col in (0, 3, 4):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        if role == Qt.UserRole:
            return s["id"]
        return None

    def flags(self, index):
        """All rows can be dragged. Title and category can be edited in place."""
        f = super().flags(index)
        if index.isValid():
            f |= Qt.ItemIsDragEnabled
            if index.column() in (1, 2):
                f |= Qt.ItemIsEditable
        return f

    def mimeTypes(self):
        return [SOUND_IDS_MIME]

    def mimeData(self, indexes):
        """Packs the dragged rows as sound IDs."""
        rows = sorted({i.row() for i in indexes if i.isValid()})
        return encode_ids(self.sounds[r]["id"] for r in rows)

    def supportedDragActions(self):
        return Qt.MoveAction | Qt.CopyAction

    def setData(self, index, value, role=Qt.EditRole):
        """Saves an edited title or category. A changed title is reported, so the file can be renamed too."""
        if role != Qt.EditRole or not index.isValid():
            return False
        s = self.sounds[index.row()]
        value = str(value).strip()
        if index.column() == 1 and value:
            old = s["title"]
            s["title"] = value
            if value != old:
                self.renamed.emit(s["id"], old)
        elif index.column() == 2:
            s["category"] = value
        else:
            return False
        self.dataChanged.emit(index, index)
        self.edited.emit()
        return True

    def row_of(self, sid):
        """The row of the sound with this ID, or -1."""
        for i, s in enumerate(self.sounds):
            if s["id"] == sid:
                return i
        return -1

    def update_row(self, row):
        """Redraws the row, e.g. when its sound starts or stops playing."""
        if row >= 0:
            self.dataChanged.emit(self.index(row, 0), self.index(row, 5 - 1))

    def set_playing(self, ids):
        """Marks which sounds are playing and redraws only the rows that changed."""
        if ids == self.playing:
            return
        changed = ids ^ self.playing
        self.playing = set(ids)
        for sid in changed:
            self.update_row(self.row_of(sid))

    def append(self, new_sounds):
        """Adds new sounds at the end of the list."""
        if not new_sounds:
            return
        start = len(self.sounds)
        self.beginInsertRows(QModelIndex(), start, start + len(new_sounds) - 1)
        self.sounds.extend(new_sounds)
        self.missing |= {s["id"] for s in new_sounds if not os.path.isfile(s["path"])}
        self.endInsertRows()

    def remove_rows(self, rows):
        """Removes the rows, from the bottom up so the row numbers stay valid."""
        for row in sorted(set(rows), reverse=True):
            self.beginRemoveRows(QModelIndex(), row, row)
            self.missing.discard(self.sounds[row]["id"])
            del self.sounds[row]
            self.endRemoveRows()

    def reset(self):
        """Rebuilds the whole table after the sound list changed from outside."""
        self.beginResetModel()
        self.refresh_missing()
        self.endResetModel()


class FilterProxy(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self.category = None
        self.text = ""
        self.setSortRole(SORT_ROLE)

    def set_category(self, category):
        """Only shows sounds of this category, or all if None."""
        self.category = category
        self.invalidate()

    def set_text(self, text):
        """Only shows sounds that contain all words of the search text."""
        self.text = text.strip().lower()
        self.invalidate()

    def filterAcceptsRow(self, row, parent):
        """Whether the sound matches the category and the search. The search looks at ID, title,
        category and file name.
        """
        s = self.sourceModel().sounds[row]
        if self.category is not None and s["category"] != self.category:
            return False
        if self.text:
            hay = f"{s['id']} {s['title']} {s['category']} {Path(s['path']).name}".lower()
            return all(word in hay for word in self.text.split())
        return True
