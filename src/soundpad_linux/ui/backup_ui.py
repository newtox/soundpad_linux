import threading
from datetime import date
from pathlib import Path

from PySide6.QtCore import QObject, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtWidgets import QFileDialog, QMessageBox, QProgressDialog

from .. import backup
from ..constants import APP_NAME
from ..i18n import tr


def default_folder():
    """The suggested folder for restored sound files: a folder in the music folder."""
    music = QStandardPaths.writableLocation(QStandardPaths.MusicLocation) or str(Path.home())
    return str(Path(music) / APP_NAME)


class Bridge(QObject):
    progress = Signal(int, int)
    done = Signal(object)
    failed = Signal(str)


class BackupActions(QObject):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.stop = threading.Event()
        self.dialog = None
        self.on_done = None
        self.bridge = Bridge(self)
        self.bridge.progress.connect(self._on_progress)
        self.bridge.done.connect(self._on_done)
        self.bridge.failed.connect(self._on_failed)

    def _run(self, label, work, on_done):
        """Runs the work in a background thread with a progress dialog that can cancel it.
        on_done gets the result in the UI thread.

        Args:
            label: The text of the progress dialog.
            work: Called with a progress callback and a cancelled check. Its result goes to on_done.
            on_done: Called with the result when the work has finished.
        """
        self.stop.clear()
        self.on_done = on_done
        self.dialog = QProgressDialog(label, tr("Cancel"), 0, 100, self.win)
        self.dialog.setWindowTitle(APP_NAME)
        self.dialog.setWindowModality(Qt.WindowModal)
        self.dialog.setMinimumDuration(0)
        self.dialog.setAutoClose(False)
        self.dialog.setAutoReset(False)
        self.dialog.canceled.connect(self.stop.set)
        self.dialog.show()

        def target():
            try:
                self.bridge.done.emit(work(self.bridge.progress.emit, self.stop.is_set))
            except backup.Cancelled:
                self.bridge.failed.emit("")
            except Exception as e:
                self.bridge.failed.emit(str(e) or e.__class__.__name__)

        threading.Thread(target=target, daemon=True).start()

    def _close(self):
        if self.dialog is not None:
            self.dialog.close()
            self.dialog.deleteLater()
            self.dialog = None

    def _on_progress(self, done, total):
        if self.dialog is not None and total:
            self.dialog.setValue(min(100, done * 100 // total))

    def _on_done(self, result):
        self._close()
        self.on_done(result)

    def _on_failed(self, error):
        """Closes the progress dialog and shows the error. A cancelled job fails silently."""
        self._close()
        if error:
            QMessageBox.critical(self.win, APP_NAME, error)

    def create(self):
        """Asks where to save and creates a backup of all sounds, see backup.create_backup()."""
        win = self.win
        if not win.sounds:
            QMessageBox.information(win, APP_NAME, tr("There are no sounds to export."))
            return
        start = str(Path(win.settings["last_dir"]) / f"{APP_NAME}-{date.today().isoformat()}.zip")
        path, _ = QFileDialog.getSaveFileName(win, tr("Create backup"), start,
                                              f"{tr('Backup')} (*.zip);;{tr('All files')} (*)")
        if not path:
            return
        if not path.lower().endswith(".zip"):
            path += ".zip"
        win._set("last_dir", str(Path(path).parent))
        sounds = [dict(s) for s in win.sounds]
        settings, categories = dict(win.settings), dict(win.categories.data)

        def work(progress, cancelled):
            return backup.create_backup(path, settings, sounds, categories, progress, cancelled)

        def done(result):
            count, missing = result
            text = tr("Backup saved with {n} sound files.", n=count)
            if missing:
                text += "\n\n" + tr("{n} sounds were not found and are only saved as entries.", n=len(missing))
            QMessageBox.information(win, tr("Create backup"), text)

        self._run(tr("Creating backup …"), work, done)

    def restore(self):
        """Restores a backup: asks for the folder for the sound files and whether to replace or add,
        then extracts the files and adds the sounds.
        """
        win = self.win
        path, _ = QFileDialog.getOpenFileName(win, tr("Restore backup"), win.settings["last_dir"],
                                              f"{tr('Backup')} (*.zip);;{tr('All files')} (*)")
        if not path:
            return
        win._set("last_dir", str(Path(path).parent))
        try:
            data = backup.read_backup(path)
        except backup.BackupError as e:
            QMessageBox.critical(win, APP_NAME, tr("This is not a Soundpad_Linux backup:") + f"\n{e}")
            return
        files = sum(1 for s in data["sounds"] if s["file"])
        QMessageBox.information(win, tr("Restore backup"), tr(
            "The backup contains {n} sounds. In the next step, choose the folder the sound files are copied to.",
            n=len(data["sounds"])))
        folder = QFileDialog.getExistingDirectory(win, tr("Folder for the sound files"), default_folder())
        if not folder:
            return
        mode = win._ask_import_mode()
        if mode is None:
            return

        def work(progress, cancelled):
            return backup.restore_files(path, data, folder, progress, cancelled)

        def done(items):
            win.apply_backup(items, data, mode)

        if files:
            self._run(tr("Restoring backup …"), work, done)
        else:
            QTimer.singleShot(0, lambda: done(work(None, None)))
