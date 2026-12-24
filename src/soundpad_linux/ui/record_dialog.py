import threading
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from .. import recorder
from ..i18n import tr
from ..theme import DANGER
from ..util import fmt_duration
from .backup_ui import default_folder
from .icons import icon
from .locate import reveal


class Bridge(QObject):
    saved = Signal(str, str)
    failed = Signal(str)


class RecordDialog(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.recording = None
        self.busy = False
        self.last_saved = None
        self.saving_name = None
        self.bridge = Bridge(self)
        self.bridge.saved.connect(self._on_saved)
        self.bridge.failed.connect(self._on_failed)
        self.timer = QTimer(self, interval=100)
        self.timer.timeout.connect(self._tick)

        self.setWindowTitle(tr("Record"))
        self.setWindowIcon(icon("record"))
        self.setMinimumWidth(560)
        self._build()
        self.refresh_sources()
        self.refresh_categories(self.win.proxy.category or "")
        self.new_name()

    def _build(self):
        settings = self.win.settings
        root = QVBoxLayout(self)
        g = QGridLayout()
        g.setHorizontalSpacing(10)
        root.addLayout(g)

        g.addWidget(QLabel(tr("Source:")), 0, 0)
        self.source_combo = QComboBox()
        self.source_combo.setToolTip(tr(
            "Output: records everything that plays on this device, e.g. a YouTube video in your browser.\n"
            "Input: records a microphone.\n"
            "App: records only this app – it has to be playing already."
        ))
        self.source_combo.activated.connect(self._on_source_selected)
        g.addWidget(self.source_combo, 0, 1, 1, 2)
        self.refresh_button = QPushButton(icon("reload"), "")
        self.refresh_button.setToolTip(tr("Refresh the list of sources and apps"))
        self.refresh_button.clicked.connect(self.refresh_sources)
        g.addWidget(self.refresh_button, 0, 3)

        g.addWidget(QLabel(tr("Save to:")), 1, 0)
        self.folder_edit = QLineEdit(settings.get("record_dir") or default_folder())
        g.addWidget(self.folder_edit, 1, 1, 1, 2)
        browse = QPushButton(icon("folder"), "")
        browse.setToolTip(tr("Choose folder …"))
        browse.clicked.connect(self._browse)
        g.addWidget(browse, 1, 3)

        g.addWidget(QLabel(tr("File name:")), 2, 0)
        self.name_edit = QLineEdit()
        g.addWidget(self.name_edit, 2, 1)
        self.format_combo = QComboBox()
        for fmt in recorder.FORMATS:
            self.format_combo.addItem(f".{fmt}", fmt)
        self.format_combo.setCurrentIndex(max(self.format_combo.findData(settings.get("record_format")), 0))
        self.format_combo.activated.connect(lambda _i: self.win._set("record_format", self.format_combo.currentData()))
        g.addWidget(self.format_combo, 2, 2, 1, 2)
        g.setColumnStretch(1, 1)

        self.trim_check = QCheckBox(tr("Cut off silence at the start and end"))
        self.trim_check.setChecked(bool(settings.get("record_trim", True)))
        self.trim_check.toggled.connect(lambda v: self.win._set("record_trim", v))
        root.addWidget(self.trim_check)

        row = QHBoxLayout()
        self.add_check = QCheckBox(tr("Add to the sound list, category:"))
        self.add_check.setChecked(bool(settings.get("record_add", True)))
        self.add_check.toggled.connect(self._on_add_toggled)
        row.addWidget(self.add_check)
        self.category_combo = QComboBox()
        self.category_combo.setMinimumWidth(180)
        self.category_combo.currentIndexChanged.connect(lambda _i: self._apply_category_folder())
        row.addWidget(self.category_combo, 1)
        root.addLayout(row)

        row = QHBoxLayout()
        self.record_button = QPushButton()
        self.record_button.setMinimumWidth(130)
        self.record_button.clicked.connect(self.toggle)
        row.addWidget(self.record_button)
        self.time_label = QLabel("0:00")
        self.time_label.setMinimumWidth(48)
        self.time_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(self.time_label)
        self.meter = QProgressBar()
        self.meter.setRange(0, 100)
        self.meter.setTextVisible(False)
        self.meter.setMaximumHeight(12)
        row.addWidget(self.meter, 1)
        root.addLayout(row)

        self.status = QLabel(tr("Press Record, then start the video or sound you want to capture."))
        self.status.setWordWrap(True)
        self.status.setObjectName("muted")
        root.addWidget(self.status)

        buttons = QDialogButtonBox()
        self.open_button = buttons.addButton(tr("Open folder"), QDialogButtonBox.ActionRole)
        self.open_button.setIcon(icon("folder"))
        self.open_button.setEnabled(False)
        self.open_button.clicked.connect(self._open_folder)
        close = buttons.addButton(QDialogButtonBox.Close)
        close.clicked.connect(self.close)
        root.addWidget(buttons)
        self._update_controls()

    def refresh_sources(self):
        """Reloads the recording sources, e.g. after an app started playing, and keeps the selection."""
        wanted = self.source_combo.currentData() or self.win.settings.get("record_source") or recorder.DEFAULT_MONITOR
        self.source_combo.clear()
        for key, label in recorder.list_sources(self.win.router):
            self.source_combo.addItem(label, key)
        index = self.source_combo.findData(wanted)
        self.source_combo.setCurrentIndex(max(index, 0))

    def refresh_categories(self, wanted=None):
        """Reloads the category list and selects the given category, or keeps the current one."""
        if wanted is None:
            wanted = self.category_combo.currentData() if self.category_combo.count() else ""
        self.category_combo.blockSignals(True)
        self.category_combo.clear()
        self.category_combo.addItem(tr("No category"), "")
        for name in self.win.categories.names(self.win.sounds):
            self.category_combo.addItem(name, name)
        self.category_combo.setCurrentIndex(max(self.category_combo.findData(wanted or ""), 0))
        self.category_combo.blockSignals(False)
        self.category_combo.setEnabled(self.add_check.isChecked())
        self._apply_category_folder()

    def follow_category(self, category):
        """Selects the category chosen in the main window, unless a recording is running."""
        if self.recording is None and not self.busy:
            self.refresh_categories(category or "")

    def _apply_category_folder(self):
        """Saves into the folder of the category's sounds, if it has one, otherwise the chosen recording folder."""
        if self.recording is not None or self.busy:
            return
        category = self.category_combo.currentData()
        folder = recorder.category_folder(self.win.sounds, category)
        if folder is not None:
            self.folder_edit.setText(str(folder))
            self.folder_edit.setToolTip(tr("Folder of the category »{category}«", category=category))
        else:
            self.folder_edit.setText(self.win.settings.get("record_dir") or default_folder())
            self.folder_edit.setToolTip("")

    def new_name(self):
        """Suggests a file name with the current date and time."""
        self.name_edit.setText(f"{tr('Recording')} {datetime.now():%Y-%m-%d %H-%M-%S}")

    def _on_source_selected(self, _index):
        """Remembers the chosen source. App streams aren't remembered, they're gone after the app stops."""
        key = self.source_combo.currentData() or recorder.DEFAULT_MONITOR
        if not key.startswith(recorder.STREAM_PREFIX):
            self.win._set("record_source", key)

    def _on_add_toggled(self, value):
        self.category_combo.setEnabled(value)
        self.win._set("record_add", value)

    def _browse(self):
        folder = QFileDialog.getExistingDirectory(self, tr("Save recordings to"), self.folder_edit.text())
        if folder:
            self.folder_edit.setText(folder)

    def _open_folder(self):
        if self.last_saved:
            reveal(Path(self.last_saved))

    def is_recording(self):
        return self.recording is not None

    def toggle(self):
        if self.recording is None:
            self.start()
        else:
            self.stop()

    def start(self):
        """Starts recording from the selected source and updates the time and level meter every 100 ms."""
        if self.recording is not None or self.busy:
            return
        missing = recorder.missing_tools()
        if missing:
            self._show_status(tr("The following programs are missing: {tools}", tools=", ".join(missing)), True)
            return
        source = self.source_combo.currentData() or recorder.DEFAULT_MONITOR
        try:
            self.recording = recorder.Recording(source)
        except recorder.RecordError as e:
            self._show_status(tr("Could not start the recording: {error}", error=e), True)
            return
        self.meter.setValue(0)
        self._show_status(tr("Recording from »{source}« …", source=self.source_combo.currentText()))
        self.timer.start()
        self._update_controls()
        self.win.statusBar().showMessage("●  " + tr("Recording …"), 3000)

    def _job(self):
        """Collects where and how to save the recording.

        Returns:
            The folder, format, target path, category (None to not add it to the list) and whether to trim.
        """
        folder = Path(self.folder_edit.text().strip() or default_folder()).expanduser()
        fmt = self.format_combo.currentData() or "mp3"
        stem = recorder.safe_name(self.name_edit.text())
        target = recorder.unique_path(folder, stem, fmt)
        category = self.category_combo.currentData() if self.add_check.isChecked() else None
        return folder, fmt, target, category, self.trim_check.isChecked()

    def stop(self, wait=False):
        """Stops recording and saves it in the background, then adds it to the sound list if wanted.
        The folder is only remembered if it isn't the category's folder.

        Args:
            wait: Save in this thread, e.g. when the app is quitting.
        """
        rec = self.recording
        if rec is None:
            return
        self.recording = None
        self.timer.stop()
        self.meter.setValue(0)
        try:
            rec.stop()
        except recorder.RecordError as e:
            self._update_controls()
            self._show_status(tr("Could not record: {error}", error=e), True)
            return
        folder, fmt, target, category, trim = self._job()
        if recorder.category_folder(self.win.sounds, category) != folder:
            self.win._set("record_dir", str(folder))
        self.saving_name = self.name_edit.text()
        self.busy = True
        self._update_controls()
        self._show_status(tr("Saving …"))

        def work():
            try:
                saved = recorder.encode(rec.raw, target, fmt, trim)
                self.bridge.saved.emit(str(saved), "\x00" if category is None else category)
            except (recorder.RecordError, OSError) as e:
                self.bridge.failed.emit(str(e))
            finally:
                rec.discard()

        if wait:
            work()
        else:
            threading.Thread(target=work, daemon=True).start()

    def _on_saved(self, path, category):
        """Adds the saved recording to the sound list if wanted. A NUL character as category means don't add it."""
        self.busy = False
        self.last_saved = path
        if category != "\x00":
            self.win.add_recording(path, Path(path).stem, category)
        self._show_status(tr("Saved: {path}", path=path))
        # Keeps a name that was already typed for the next recording.
        if self.name_edit.text() == self.saving_name:
            self.new_name()
        self._update_controls()

    def _on_failed(self, error):
        self.busy = False
        self._show_status(tr("Could not save the recording: {error}", error=error), True)
        self._update_controls()

    def _tick(self):
        """Updates the time and level meter. Ends the recording if the source went away."""
        rec = self.recording
        if rec is None:
            return
        self.time_label.setText(fmt_duration(rec.seconds()))
        self.meter.setValue(recorder.level_percent(rec.level()))
        if not rec.running():
            self._show_status(tr("The source stopped – the recording was ended."), True)
            self.stop()

    def _show_status(self, text, error=False):
        """Shows a message in the dialog. Errors are shown in red and in the main window's status bar too."""
        self.status.setText(("⚠  " if error else "") + text)
        self.status.setStyleSheet(f"color: {DANGER};" if error else "")
        if error:
            self.win.statusBar().showMessage("⚠  " + text, 6000)

    def _update_controls(self):
        """Enables and labels the controls for the current state: idle, recording or saving."""
        recording = self.recording is not None
        if recording:
            self.record_button.setText("■  " + tr("Stop"))
            self.record_button.setObjectName("danger")
        else:
            self.record_button.setText("●  " + tr("Record"))
            self.record_button.setObjectName("primary")
            self.time_label.setText("0:00")
        self.record_button.style().unpolish(self.record_button)
        self.record_button.style().polish(self.record_button)
        self.record_button.setEnabled(not self.busy)
        for w in (self.source_combo, self.refresh_button, self.format_combo):
            w.setEnabled(not recording and not self.busy)
        self.open_button.setEnabled(bool(self.last_saved))
        self.setWindowTitle(("●  " + tr("Recording …")) if recording else tr("Record"))

    def showEvent(self, event):
        """Selects the category of the main window when the dialog is opened again."""
        super().showEvent(event)
        if self.recording is None and not self.busy:
            self.refresh_categories(self.win.proxy.category or "")

    def reject(self):
        """Closing the dialog, also with Esc, stops and saves a running recording."""
        if self.recording is not None:
            self.stop()
        super().reject()

    def shutdown(self):
        """Stops and saves a running recording before the app quits."""
        if self.recording is not None:
            self.stop(wait=True)
