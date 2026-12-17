import argparse
import os
import signal
import sys
import time

from PySide6.QtCore import QCoreApplication, QTimer
from PySide6.QtNetwork import QLocalSocket
from PySide6.QtWidgets import QApplication

from . import __version__, updater
from .config import load_settings
from .constants import APP_ID, APP_NAME
from .i18n import set_language, tr
from .ipc import SERVER_NAME, send_command


def build_parser():
    parser = argparse.ArgumentParser(
        prog=APP_ID,
        description=tr("Soundboard for Linux with a virtual microphone. Starts the GUI when called without arguments."),
    )
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--play", type=int, metavar="NR", help=tr("play the sound with this number"))
    group.add_argument("--play-title", metavar="TEXT", help=tr("play a sound by its title"))
    group.add_argument("--random", action="store_true", help=tr("play a random sound"))
    group.add_argument("--stop", action="store_true", help=tr("stop all sounds"))
    group.add_argument("--record", action="store_true", help=tr("start or stop a recording"))
    return parser


def command_from_args(args):
    """The command for the running instance from the arguments, or None to start the GUI."""
    if args.play is not None:
        return {"cmd": "play", "id": args.play}
    if args.play_title:
        return {"cmd": "play_title", "title": args.play_title}
    if args.random:
        return {"cmd": "random"}
    if args.stop:
        return {"cmd": "stop"}
    if args.record:
        return {"cmd": "record"}
    return None


def run_remote(cmd):
    """Sends the command to the running instance. Returns 1 if none is running."""
    _app = QCoreApplication(sys.argv)
    if send_command(cmd):
        return 0
    print(tr("{app} is not running.", app=APP_NAME), file=sys.stderr)
    return 1


def wait_for_handover(seconds=2.5):
    """Waits until the running instance has quit, e.g. because this one is newer.
    Returns False if it's still running after the timeout.
    """
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        time.sleep(0.25)
        sock = QLocalSocket()
        sock.connectToServer(SERVER_NAME)
        if not sock.waitForConnected(200):
            return True
        sock.disconnectFromServer()
    return False


def run_gui():
    """Starts the window, unless an instance is already running. That one is shown instead,
    or quits if this is a newer version. After an update the new AppImage is started in place of this one.
    """
    from .ui import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName(APP_ID)
    app.setQuitOnLastWindowClosed(False)
    if send_command({"cmd": "show", "version": __version__}) and not wait_for_handover():
        return 0

    window = MainWindow()
    window.show()
    app.aboutToQuit.connect(window.cleanup)
    signal.signal(signal.SIGINT, lambda *_: window.quit_app())
    signal.signal(signal.SIGTERM, lambda *_: window.quit_app())
    keepalive = QTimer()
    keepalive.timeout.connect(lambda: None)
    keepalive.start(300)
    code = app.exec()
    if window.update_path:
        os.execve(window.update_path, [window.update_path], updater.clean_environment(os.environ))
    return code


def main():
    if not sys.platform.startswith("linux"):
        print(tr("{app} only runs on Linux.", app=APP_NAME), file=sys.stderr)
        return 1
    set_language(load_settings().get("language"))
    args, _qt_args = build_parser().parse_known_args()
    cmd = command_from_args(args)
    return run_remote(cmd) if cmd else run_gui()
