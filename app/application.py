import os
import sys

from PySide6.QtCore import Qt, QByteArray
from PySide6.QtWidgets import QApplication
from PySide6.QtNetwork import QLocalServer, QLocalSocket

SERVER_NAME = "PDF_Viewer_%s" % (os.environ.get("USERNAME") or os.environ.get("USER") or "user")


def _send_to_running(files):
    """If the viewer is already open, hand the files to it and return True."""
    sock = QLocalSocket()
    sock.connectToServer(SERVER_NAME)
    if not sock.waitForConnected(300):
        return False
    sock.write(("\n".join(os.path.abspath(f) for f in files) or "\n").encode("utf-8"))
    sock.flush()
    sock.waitForBytesWritten(1000)
    sock.disconnectFromServer()
    return True


def _start_server(on_files):
    server = QLocalServer()
    QLocalServer.removeServer(SERVER_NAME)
    server.listen(SERVER_NAME)

    def accept():
        conn = server.nextPendingConnection()
        if conn is None:
            return
        def read():
            data = bytes(conn.readAll()).decode("utf-8", "replace")
            on_files([p for p in data.split("\n") if p.strip()])
        conn.readyRead.connect(read)
        conn.disconnected.connect(conn.deleteLater)
    server.newConnection.connect(accept)
    return server


def run(args):
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PDF_Viewer")
        except Exception:
            pass
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication([sys.argv[0]])
    app.setApplicationName("PDF_Viewer")
    app.setOrganizationName("MECH")
    files = [a for a in args if not a.startswith("-")]
    if "--new-window" not in args and _send_to_running(files):
        return 0

    from . import theme, icons
    from .settings import Settings
    from .mainwindow import MainWindow
    from .xpframe import XPShell

    settings_early = Settings()
    theme.apply(app, settings_early.get("text_size", "normal"))
    app.setWindowIcon(icons.icon("app"))
    settings = settings_early
    win = MainWindow(settings)
    # The XP frame is a frameless window with its own title bar. That is the
    # point of it on Windows, but on macOS a frameless window can end up under
    # the system menu bar, where the app's own menu row is clipped and cannot
    # be clicked. Use the real window frame there unless the user asks
    # otherwise.
    top = XPShell(win) if settings.get("xp_frame", sys.platform == "win32") else win
    geo = settings.get("geometry")
    if geo:
        top.restoreGeometry(QByteArray.fromBase64(geo.encode()))
    else:
        top.resize(1200, 820)
    # Keep the window somewhere it can actually be used: on a screen that
    # exists, and clear of reserved strips like the macOS menu bar and the
    # Windows taskbar. availableGeometry already excludes those.
    try:
        from PySide6.QtGui import QGuiApplication
        frame = top.frameGeometry()
        screen = next((sc for sc in QGuiApplication.screens()
                       if sc.availableGeometry().intersects(frame)), None)
        if screen is None:
            screen = QGuiApplication.primaryScreen()
            area = screen.availableGeometry()
            top.resize(min(1200, area.width()), min(820, area.height()))
            top.move(area.left() + 40, area.top() + 40)
        else:
            area = screen.availableGeometry()
            w = min(top.width(), area.width())
            h = min(top.height(), area.height())
            if (w, h) != (top.width(), top.height()):
                top.resize(w, h)
            x = min(max(top.x(), area.left()), area.right() - w + 1)
            y = min(max(top.y(), area.top()), area.bottom() - h + 1)
            if (x, y) != (top.x(), top.y()):
                top.move(x, y)
    except Exception:
        pass
    top.show()
    if settings.get("maximized"):
        if isinstance(top, XPShell):
            top.set_maximized_state(True)
        else:
            top.showMaximized()
    server = _start_server(win.open_files)
    for f in files:
        win.open_file(f)
    if not files and settings.get("restore_session", True):
        for path in settings.get("session", []) or []:
            if os.path.exists(path):
                win.open_file(path)
        idx = settings.get("session_index", 0)
        if isinstance(idx, int) and 0 <= idx < win.tabs.count():
            win.tabs.setCurrentIndex(idx)
    rc = app.exec()
    server.close()
    return rc
