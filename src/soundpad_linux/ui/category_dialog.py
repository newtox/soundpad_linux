import random

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QButtonGroup,
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..categories import (
    DEFAULT_ICON,
    ICONS,
    IMAGE_EXT,
    PALETTE,
    default_color,
    import_icon,
    is_custom_icon,
)
from ..constants import APP_NAME
from ..i18n import tr
from .delegates import contrast_text
from .emoji import emoji_icon, emoji_pixmap, image_ok

ICON_COLUMNS = 10
ICON_ROWS_VISIBLE = 5
ICON_SIZE = 38
ICON_SPACING = 4
ICON_PITCH = ICON_SIZE + ICON_SPACING


class CategoryDialog(QDialog):
    def __init__(self, parent, existing, name="", color=None, icon=None):
        super().__init__(parent)
        self.existing = {n.lower() for n in existing if n != name}
        self.color = color or default_color(name or "new")
        self.icon = icon or DEFAULT_ICON
        self.setWindowTitle(tr("Edit category") if name else tr("New category"))
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        layout.setSizeConstraint(QLayout.SetFixedSize)

        self.preview = QWidget()
        self.preview.setObjectName("preview")
        self.preview.setAttribute(Qt.WA_StyledBackground, True)
        self.preview.setMinimumHeight(44)
        row = QHBoxLayout(self.preview)
        row.setContentsMargins(18, 8, 18, 8)
        row.setSpacing(8)
        self.preview_icon = QLabel()
        self.preview_text = QLabel()
        row.addStretch(1)
        row.addWidget(self.preview_icon)
        row.addWidget(self.preview_text)
        row.addStretch(1)
        layout.addWidget(self.preview)

        layout.addWidget(QLabel(tr("Name")))
        self.name_edit = QLineEdit(name)
        self.name_edit.setPlaceholderText(tr("e.g. Memes"))
        self.name_edit.textChanged.connect(self._update)
        layout.addWidget(self.name_edit)

        layout.addWidget(QLabel(tr("Color")))
        colors = QHBoxLayout()
        self.color_group = QButtonGroup(self)
        self.color_group.setExclusive(True)
        for c in PALETTE:
            b = self._swatch(c)
            b.setChecked(c.lower() == self.color.lower())
            colors.addWidget(b)
        custom = QPushButton(tr("Custom …"))
        custom.clicked.connect(self._pick_custom)
        colors.addWidget(custom)
        random_color = QPushButton(tr("Random"))
        random_color.clicked.connect(self._random_color)
        colors.addWidget(random_color)
        colors.addStretch(1)
        layout.addLayout(colors)

        layout.addWidget(QLabel(tr("Icon")))
        grid_widget = QWidget()
        grid = QGridLayout(grid_widget)
        grid.setSpacing(ICON_SPACING)
        grid.setContentsMargins(0, 0, 0, 0)
        self.icon_group = QButtonGroup(self)
        self.icon_group.setExclusive(True)
        self.icon_buttons = {}
        for i, emoji in enumerate(ICONS):
            icon = emoji_icon(emoji, 22)
            b = QPushButton("" if not icon.isNull() else emoji)
            b.setIcon(icon)
            b.setIconSize(QSize(22, 22))
            b.setToolTip(emoji)
            b.setObjectName("emoji")
            b.setCheckable(True)
            b.setFixedSize(ICON_SIZE, ICON_SIZE)
            b.setChecked(emoji == self.icon)
            b.clicked.connect(lambda _c=False, e=emoji: self._set_icon(e))
            self.icon_group.addButton(b)
            self.icon_buttons[emoji] = b
            grid.addWidget(b, i // ICON_COLUMNS, i % ICON_COLUMNS)
        self.icon_scroll = QScrollArea()
        self.icon_scroll.setWidget(grid_widget)
        self.icon_scroll.setWidgetResizable(False)
        self.icon_scroll.setFrameShape(QScrollArea.NoFrame)
        self.icon_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.icon_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.icon_scroll.viewport().setAutoFillBackground(False)
        grid_widget.setAutoFillBackground(False)
        grid_widget.adjustSize()
        bar = self.icon_scroll.verticalScrollBar()
        bar.setSingleStep(ICON_PITCH)
        bar.setPageStep(ICON_PITCH * ICON_ROWS_VISIBLE)
        bar.valueChanged.connect(self._snap_scroll)
        self.icon_scroll.setFixedSize(
            grid_widget.sizeHint().width() + ICON_SPACING * 2 + bar.sizeHint().width(),
            ICON_PITCH * ICON_ROWS_VISIBLE - ICON_SPACING,
        )
        layout.addWidget(self.icon_scroll, 0, Qt.AlignLeft)

        own = QHBoxLayout()
        self.custom_button = QPushButton()
        self.custom_button.setObjectName("emoji")
        self.custom_button.setCheckable(True)
        self.custom_button.setFixedSize(ICON_SIZE, ICON_SIZE)
        self.custom_button.setIconSize(QSize(22, 22))
        self.custom_button.setToolTip(tr("Own image"))
        self.custom_button.clicked.connect(self._use_custom)
        self.icon_group.addButton(self.custom_button)
        own.addWidget(self.custom_button)
        choose = QPushButton(tr("Own image …"))
        choose.clicked.connect(self._pick_image)
        own.addWidget(choose)
        random_icon = QPushButton(tr("Random"))
        random_icon.clicked.connect(self._random_icon)
        own.addWidget(random_icon)
        own.addStretch(1)
        layout.addLayout(own)
        self.custom_icon = self.icon if is_custom_icon(self.icon) else None
        self._update_custom_button()

        self.error = QLabel()
        self.error.setStyleSheet("color: #ef4b5c;")
        layout.addWidget(self.error)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText(tr("Save"))
        buttons.button(QDialogButtonBox.Cancel).setText(tr("Cancel"))
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        self.ok_button = buttons.button(QDialogButtonBox.Ok)
        layout.addWidget(buttons)
        self._update()

    def _swatch(self, color):
        """A round button for one of the palette colors."""
        b = QPushButton()
        b.setObjectName("swatch")
        b.setCheckable(True)
        b.setFixedSize(28, 28)
        b.setStyleSheet(f"QPushButton#swatch {{ background: {color}; }}")
        b.clicked.connect(lambda _c=False, c=color: self._set_color(c))
        self.color_group.addButton(b)
        return b

    def _pick_custom(self):
        """Lets the user pick any color. No palette swatch stays selected then."""
        c = QColorDialog.getColor(QColor(self.color), self, tr("Choose color"))
        if c.isValid():
            for b in self.color_group.buttons():
                b.setChecked(False)
            self._set_color(c.name())

    def _random_color(self):
        """Picks a random, not too pale color whose hue clearly differs from the current one."""
        current = QColor(self.color).hsvHueF()
        while True:
            hue = random.random()
            if current < 0 or min(abs(hue - current), 1 - abs(hue - current)) > 0.08:
                break
        self.color_group.setExclusive(False)
        for b in self.color_group.buttons():
            b.setChecked(False)
        self.color_group.setExclusive(True)
        self._set_color(QColor.fromHsvF(hue, random.uniform(0.45, 0.7), random.uniform(0.85, 0.97)).name())

    def _random_icon(self):
        """Picks a random emoji other than the current one and scrolls it into view."""
        choices = [e for e in ICONS if e != self.icon]
        emoji = random.choice(choices)
        self.icon_buttons[emoji].setChecked(True)
        self._reveal(self.icon_buttons[emoji])
        self._set_icon(emoji)

    def _snap_scroll(self, value):
        """Keeps the icon grid scrolled to whole rows, so no row is cut off."""
        snapped = round(value / ICON_PITCH) * ICON_PITCH
        bar = self.icon_scroll.verticalScrollBar()
        if snapped != value:
            bar.setValue(min(snapped, bar.maximum()))

    def _reveal(self, button):
        """Scrolls the icon grid so the button is visible."""
        bar = self.icon_scroll.verticalScrollBar()
        row = button.y() // ICON_PITCH
        top = bar.value() // ICON_PITCH
        if row < top:
            bar.setValue(row * ICON_PITCH)
        elif row >= top + ICON_ROWS_VISIBLE:
            bar.setValue((row - ICON_ROWS_VISIBLE + 1) * ICON_PITCH)

    def showEvent(self, event):
        """Scrolls the current icon into view when the dialog opens."""
        super().showEvent(event)
        if self.icon in self.icon_buttons:
            self._reveal(self.icon_buttons[self.icon])

    def _set_color(self, color):
        self.color = color
        self._update()

    def _update_custom_button(self):
        """Shows the button for the custom image, if there is one."""
        self.custom_button.setVisible(self.custom_icon is not None)
        if self.custom_icon is not None:
            self.custom_button.setIcon(emoji_icon(self.custom_icon, 22))
            self.custom_button.setChecked(self.icon == self.custom_icon)

    def _use_custom(self):
        if self.custom_icon is not None:
            self._set_icon(self.custom_icon)

    def _pick_image(self):
        """Lets the user pick an image as icon and copies it into the icon folder."""
        patterns = " ".join(f"*{e}" for e in sorted(IMAGE_EXT))
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Choose icon image"), "", f"{tr('Images')} ({patterns});;{tr('All files')} (*)",
        )
        if not path:
            return
        try:
            if not image_ok(path):
                raise ValueError(path)
            icon = import_icon(path)
        except (OSError, ValueError):
            QMessageBox.warning(self, APP_NAME, tr("Could not load the image."))
            return
        emoji_pixmap.cache_clear()
        self.custom_icon = icon
        self._set_icon(icon)
        self._update_custom_button()

    def _set_icon(self, icon):
        self.icon = icon
        self._update()

    def name(self):
        return self.name_edit.text().strip()

    def _update(self):
        """Updates the preview chip and checks the name. Saving needs a name that no other category has."""
        name = self.name() or tr("Category")
        text_color = contrast_text(QColor(self.color)).name()
        glyph = emoji_pixmap(self.icon, 20)
        if glyph is not None:
            self.preview_icon.setPixmap(glyph)
            self.preview_text.setText(name)
        else:
            self.preview_icon.clear()
            self.preview_text.setText(f"{self.icon}  {name}")
        self.preview_icon.setVisible(glyph is not None)
        self.preview.setStyleSheet(
            f"QWidget#preview {{ background: {self.color}; border-radius: 22px; }}"
            f"QWidget#preview QLabel {{ color: {text_color}; font-size: 16px; font-weight: 700;"
            " background: transparent; }"
        )
        duplicate = self.name().lower() in self.existing
        self.error.setText(tr("A category with this name already exists.") if duplicate else "")
        self.ok_button.setEnabled(bool(self.name()) and not duplicate)

    def _accept(self):
        """Only closes with Enter if the name is valid."""
        if self.ok_button.isEnabled():
            self.accept()
