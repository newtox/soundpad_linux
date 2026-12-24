import os
import random
import shutil
import sys
import time
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QGuiApplication, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QSystemTrayIcon,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import __version__, desktop_entry, pwgraph, updater
from ..audio import AudioRouter
from ..categories import Categories
from ..config import load_config, save_config
from ..constants import (
    APP_ID,
    APP_NAME,
    AUDIO_EXT,
    DEFAULT_SINK,
    EASYEFFECTS_SOURCE,
    INJECT_NODE_PREFIX,
    MIX_SINK,
    ROUTING_INJECT,
    ROUTING_VIRTUAL,
    VIRTUAL_MIC_LABEL,
)
from ..files import move_to_category, move_to_trash, remove_empty_dir, rename_file
from ..i18n import available_languages, tr
from ..ipc import CommandServer
from ..models import CATEGORY_COLUMN, FilterProxy, SoundModel
from ..player import Player, Prober
from ..spl import is_windows_path, parse_spl, parse_spl_styles, resolve_missing, write_spl
from ..theme import DANGER, apply_theme, colors_for
from ..util import fmt_duration
from .backup_ui import BackupActions
from .category_dialog import CategoryDialog
from .delegates import CategoryChipDelegate, CategoryListDelegate
from .emoji import emoji_icon
from .icons import icon, pixmap
from .locate import install_path, reveal, show_location_label
from .record_dialog import RecordDialog
from .update import Updater
from .widgets import (
    ALL,
    COLOR_ROLE,
    COUNT_ROLE,
    ICON_PATH,
    ICON_ROLE,
    VALUE_ROLE,
    CategoryList,
    SoundTable,
    VolumeSlider,
    app_icon,
)

REPO_URL = "https://github.com/newtox/soundpad_linux"


def audio_filter():
    """The file dialog filter for all supported audio formats."""
    patterns = " ".join(f"*{e}" for e in sorted(AUDIO_EXT))
    return f"{tr('Audio files')} ({patterns});;{tr('All files')} (*)"


def cli_command():
    """The command that controls this Soundpad_Linux from a terminal or hotkey:
    the AppImage, the installed program or Python with the module.
    """
    appimage = os.environ.get("APPIMAGE")
    if appimage:
        return f'"{appimage}"' if " " in appimage else appimage
    if shutil.which(APP_ID):
        return APP_ID
    return f"{sys.executable} -m soundpad_linux"


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings, self.sounds, category_data = load_config()
        self.categories = Categories(category_data)
        apply_theme(self.settings["theme"])

        self.router = AudioRouter()
        self.player = Player()
        self.prober = Prober()
        self.save_timer = QTimer(self, singleShot=True, interval=400)
        self.save_timer.timeout.connect(self._save_now)
        self.cleaned_up = False
        self.quitting = False
        self.update_path = None
        self.icon_targets = []
        self.updater = Updater(self)
        self.backups = BackupActions(self)
        self.record_dialog = None

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.setAcceptDrops(True)

        self.model = SoundModel(self.sounds)
        self.model.edited.connect(self._on_edited)
        self.model.renamed.connect(self._on_renamed)
        self.proxy = FilterProxy()
        self.proxy.setSourceModel(self.model)

        self._build_menu()
        self._build_toolbar()
        self._build_ui()
        self._build_tray()
        self._build_shortcuts()

        self.server = CommandServer(self)
        self.server.received.connect(self.handle_command)
        self.player.changed.connect(self._on_player_changed)
        self.player.notice.connect(lambda text: self.statusBar().showMessage("⚠  " + text, 6000))
        self.prober.probed.connect(self._on_probed)

        self.apply_icons()
        self._set_start_size()
        self._init_audio()
        self._refresh_categories()
        self._probe_unknown()
        QTimer.singleShot(800, self._offer_app_menu)
        if self.settings["update_check"]:
            QTimer.singleShot(8000, lambda: self.updater.check_now(manual=False))

    def _mark(self, target, name):
        """Remembers which icon the widget or action gets, so it can be redrawn when the theme changes."""
        self.icon_targets.append((target, name))
        return target

    def apply_icons(self):
        """Redraws all icons in the current theme's colors."""
        for target, name in self.icon_targets:
            if isinstance(target, QLabel):
                target.setPixmap(pixmap(name, size=16))
            else:
                target.setIcon(icon(name))
        if self.tray is not None:
            self.tray.setIcon(app_icon())

    def _icon_label(self, name, text):
        """A label with an icon in front of it."""
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        glyph = self._mark(QLabel(), name)
        label = QLabel(text)
        row.addWidget(glyph)
        row.addWidget(label, 1)
        box.label = label
        return box

    def _action(self, text, slot, shortcut=None, menu=None, icon_name=None):
        """Creates a menu or toolbar action with an optional shortcut and icon, and adds it to the menu if given."""
        a = QAction(text, self)
        if icon_name:
            self._mark(a, icon_name)
        a.triggered.connect(lambda _checked=False: slot())
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        if menu is not None:
            menu.addAction(a)
        return a

    def _build_menu(self):
        bar = self.menuBar()

        m = bar.addMenu(tr("&File"))
        self._action(tr("Add sounds …"), self.add_files_dialog, "Ctrl+O", m, "add_sounds")
        self._action(tr("Add folder …"), self.add_folder_dialog, "Ctrl+Shift+O", m, "add_folder")
        self._action(tr("Import Soundpad list (.spl) …"), self.import_spl_dialog, "Ctrl+I", m, "import")
        self._action(tr("Export Soundpad list (.spl) …"), self.export_spl_dialog, "Ctrl+E", m, "export")
        self._action(tr("Find missing files …"), self.find_missing_dialog, None, m, "find")
        m.addSeparator()
        self._action(tr("Create backup …"), self.backups.create, None, m, "backup")
        self._action(tr("Restore backup …"), self.backups.restore, None, m, "restore")
        m.addSeparator()
        self._action(tr("New category …"), self.new_category, "Ctrl+N", m, "tag")
        m.addSeparator()
        self._action(tr("Record …"), self.show_recorder, "Ctrl+Shift+R", m, "record")
        m.addSeparator()
        if os.environ.get("APPIMAGE"):
            self._action(tr("Add to application menu"), self.add_to_app_menu, None, m, "menu_add")
            self._action(tr("Remove from application menu"), self.remove_from_app_menu, None, m, "menu_remove")
            m.addSeparator()
        self._action(tr("Quit"), self.quit_app, "Ctrl+Q", m, "quit")

        m = bar.addMenu(tr("&Playback"))
        self._action(tr("Play selected"), self.play_selected, None, m, "play")
        self._action(tr("Play random sound"), self.play_random, "Ctrl+R", m, "random")
        self._action(tr("Stop all"), self.player.stop_all, None, m, "stop")

        m = bar.addMenu(tr("&View"))
        theme_menu = m.addMenu(tr("Theme"))
        self._mark(theme_menu.menuAction(), "theme")
        group = QActionGroup(self)
        for key, label in (("dark", tr("Dark")), ("light", tr("Light")), ("system", tr("System"))):
            a = self._action(label, lambda _c=False, k=key: self.set_theme(k), None, theme_menu)
            a.setCheckable(True)
            a.setChecked(self.settings["theme"] == key)
            group.addAction(a)

        lang_menu = m.addMenu(tr("Language"))
        self._mark(lang_menu.menuAction(), "language")
        group = QActionGroup(self)
        for code, label in available_languages().items():
            a = self._action(label, lambda _c=False, c=code: self.set_language(c), None, lang_menu)
            a.setCheckable(True)
            a.setChecked(self.settings["language"] == code)
            group.addAction(a)

        m.addSeparator()
        self.tray_action = self._action(tr("Minimize to tray on close"), lambda v: self._set("tray", v), None, m)
        self.tray_action.setCheckable(True)
        self.tray_action.setChecked(bool(self.settings["tray"]))
        move_files = self._action(
            tr("Move files when changing category"), lambda v: self._set("move_files_with_category", v), None, m
        )
        move_files.setCheckable(True)
        move_files.setChecked(bool(self.settings["move_files_with_category"]))

        m = bar.addMenu(tr("&Help"))
        self._action(tr("Project on GitHub"), lambda: QDesktopServices.openUrl(QUrl(REPO_URL)), None, m, "github")
        self._action(show_location_label(), self.show_location, None, m, "folder")
        m.addSeparator()
        self._action(tr("Check for updates …"), lambda: self.updater.check_now(manual=True), None, m, "update")
        auto = self._action(tr("Check for updates at start"), lambda v: self._set("update_check", v), None, m)
        auto.setCheckable(True)
        auto.setChecked(bool(self.settings["update_check"]))
        m.addSeparator()
        self._action(tr("About {app}", app=APP_NAME), self.show_about, None, m, "info")

    def _build_toolbar(self):
        tb = self.toolbar = QToolBar(tr("Toolbar"))
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        tb.toggleViewAction().setVisible(False)
        self.addToolBar(tb)
        for text, slot, name in (
            (tr("Add sounds"), self.add_files_dialog, "add_sounds"),
            (tr("Add folder"), self.add_folder_dialog, "add_folder"),
            (tr("Import .spl"), self.import_spl_dialog, "import"),
            (tr("Find missing"), self.find_missing_dialog, "find"),
            (tr("New category"), self.new_category, "tag"),
        ):
            tb.addAction(self._action(text, slot, icon_name=name))
        tb.addSeparator()
        tb.addAction(self._action(tr("Random"), self.play_random, icon_name="random"))
        tb.addAction(self._action(tr("Record"), self.show_recorder, icon_name="record"))

    def _set_start_size(self):
        """Makes the window wide enough for the whole toolbar, but not larger than the screen."""
        # Without polishing, the size hint doesn't include the stylesheet's font and padding yet.
        self.toolbar.ensurePolished()
        for button in self.toolbar.findChildren(QToolButton):
            button.ensurePolished()
        size = QSize(max(1060, self.toolbar.sizeHint().width()), 720)
        self.resize(size.boundedTo(self.screen().availableSize()))

    def _build_ui(self):
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(10, 4, 10, 6)
        root.setSpacing(8)
        root.addWidget(self._build_library(), 1)
        root.addLayout(self._build_now_playing())
        root.addWidget(self._build_audio_box())
        self.setCentralWidget(central)

        self.audio_status = QLabel()
        self.audio_status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.statusBar().addPermanentWidget(self.audio_status)

    def _build_library(self):
        splitter = QSplitter(Qt.Horizontal)

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        title = QLabel(tr("Categories"))
        title.setObjectName("muted")
        title.setStyleSheet("font-weight: 700; padding: 2px 4px;")
        ll.addWidget(title)
        self.cat_list = CategoryList()
        self.cat_list.setItemDelegate(CategoryListDelegate(self.cat_list))
        self.cat_list.setMinimumWidth(190)
        self.cat_list.currentItemChanged.connect(self._on_category_changed)
        self.cat_list.itemDoubleClicked.connect(lambda item: self.edit_category(item.data(VALUE_ROLE)))
        self.cat_list.soundsDropped.connect(self._on_sounds_dropped)
        self.cat_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.cat_list.customContextMenuRequested.connect(self._category_context_menu)
        ll.addWidget(self.cat_list, 1)
        splitter.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search …  (Ctrl+F)"))
        self._mark(self.search.addAction(QIcon(), QLineEdit.LeadingPosition), "find")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.proxy.set_text)
        self.search.returnPressed.connect(self._play_first_visible)
        rl.addWidget(self.search)

        self.table = SoundTable()
        self.table.setModel(self.proxy)
        self.table.setItemDelegateForColumn(CATEGORY_COLUMN, CategoryChipDelegate(self.categories, self.table))
        self.table.setSortingEnabled(True)
        self.table.sortByColumn(0, Qt.AscendingOrder)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditKeyPressed)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.setWordWrap(False)
        hh = self.table.horizontalHeader()
        hh.setHighlightSections(False)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        for col, width in ((0, 60), (2, 170), (3, 80), (4, 80)):
            hh.setSectionResizeMode(col, QHeaderView.Interactive)
            self.table.setColumnWidth(col, width)
        self.table.doubleClicked.connect(lambda _i: self.play_selected())
        self.table.playRequested.connect(self.play_selected)
        self.table.deleteRequested.connect(self.remove_selected)
        self.table.deleteFileRequested.connect(self.delete_selected_files)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._sound_context_menu)
        rl.addWidget(self.table)

        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([220, 840])
        return splitter

    def _build_now_playing(self):
        row = QHBoxLayout()
        play_btn = QPushButton("▶  " + tr("Play"))
        play_btn.setObjectName("primary")
        play_btn.clicked.connect(self.play_selected)
        row.addWidget(play_btn)
        stop_btn = QPushButton("■  " + tr("Stop"))
        stop_btn.setObjectName("danger")
        stop_btn.clicked.connect(self.player.stop_all)
        row.addWidget(stop_btn)
        self.progress = QProgressBar()
        self.progress.setTextVisible(True)
        self.progress.setFormat(tr("Ready"))
        self.progress.setValue(0)
        row.addWidget(self.progress, 1)
        return row

    def _build_audio_box(self):
        box = QGroupBox(tr("Audio"))
        g = QGridLayout(box)
        g.setHorizontalSpacing(12)

        g.addWidget(self._icon_label("mode", tr("Mode:")), 0, 0)
        self.mode_combo = QComboBox()
        self.mode_combo.addItem(tr("Virtual microphone »{device}«", device=VIRTUAL_MIC_LABEL), ROUTING_VIRTUAL)
        self.mode_combo.addItem(tr("Inject into my microphone (experimental)"), ROUTING_INJECT)
        self.mode_combo.setCurrentIndex(max(self.mode_combo.findData(self.settings["routing"]), 0))
        self.mode_combo.setToolTip(tr(
            "Virtual microphone: creates a new input device that you select in Discord or your game.\n"
            "Inject: no new device – sounds are sent directly to every app that records from your microphone."
        ))
        self.mode_combo.activated.connect(self._on_mode_selected)
        g.addWidget(self.mode_combo, 0, 1)

        self.mic_box = self._icon_label("mic", "")
        self.mic_label = self.mic_box.label
        g.addWidget(self.mic_box, 1, 0)
        self.mic_combo = QComboBox()
        self.mic_combo.setMinimumWidth(300)
        self.mic_combo.activated.connect(self._on_mic_selected)
        g.addWidget(self.mic_combo, 1, 1)
        self.refresh_button = QPushButton()
        self._mark(self.refresh_button, "reload")
        self._reset_refresh_button()
        self.refresh_button.setToolTip(
            tr("Refresh the device list and reconnect the microphone (e.g. after starting EasyEffects)")
        )
        self.refresh_button.clicked.connect(self._reconnect_audio)
        g.addWidget(self.refresh_button, 1, 2)

        self.monitor_check = QCheckBox(tr("Hear sounds myself on:"))
        self._mark(self.monitor_check, "headphones")
        self.monitor_check.setChecked(bool(self.settings["monitor_enabled"]))
        self.monitor_check.toggled.connect(self._on_monitor_toggled)
        g.addWidget(self.monitor_check, 2, 0)
        self.sink_combo = QComboBox()
        self.sink_combo.activated.connect(self._on_sink_selected)
        g.addWidget(self.sink_combo, 2, 1)
        self.overlap_check = QCheckBox(tr("Play multiple sounds at once"))
        self.overlap_check.setChecked(bool(self.settings["overlap"]))
        self.overlap_check.toggled.connect(lambda v: self._set("overlap", v))
        g.addWidget(self.overlap_check, 2, 2)

        self.vol_others = VolumeSlider(self.settings["vol_others"], lambda v: self._set("vol_others", v))
        self.vol_self = VolumeSlider(self.settings["vol_self"], lambda v: self._set("vol_self", v))
        g.addWidget(self._icon_label("megaphone", tr("Volume for others:")), 3, 0)
        g.addWidget(self.vol_others, 3, 1)
        g.addWidget(self.vol_others.label, 3, 2)
        g.addWidget(self._icon_label("speaker", tr("Volume for me:")), 4, 0)
        g.addWidget(self.vol_self, 4, 1)
        g.addWidget(self.vol_self.label, 4, 2)
        g.setColumnStretch(1, 1)
        return box

    def _build_tray(self):
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip(APP_NAME)
        menu = QMenu(self)
        self._mark(menu.addAction(tr("Show"), self._show_window), "window")
        self._mark(menu.addAction(tr("Stop"), self.player.stop_all), "stop")
        self._mark(menu.addAction(tr("Play random sound"), self.play_random), "random")
        self._mark(menu.addAction(tr("Start/stop recording"), self.toggle_recording), "record")
        menu.addSeparator()
        self._mark(menu.addAction(tr("Quit"), self.quit_app), "quit")
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self._toggle_window() if reason == QSystemTrayIcon.Trigger else None
        )
        self.tray.show()

    def _build_shortcuts(self):
        QShortcut(QKeySequence("Esc"), self, activated=self.player.stop_all)
        QShortcut(QKeySequence.Find, self, activated=lambda: (self.search.setFocus(), self.search.selectAll()))

    def set_theme(self, name):
        """Applies and saves the theme and repaints what isn't styled by the stylesheet."""
        self._set("theme", name)
        apply_theme(name)
        self.apply_icons()
        self._update_audio_status()
        self.cat_list.viewport().update()
        self.table.viewport().update()

    def set_language(self, code):
        """Saves the language and offers to restart, because it only applies at startup."""
        if code == self.settings["language"]:
            return
        self._set("language", code)
        answer = QMessageBox.question(
            self, APP_NAME, tr("The language will change after a restart. Restart now?"),
        )
        if answer == QMessageBox.Yes:
            self.restart_app()

    def add_to_app_menu(self):
        try:
            desktop_entry.install(os.environ["APPIMAGE"], ICON_PATH)
        except (OSError, KeyError) as e:
            QMessageBox.warning(self, APP_NAME, tr("Could not create the menu entry: {error}", error=e))
            return
        QMessageBox.information(
            self, APP_NAME,
            tr("{app} is now in your application menu. If you move the AppImage, add it again.", app=APP_NAME),
        )

    def remove_from_app_menu(self):
        desktop_entry.remove()
        self.statusBar().showMessage(tr("Menu entry removed."), 5000)

    def _offer_app_menu(self):
        """Asks once whether to add the AppImage to the application menu, if it isn't there yet."""
        appimage = os.environ.get("APPIMAGE")
        if not appimage or self.settings.get("menu_entry_asked") or desktop_entry.is_installed(appimage):
            return
        self._set("menu_entry_asked", True)
        answer = QMessageBox.question(
            self, APP_NAME, tr("Add {app} to your application menu?", app=APP_NAME),
        )
        if answer == QMessageBox.Yes:
            self.add_to_app_menu()

    def show_location(self):
        """Shows the AppImage or install folder in the file manager, or its path if that doesn't work."""
        path = install_path()
        if not reveal(path):
            QMessageBox.information(self, APP_NAME, str(path))

    def restart_app(self):
        """Cleans up and starts the app again in this process."""
        self.quitting = True
        self.cleanup()
        os.execv(sys.executable, [sys.executable, "-m", "soundpad_linux"])

    def show_about(self):
        QMessageBox.about(
            self, tr("About {app}", app=APP_NAME),
            f"<h3>{APP_NAME} {__version__}</h3>"
            f"<p>{tr('Soundboard for Linux with a virtual microphone and Soundpad list import.')}</p>"
            f'<p><a href="{REPO_URL}">{REPO_URL}</a></p>'
            f"<p>{tr('Unofficial project, not affiliated with Soundpad or Leppsoft.')}</p>",
        )

    def handle_command(self, cmd):
        """Runs a command from the command line or a second instance: play by number or title,
        random, stop, record or show the window. A newer instance asking to show makes this one quit.

        Args:
            cmd: The command with its "cmd" key and its arguments, see app.command_from_args().
        """
        c = cmd.get("cmd")
        if c == "play":
            s = self._by_id(cmd.get("id"))
            if s:
                self.play(s)
        elif c == "play_title":
            q = str(cmd.get("title", "")).lower().strip()
            matches = [s for s in self.sounds if s["title"].lower() == q] or [
                s for s in self.sounds if q and q in s["title"].lower()
            ]
            if matches:
                self.play(matches[0])
        elif c == "random":
            self.play_random()
        elif c == "stop":
            self.player.stop_all()
        elif c == "record":
            self.toggle_recording()
        elif c == "show":
            if updater.is_newer(str(cmd.get("version", "0"))):
                self.quit_app()
            else:
                self._show_window()

    def _init_audio(self):
        """Warns about missing programs, fills the device lists, picks a microphone on the first start
        and sets up the routing.
        """
        missing = Player.missing_tools()
        if missing:
            QMessageBox.warning(
                self, APP_NAME,
                tr("The following programs are missing: {tools}", tools=", ".join(missing))
                + "\n\n" + tr("Install with:") + "\n  sudo dnf install ffmpeg pulseaudio-utils",
            )
        self._fill_devices()
        if self.settings["mic"] is None:
            mic = self._auto_mic()
            self.settings["mic"] = mic
            self._schedule_save()
            self.mic_combo.setCurrentIndex(max(self.mic_combo.findData(mic), 0))
        self._apply_routing()

    def _injecting(self):
        """Whether sounds are injected into the apps recording from the microphone, instead of the virtual mic."""
        return self.settings["routing"] == ROUTING_INJECT

    def _apply_routing(self):
        """Sets up the audio for the current mode: the virtual microphone with the real one mixed in,
        or nothing for inject mode, which links each playback by itself.
        """
        self.router.error = ""
        if self._injecting():
            self.router.teardown()
        else:
            if not self.router.ready:
                self.router.setup()
            self.router.set_mic(self.settings["mic"])
        self.mic_label.setText(tr("Microphone (inject into):") if self._injecting() else tr("Microphone (mixed in):"))
        self._update_audio_status()

    def _on_mode_selected(self, _index):
        self._set("routing", self.mode_combo.currentData() or ROUTING_VIRTUAL)
        self._apply_routing()

    def _auto_mic(self):
        """The microphone to pick on the first start: EasyEffects' output if it exists, otherwise the default."""
        names = [self.mic_combo.itemData(i) for i in range(self.mic_combo.count())]
        if EASYEFFECTS_SOURCE in names:
            return EASYEFFECTS_SOURCE
        return self.router.default_source() or ""

    def _fill_devices(self):
        """Fills the microphone and output lists. EasyEffects comes first, monitors last.
        A saved device that isn't connected stays in the list, marked as such.
        """
        has_pactl = self.router.available()

        mic = self.settings["mic"]
        self.mic_combo.clear()
        self.mic_combo.addItem(tr("No microphone (sounds only)"), "")
        sources = self.router.list_devices("sources") if has_pactl else []
        sources.sort(key=lambda d: (d[0] != EASYEFFECTS_SOURCE, d[0].endswith(".monitor"), d[1].lower()))
        for name, desc in sources:
            is_monitor = name.endswith(".monitor") and "monitor" not in desc.lower()
            self.mic_combo.addItem(f"{desc}  ({tr('Monitor')})" if is_monitor else desc, name)
        if mic and self.mic_combo.findData(mic) < 0:
            self.mic_combo.addItem(f"{mic}  ({tr('not available')})", mic)
        self.mic_combo.setCurrentIndex(max(self.mic_combo.findData(mic or ""), 0))

        sink = self.settings["monitor_sink"]
        self.sink_combo.clear()
        self.sink_combo.addItem(tr("Default output"), DEFAULT_SINK)
        for name, desc in (self.router.list_devices("sinks") if has_pactl else []):
            self.sink_combo.addItem(desc, name)
        if sink and self.sink_combo.findData(sink) < 0:
            self.sink_combo.addItem(f"{sink}  ({tr('not available')})", sink)
        self.sink_combo.setCurrentIndex(max(self.sink_combo.findData(sink), 0))
        self.sink_combo.setEnabled(self.monitor_check.isChecked())

    def _reset_refresh_button(self):
        self.refresh_button.setText(tr("Reconnect"))
        self.refresh_button.setStyleSheet("")

    def _flash_refresh_button(self, ok):
        """Shows briefly on the reconnect button whether it worked."""
        color = "#2fb67c" if ok else DANGER
        self.refresh_button.setText(("✔  " + tr("Connected")) if ok else ("⚠  " + tr("Failed")))
        self.refresh_button.setStyleSheet(f"QPushButton {{ border-color: {color}; color: {color}; font-weight: 700; }}")
        QTimer.singleShot(2500, self._reset_refresh_button)

    def _reconnect_audio(self):
        """Reloads the devices, sets up the routing again and shows the result."""
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self._fill_devices()
            self._apply_routing()
            ok, message = self._reconnect_summary()
        finally:
            QApplication.restoreOverrideCursor()
        self._flash_refresh_button(ok)
        self.statusBar().showMessage(("✔  " if ok else "⚠  ") + message, 8000)

    def _reconnect_summary(self):
        """Whether the audio works after reconnecting, and a message saying what's connected.

        Returns:
            Whether it worked, and the message.
        """
        mic = self.settings["mic"]
        mic_text = self.mic_combo.currentText()
        if self._injecting():
            missing = pwgraph.missing_tools()
            if missing:
                return False, tr("{tools} not found – please install 'pipewire-utils'.", tools=", ".join(missing))
            if not mic:
                return False, tr("No microphone selected – sounds are only played for you.")
            apps = pwgraph.recorder_apps(pwgraph.dump(), mic, INJECT_NODE_PREFIX)
            if not apps:
                return True, tr("Reconnected – no app is recording from »{mic}« right now.", mic=mic_text)
            return True, tr("Reconnected – recording from »{mic}«: {apps}", mic=mic_text, apps=", ".join(apps))
        if not self.router.ready or self.router.error:
            return False, self.router.error or tr("Audio routing is not active")
        return True, tr(
            "Reconnected – {inputs} input and {outputs} output devices found.",
            inputs=self.mic_combo.count() - 1, outputs=self.sink_combo.count() - 1,
        )

    def _set_status(self, text, error=False):
        """Shows a line under the audio settings, in red for errors."""
        self.audio_status.setText(("⚠  " if error else "✔  ") + text)
        colors = colors_for(self.settings["theme"])
        if error:
            self.audio_status.setStyleSheet(f"color: {DANGER};")
        else:
            self.audio_status.setStyleSheet(f"color: {colors['muted']};" if colors else "")

    def _update_audio_status(self):
        """Shows how the sounds reach others right now, or what's missing for it."""
        if self._injecting():
            missing = pwgraph.missing_tools()
            if missing:
                self._set_status(tr("{tools} not found – please install 'pipewire-utils'.",
                                    tools=", ".join(missing)), True)
            elif not self.settings["mic"]:
                self._set_status(tr("No microphone selected – sounds are only played for you."), True)
            else:
                self._set_status(tr(
                    "Sounds are injected into »{mic}« – every app recording from it (e.g. Discord) hears them.",
                    mic=self.mic_combo.currentText(),
                ))
            return
        if self.router.ready and not self.router.error:
            mic_text = self.mic_combo.currentText() if self.settings["mic"] else tr("no microphone")
            self.audio_status.setText(
                "✔  " + tr(
                    "Virtual microphone active – select »{device}« as input in Discord or your game.  "
                    "Mix: {mic} + sounds",
                    device=VIRTUAL_MIC_LABEL, mic=mic_text,
                )
            )
            colors = colors_for(self.settings["theme"])
            self.audio_status.setStyleSheet(f"color: {colors['muted']};" if colors else "")
        else:
            self.audio_status.setText("⚠  " + (self.router.error or tr("Audio routing is not active")))
            self.audio_status.setStyleSheet(f"color: {DANGER};")

    def _on_mic_selected(self, _index):
        mic = self.mic_combo.currentData() or ""
        self._set("mic", mic)
        self._apply_routing()

    def _on_sink_selected(self, _index):
        self._set("monitor_sink", self.sink_combo.currentData() or DEFAULT_SINK)

    def _on_monitor_toggled(self, value):
        self.sink_combo.setEnabled(value)
        self._set("monitor_enabled", value)

    def _set(self, key, value):
        """Changes a setting and saves soon."""
        self.settings[key] = value
        self._schedule_save()

    def _schedule_save(self):
        """Saves after a short delay, so many changes in a row are written once."""
        self.save_timer.start()

    def _save_now(self):
        """Saves right away and shows an error in the status bar if it fails."""
        try:
            save_config(self.settings, self.sounds, self.categories.data)
        except OSError as e:
            self.statusBar().showMessage(tr("Saving failed: {error}", error=e), 5000)

    def _on_edited(self):
        """A title or category was edited in the table: updates the category list and saves."""
        self._refresh_categories()
        self._schedule_save()

    def _by_id(self, sid):
        """The sound with this ID, or None. The ID may come as text from the command line."""
        try:
            sid = int(sid)
        except (TypeError, ValueError):
            return None
        return next((s for s in self.sounds if s["id"] == sid), None)

    def _selected_sounds(self):
        """The selected sounds, in list order."""
        rows = sorted({self.proxy.mapToSource(i).row() for i in self.table.selectionModel().selectedRows()})
        return [self.sounds[r] for r in rows]

    def _visible_sounds(self):
        """The sounds the filter shows, in the displayed order."""
        return [
            self.sounds[self.proxy.mapToSource(self.proxy.index(r, 0)).row()]
            for r in range(self.proxy.rowCount())
        ]

    def _probe_unknown(self, sounds=None):
        """Reads the length of the sounds that don't have one yet, in the background."""
        sounds = self.sounds if sounds is None else sounds
        self.prober.run(
            (s["id"], s["path"])
            for s in sounds
            if not s.get("duration") and s["id"] not in self.model.missing
        )

    def play(self, sound, only_self=False):
        """Plays the sound for others, through the virtual microphone or injected,
        and for yourself if listening is on, then counts the play.

        Args:
            sound: The sound.
            only_self: Only play it for yourself, at least at 60 % if your own volume is 0.
        """
        if not os.path.isfile(sound["path"]):
            self.statusBar().showMessage(tr("File not found: {path}", path=sound["path"]), 5000)
            return
        if Player.missing_tools():
            self.statusBar().showMessage(tr("ffmpeg/pacat are missing – cannot play sounds."), 5000)
            return
        targets = []
        vol_others = self.settings["vol_others"] / 100
        if not only_self:
            if self._injecting():
                if self.settings["mic"] and not pwgraph.missing_tools():
                    targets.append(("inject", self.settings["mic"], vol_others))
            elif self.router.ready:
                targets.append(("sink", MIX_SINK, vol_others))
        if self.settings["monitor_enabled"] or only_self:
            vol = self.settings["vol_self"] / 100 or (0.6 if only_self else 0)
            targets.append(("sink", self.settings["monitor_sink"] or DEFAULT_SINK, vol))
        if not self.player.play(sound, targets, self.settings["overlap"]):
            self.statusBar().showMessage(tr("No active output (volumes at 0 or routing disabled)."), 5000)
            return
        sound["plays"] = int(sound.get("plays", 0)) + 1
        self.model.update_row(self.model.row_of(sound["id"]))
        self._schedule_save()

    def play_selected(self):
        """Plays the first selected sound, or the one with the focus."""
        sel = self._selected_sounds()
        if not sel and self.table.currentIndex().isValid():
            sel = [self.sounds[self.proxy.mapToSource(self.table.currentIndex()).row()]]
        if sel:
            self.play(sel[0])

    def _play_first_visible(self):
        """Plays the first sound the filter shows, e.g. when pressing Enter in the search."""
        visible = self._visible_sounds()
        if visible:
            self.table.selectRow(0)
            self.play(visible[0])

    def play_random(self):
        """Plays a random sound from the ones the filter shows, skipping missing files."""
        pool = [s for s in self._visible_sounds() if s["id"] not in self.model.missing]
        if pool:
            self.play(random.choice(pool))

    def _on_player_changed(self):
        """Updates the bold rows and the progress bar for the newest playing sound."""
        self.model.set_playing(self.player.playing_ids())
        if not self.player.active:
            self.progress.setRange(0, 100)
            self.progress.setValue(0)
            self.progress.setFormat(tr("Ready"))
            return
        pb = self.player.active[-1]
        elapsed = time.monotonic() - pb.started
        extra = f"  (+{len(self.player.active) - 1})" if len(self.player.active) > 1 else ""
        if pb.duration:
            self.progress.setRange(0, 1000)
            self.progress.setValue(int(min(1.0, elapsed / pb.duration) * 1000))
            self.progress.setFormat(
                f"♪  {pb.title}   {fmt_duration(elapsed)} / {fmt_duration(pb.duration)}{extra}"
            )
        else:
            self.progress.setRange(0, 0)
            self.progress.setFormat(f"♪  {pb.title}{extra}")

    def _on_probed(self, sid, duration):
        """Saves the length read for a sound, and gives it to the playback if it's playing."""
        s = self._by_id(sid)
        if not s:
            return
        s["duration"] = round(duration, 3)
        self.model.update_row(self.model.row_of(sid))
        for pb in self.player.active:
            if pb.sound_id == sid and not pb.duration:
                pb.duration = duration
        self._schedule_save()

    def _current_category(self):
        """The selected category, None for all sounds."""
        item = self.cat_list.currentItem()
        value = item.data(VALUE_ROLE) if item else ALL
        return None if value == ALL else value

    def _refresh_categories(self):
        """Rebuilds the category list with the counts: all sounds, uncategorized if there are
        any, then the categories. Keeps the selection.
        """
        current = self.proxy.category
        names = self.categories.names(self.sounds)
        counts = {}
        for s in self.sounds:
            counts[s["category"]] = counts.get(s["category"], 0) + 1
        accent = (colors_for(self.settings["theme"]) or colors_for("dark"))["accent"]

        entries = [(tr("All sounds"), ALL, len(self.sounds), accent, "🗂️")]
        if names and counts.get(""):
            entries.append((tr("Uncategorized"), "", counts[""], "#8a8ca0", "📄"))
        for n in names:
            entries.append((n, n, counts.get(n, 0), self.categories.color(n), self.categories.icon(n)))

        self.cat_list.blockSignals(True)
        self.cat_list.clear()
        selected_row = 0
        for i, (label, value, count, color, glyph) in enumerate(entries):
            item = QListWidgetItem(label)
            item.setData(VALUE_ROLE, value)
            item.setData(COUNT_ROLE, count)
            item.setData(COLOR_ROLE, color)
            item.setData(ICON_ROLE, glyph)
            self.cat_list.addItem(item)
            if (value == ALL and current is None) or value == current:
                selected_row = i
        self.cat_list.setCurrentRow(selected_row)
        self.cat_list.blockSignals(False)
        self.proxy.set_category(self._current_category())
        self.table.viewport().update()

    def _on_category_changed(self, item, _previous):
        """Filters the sounds by the selected category, and suggests it in the record dialog."""
        if item is not None:
            self.proxy.set_category(self._current_category())
            if self.record_dialog is not None:
                self.record_dialog.follow_category(self.proxy.category)

    def _move_files(self, sounds, old_category, new_category):
        """Moves the sound files into the folder of the new category if the setting is on.

        Returns:
            The sounds whose file could not be moved.
        """
        if not self.settings["move_files_with_category"]:
            return []
        failed = []
        for s in sounds:
            old = s["category"] if old_category is None else old_category
            if old == new_category:
                continue
            try:
                target = move_to_category(s["path"], old, new_category)
            except OSError:
                failed.append(s)
                continue
            if target is not None:
                s["path"] = str(target)
        self.model.refresh_missing()
        return failed

    def _warn_unmoved(self, failed):
        if failed:
            text = tr("{n} file(s) could not be moved (name already taken or folder not writable).", n=len(failed))
            self.statusBar().showMessage("⚠  " + text, 8000)

    def _assign_category(self, sounds, category):
        """Moves the sounds to the category, "" for none. Their files follow if the setting is on.

        Returns:
            The sounds whose file could not be moved.
        """
        failed = self._move_files(sounds, None, category)
        for s in sounds:
            s["category"] = category
            self.model.update_row(self.model.row_of(s["id"]))
        self._refresh_categories()
        self._schedule_save()
        self._warn_unmoved(failed)
        return failed

    def _on_sounds_dropped(self, ids, category):
        """Moves the sounds dropped on a category there."""
        id_set = set(ids)
        moved = [s for s in self.sounds if s["id"] in id_set]
        if self._assign_category(moved, category):
            return
        label = category or tr("Uncategorized")
        self.statusBar().showMessage(tr("{n} sound(s) moved to »{category}«.", n=len(moved), category=label), 4000)

    def new_category(self, assign_to=None):
        """Creates a category with the dialog and moves the given sounds into it.
        Returns the new name, or None if cancelled.
        """
        dlg = CategoryDialog(self, self.categories.names(self.sounds))
        if dlg.exec() != CategoryDialog.Accepted:
            return None
        name = dlg.name()
        self.categories.set(name, dlg.color, dlg.icon)
        if assign_to:
            self._assign_category(assign_to, name)
        else:
            self._refresh_categories()
            self._schedule_save()
        return name

    def edit_category(self, name):
        """Edits the category's name, color and icon. A new name is applied to its sounds."""
        if not name or name == ALL:
            return
        dlg = CategoryDialog(
            self, self.categories.names(self.sounds), name, self.categories.color(name), self.categories.icon(name)
        )
        if dlg.exec() != CategoryDialog.Accepted:
            return
        new_name = dlg.name()
        if self.proxy.category == name:
            self.proxy.category = new_name
        members = [s for s in self.sounds if s["category"] == name]
        old_dirs = {Path(s["path"]).parent for s in members}
        failed = self._move_files(members, name, new_name) if new_name != name else []
        if self.settings["move_files_with_category"]:
            for d in old_dirs:
                remove_empty_dir(d)
        self._warn_unmoved(failed)
        self.categories.rename(name, new_name, self.sounds)
        self.categories.set(new_name, dlg.color, dlg.icon)
        self.model.reset()
        self._refresh_categories()
        self._schedule_save()

    def delete_category(self, name):
        """Deletes the category after asking. Its sounds stay, without a category."""
        if not name or name == ALL:
            return
        answer = QMessageBox.question(
            self, APP_NAME,
            tr("Delete category »{name}«? Its sounds stay in the list without a category.", name=name),
        )
        if answer != QMessageBox.Yes:
            return
        self.categories.delete(name, self.sounds)
        if self.proxy.category == name:
            self.proxy.category = None
        self.model.reset()
        self._refresh_categories()
        self._schedule_save()

    def _category_context_menu(self, pos):
        """Right-click menu for categories: edit, export and delete, and new category."""
        item = self.cat_list.itemAt(pos)
        value = item.data(VALUE_ROLE) if item else None
        m = QMenu(self)
        if value and value != ALL:
            m.addAction(icon("edit"), tr("Edit category …"), lambda: self.edit_category(value))
            m.addAction(icon("export"), tr("Export category …"), lambda: self.export_spl_dialog(value))
            m.addAction(icon("delete"), tr("Delete category"), lambda: self.delete_category(value))
            m.addSeparator()
        m.addAction(icon("add"), tr("New category …"), self.new_category)
        m.exec(self.cat_list.viewport().mapToGlobal(pos))

    def _make_sounds(self, items):
        """Turns new items into sounds with IDs. Files that are already in the list are skipped."""
        existing = {s["path"] for s in self.sounds}
        next_id = max((s["id"] for s in self.sounds), default=0) + 1
        result = []
        for item in items:
            if item["path"] in existing:
                continue
            existing.add(item["path"])
            s = {"orig": item["path"], "category": "", "duration": None, "plays": 0, **item, "id": next_id}
            next_id += 1
            result.append(s)
        return result

    def add_paths(self, paths):
        """Adds audio files and folders (searched recursively) and imports .spl lists.
        New sounds go into the selected category.
        """
        files = []
        for p in map(Path, paths):
            if p.is_dir():
                for root, _dirs, names in os.walk(p):
                    for name in sorted(names, key=str.lower):
                        if Path(name).suffix.lower() in AUDIO_EXT:
                            files.append(Path(root) / name)
            elif p.suffix.lower() == ".spl":
                self.import_spl(str(p))
            elif p.is_file() and p.suffix.lower() in AUDIO_EXT:
                files.append(p)
        category = self.proxy.category or ""
        new = self._make_sounds(
            {"title": f.stem, "path": str(f.resolve()), "category": category} for f in files
        )
        if not new:
            return
        self.model.append(new)
        self._refresh_categories()
        self._schedule_save()
        self._probe_unknown(new)
        self.statusBar().showMessage(tr("{n} sound(s) added.", n=len(new)), 4000)

    def add_recording(self, path, title, category):
        """Adds a saved recording to the list, in the given category. If the list still has an entry
        for a deleted file with the same path, that entry is used for the recording.
        """
        path = str(Path(path).resolve())
        new = [s for s in self.sounds if s["path"] == path]
        if new:
            for s in new:
                s.update(title=title, category=category, duration=None)
            self.model.reset()
        else:
            new = self._make_sounds([{"title": title, "path": path, "category": category}])
            self.model.append(new)
        self._refresh_categories()
        self._schedule_save()
        self._probe_unknown(new)

    def recorder(self):
        """The record dialog, created the first time it's needed."""
        if self.record_dialog is None:
            self.record_dialog = RecordDialog(self)
        return self.record_dialog

    def show_recorder(self):
        dialog = self.recorder()
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def toggle_recording(self):
        """Starts or stops recording, e.g. from a hotkey, and opens the record dialog."""
        dialog = self.recorder()
        if not dialog.isVisible():
            dialog.show()
        dialog.toggle()

    def add_files_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(self, tr("Add sounds"), self.settings["last_dir"], audio_filter())
        if files:
            self._set("last_dir", str(Path(files[0]).parent))
            self.add_paths(files)

    def add_folder_dialog(self):
        folder = QFileDialog.getExistingDirectory(self, tr("Add folder with sounds"), self.settings["last_dir"])
        if folder:
            self._set("last_dir", folder)
            self.add_paths([folder])

    def import_spl_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Import Soundpad list"), self.settings["last_dir"],
            f"{tr('Soundpad sound list')} (*.spl);;{tr('All files')} (*)",
        )
        if path:
            self._set("last_dir", str(Path(path).parent))
            self.import_spl(path)

    def export_spl_dialog(self, category=None):
        """Exports all sounds, or one category, as a Soundpad .spl list."""
        sounds = [s for s in self.sounds if category is None or s["category"] == category]
        if not sounds:
            QMessageBox.information(self, APP_NAME, tr("There are no sounds to export."))
            return
        name = category or "Soundpad_Linux"
        start = str(Path(self.settings["last_dir"]) / f"{name}.spl")
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Export Soundpad list"), start, f"{tr('Soundpad sound list')} (*.spl);;{tr('All files')} (*)",
        )
        if not path:
            return
        if not path.lower().endswith(".spl"):
            path += ".spl"
        try:
            write_spl(path, sounds, self.categories)
        except OSError as e:
            QMessageBox.critical(self, APP_NAME, tr("Could not write the file:") + f"\n{e}")
            return
        self._set("last_dir", str(Path(path).parent))
        self.statusBar().showMessage(tr("{n} sounds exported to {file}", n=len(sounds), file=Path(path).name), 6000)

    def _resolve_with_dialog(self, sounds, title):
        """Asks for a folder and finds the missing files there, see spl.resolve_missing().
        Returns how many were found, or None if cancelled.
        """
        folder = QFileDialog.getExistingDirectory(self, title, self.settings["last_dir"])
        if not folder:
            return None
        self._set("last_dir", folder)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            return resolve_missing(sounds, [folder])
        finally:
            QApplication.restoreOverrideCursor()

    def _ask_import_mode(self):
        """Asks whether imported sounds are added to the list or replace it.

        Returns:
            "append", "replace" or None if cancelled. "append" without asking if the list is empty.
        """
        if not self.sounds:
            return "append"
        box = QMessageBox(self)
        box.setWindowTitle(tr("Soundpad import"))
        box.setText(tr("Append the imported sounds to the current list or replace it?"))
        b_append = box.addButton(tr("Append"), QMessageBox.AcceptRole)
        b_replace = box.addButton(tr("Replace"), QMessageBox.DestructiveRole)
        box.addButton(tr("Cancel"), QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() == b_append:
            return "append"
        if box.clickedButton() == b_replace:
            return "replace"
        return None

    def apply_backup(self, items, data, mode):
        """Adds or replaces the sounds and categories from a restored backup.
        When replacing, the backup's settings are applied too, which needs a restart.

        Args:
            items: The sounds from backup.restore_files().
            data: The backup's content from backup.read_backup().
            mode: "append" or "replace".
        """
        if mode == "replace":
            self.player.stop_all()
            self.sounds.clear()
            self.model.reset()
            self.categories.data.clear()
        for name, style in data["categories"].items():
            if mode == "replace" or name not in self.categories.data:
                self.categories.data[name] = dict(style)
        new = self._make_sounds(items)
        self.model.append(new)
        self._refresh_categories()
        missing = sum(1 for s in new if not os.path.isfile(s["path"]))
        text = tr("{n} sounds restored.", n=len(new))
        if missing:
            text += "\n\n" + tr("{n} sounds were not in the backup and are marked red.", n=missing)
        if mode != "replace" or not data["settings"]:
            self._save_now()
            self._probe_unknown(new)
            QMessageBox.information(self, tr("Restore backup"), text)
            return
        self.settings.update({k: v for k, v in data["settings"].items() if k in self.settings})
        self._save_now()
        QMessageBox.information(self, tr("Restore backup"), text + "\n\n" + tr(
            "{app} restarts now to apply the restored settings.", app=APP_NAME))
        self.restart_app()

    def import_spl(self, path):
        """Imports a Soundpad .spl list. If files don't exist here, e.g. Windows paths, asks for
        the folder to look for them in. Category colors and icons are taken over for new categories.
        """
        try:
            items = parse_spl(path)
        except OSError as e:
            QMessageBox.critical(self, APP_NAME, tr("Could not read the file:") + f"\n{e}")
            return
        if not items:
            QMessageBox.warning(self, APP_NAME, tr("No sounds were found in this file."))
            return

        missing = [s for s in items if not os.path.isfile(s["path"])]
        if missing:
            win = sum(1 for s in missing if is_windows_path(s["orig"]))
            msg = tr("{total} sounds found, {missing} of them with paths that don't exist here.",
                     total=len(items), missing=len(missing))
            if win:
                msg += " " + tr("({n} Windows paths)", n=win)
            msg += "\n\n" + tr(
                "In the next step, choose the folder where the sound files are located on Linux "
                "(e.g. the mounted Windows partition or a copied sound folder). "
                "Subfolders are searched and files are matched by name."
            )
            answer = QMessageBox.information(self, tr("Soundpad import"), msg, QMessageBox.Ok | QMessageBox.Cancel)
            if answer != QMessageBox.Ok:
                return
            self._resolve_with_dialog(items, tr("Folder with your sounds"))

        mode = self._ask_import_mode()
        if mode is None:
            return
        if mode == "replace":
            self.player.stop_all()
            self.sounds.clear()
            self.model.reset()
        new = self._make_sounds(items)
        try:
            styles = parse_spl_styles(path)
        except OSError:
            styles = {}
        for name, style in styles.items():
            if name not in self.categories.data:
                self.categories.set(name, style.get("color"), style.get("icon"))
        self.model.append(new)
        self._refresh_categories()
        self._schedule_save()
        self._probe_unknown(new)

        still = sum(1 for s in new if s["id"] in self.model.missing)
        text = tr("{n} sounds imported.", n=len(new))
        if still:
            text += "\n" + tr(
                "{n} files were not found (marked red). Use »Find missing« to search more folders.", n=still
            )
        QMessageBox.information(self, tr("Soundpad import"), text)

    def find_missing_dialog(self):
        """Searches a folder for the files that are missing and reports how many were found."""
        if not self.model.missing:
            QMessageBox.information(self, APP_NAME, tr("All sound files are present."))
            return
        targets = [s for s in self.sounds if s["id"] in self.model.missing]
        fixed = self._resolve_with_dialog(targets, tr("Search folder ({n} missing files)", n=len(targets)))
        if fixed is None:
            return
        self.model.reset()
        self._schedule_save()
        self._probe_unknown()
        text = tr("{fixed} files found, {missing} still missing.", fixed=fixed, missing=len(self.model.missing))
        QMessageBox.information(self, APP_NAME, text)

    def remove_selected(self):
        """Removes the selected sounds from the list after asking. The files stay."""
        sel = self._selected_sounds()
        if not sel:
            return
        if len(sel) == 1:
            text = tr("Remove »{title}«?", title=sel[0]["title"])
        else:
            text = tr("Remove {n} sounds?", n=len(sel))
        text += "\n" + tr("(The files themselves will not be deleted.)")
        if QMessageBox.question(self, APP_NAME, text) != QMessageBox.Yes:
            return
        ids = {s["id"] for s in sel}
        self.model.remove_rows([i for i, s in enumerate(self.sounds) if s["id"] in ids])
        self._refresh_categories()
        self._schedule_save()

    def delete_selected_files(self):
        """Moves the selected sound files to the trash and removes them from the list.
        Files that can't go to the trash are deleted permanently, but only after asking again.
        """
        sel = self._selected_sounds()
        if not sel:
            return
        if len(sel) == 1:
            text = tr("Delete »{title}« from your disk?", title=sel[0]["title"]) + "\n\n" + sel[0]["path"]
        else:
            text = tr("Delete {n} sounds from your disk?", n=len(sel))
        text += "\n\n" + tr("The files are moved to the trash and the entries are removed from the list.")
        box = QMessageBox(QMessageBox.Warning, APP_NAME, text, QMessageBox.Yes | QMessageBox.Cancel, self)
        box.button(QMessageBox.Yes).setText(tr("Delete"))
        box.setDefaultButton(QMessageBox.Cancel)
        if box.exec() != QMessageBox.Yes:
            return
        playing = self.player.playing_ids()
        if playing & {s["id"] for s in sel}:
            self.player.stop_all()
        removed, untrashable, failed = set(), [], []
        for s in sel:
            path = s["path"]
            if not os.path.lexists(path):
                removed.add(s["id"])
            else:
                try:
                    move_to_trash(path)
                    removed.add(s["id"])
                except OSError:
                    untrashable.append(s)
        if untrashable:
            names = "\n".join(f"• {s['title']}" for s in untrashable[:10])
            answer = QMessageBox.warning(
                self, APP_NAME,
                tr("These files could not be moved to the trash:") + f"\n{names}\n\n"
                + tr("Delete them permanently? This cannot be undone."),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
            for s in untrashable:
                if answer != QMessageBox.Yes:
                    failed.append(s)
                    continue
                try:
                    os.remove(s["path"])
                    removed.add(s["id"])
                except OSError:
                    failed.append(s)
        if removed:
            self.model.remove_rows([i for i, s in enumerate(self.sounds) if s["id"] in removed])
            self._refresh_categories()
            self._schedule_save()
            self.statusBar().showMessage(tr("{n} sound(s) deleted.", n=len(removed)), 5000)
        if failed:
            self.statusBar().showMessage("⚠  " + tr("{n} file(s) were not deleted.", n=len(failed)), 6000)

    def _on_renamed(self, sid, _old_title):
        """Renames the file to the new title. If that name is taken or renaming fails,
        only the title changes.
        """
        s = self._by_id(sid)
        if s is None:
            return
        try:
            target = rename_file(s["path"], s["title"])
        except FileExistsError as e:
            self.statusBar().showMessage(
                "⚠  " + tr("»{name}« already exists – only the title was changed.", name=Path(str(e)).name), 6000)
            return
        except OSError as e:
            self.statusBar().showMessage(
                "⚠  " + tr("The file could not be renamed: {error}", error=e.strerror or e), 6000)
            return
        if target is None:
            return
        s["path"] = str(target)
        self.model.refresh_missing()
        self.model.update_row(self.model.row_of(sid))
        self.statusBar().showMessage(tr("File renamed to »{name}«.", name=target.name), 4000)

    def _rename(self, s):
        """Starts editing the sound's title in the table."""
        idx = self.proxy.mapFromSource(self.model.index(self.model.row_of(s["id"]), 1))
        if idx.isValid():
            self.table.edit(idx)

    def _relink(self, s):
        """Lets the user pick another file for the sound, e.g. after it was moved."""
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Choose file for »{title}«", title=s["title"]), self.settings["last_dir"], audio_filter()
        )
        if not path:
            return
        s["path"] = path
        s["duration"] = None
        self.model.refresh_missing()
        self.model.update_row(self.model.row_of(s["id"]))
        self.prober.run([(s["id"], path)])
        self._schedule_save()

    def _copy_command(self, s):
        """Copies the command that plays this sound, for setting up a hotkey."""
        cmd = f"{cli_command()} --play {s['id']}"
        QGuiApplication.clipboard().setText(cmd)
        self.statusBar().showMessage(tr("Copied: {cmd}", cmd=cmd), 6000)

    def _open_folder(self, s):
        """Shows the sound file in the file manager, or its folder if the file is gone."""
        path = Path(s["path"])
        if path.exists() or path.parent.is_dir():
            reveal(path if path.exists() else path.parent)

    def _category_submenu(self, parent, sel):
        """The "Move to category" submenu for the selected sounds."""
        sub = parent.addMenu(icon("tag"), tr("Move to category"))
        for name in self.categories.names(self.sounds):
            sub.addAction(emoji_icon(self.categories.icon(name)), name,
                          lambda n=name: self._assign_category(sel, n))
        if self.categories.names(self.sounds):
            sub.addSeparator()
        sub.addAction(icon("file"), tr("No category"), lambda: self._assign_category(sel, ""))
        sub.addAction(icon("add"), tr("New category …"), lambda: self.new_category(assign_to=sel))

    def _sound_context_menu(self, pos):
        """Right-click menu for sounds. Some entries only work on a single sound."""
        sel = self._selected_sounds()
        if not sel:
            return
        s = sel[0]
        single = len(sel) == 1
        m = QMenu(self)
        m.addAction(icon("play"), tr("Play"), lambda: self.play(s))
        m.addAction(icon("headphones"), tr("Play only for me"), lambda: self.play(s, only_self=True))
        m.addSeparator()
        if single:
            m.addAction(icon("edit"), tr("Rename  (F2)"), lambda: self._rename(s))
        self._category_submenu(m, sel)
        if single:
            m.addAction(icon("link"), tr("Relink file …"), lambda: self._relink(s))
            m.addAction(icon("keyboard"), tr("Copy hotkey command"), lambda: self._copy_command(s))
            m.addAction(icon("folder"), tr("Open folder"), lambda: self._open_folder(s))
        m.addSeparator()
        m.addAction(icon("delete"), tr("Remove  (Del)"), self.remove_selected)
        m.addAction(icon("delete", DANGER), tr("Delete from disk  (Shift+Del)"), self.delete_selected_files)
        m.exec(self.table.viewport().mapToGlobal(pos))

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        """Adds audio files, folders and .spl lists dropped on the window."""
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.add_paths(paths)
            event.acceptProposedAction()

    def _show_window(self):
        """Brings the window to the front, also from the tray, and shows a pending update."""
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.updater.show_pending()

    def _toggle_window(self):
        """Hides the window if it's visible, otherwise shows it."""
        if self.isVisible() and not self.isMinimized():
            self.hide()
        else:
            self._show_window()

    def closeEvent(self, event):
        """Closing hides the window to the tray if that's enabled, otherwise the app quits."""
        if not self.quitting and self.tray and self.settings["tray"]:
            self.hide()
            event.ignore()
            return
        self.cleanup()
        event.accept()
        QApplication.quit()

    def quit_app(self):
        self.quitting = True
        self.cleanup()
        QApplication.quit()

    def cleanup(self):
        """Stops recording and playback, removes the virtual microphone and saves. Runs only once."""
        if self.cleaned_up:
            return
        self.cleaned_up = True
        if self.record_dialog is not None:
            self.record_dialog.shutdown()
        self.player.stop_all()
        self.router.teardown()
        self.save_timer.stop()
        self._save_now()
        self.server.close()
