import os
import sys

from PySide6.QtCore import Qt, QByteArray, QEvent, QTimer
from PySide6.QtWidgets import QApplication
from PySide6.QtNetwork import QLocalServer, QLocalSocket

SERVER_NAME = "PDF_Viewer_%s" % (os.environ.get("USERNAME") or os.environ.get("USER") or "user")


class ViewerApplication(QApplication):
    """QApplication that accepts files from the operating system.

    On macOS, "Open with", double-clicking a PDF, and dragging one onto the
    Dock icon do not pass the file on the command line. The system sends a
    file-open EVENT to the application instead. Without handling it the app
    launches and silently ignores the file - which is exactly what happened.
    Windows passes files in argv, so this event never fires there.
    """

    def __init__(self, argv):
        super().__init__(argv)
        self._open_handler = None
        self._pending = []

    def set_open_handler(self, fn):
        """Called once the main window exists; flushes anything queued."""
        self._open_handler = fn
        if self._pending:
            pending, self._pending = self._pending, []
            # After the current startup work, not in the middle of it.
            QTimer.singleShot(0, lambda: [fn(p) for p in pending])

    def event(self, e):
        if e.type() == QEvent.Type.FileOpen:
            path = e.file() or e.url().toLocalFile()
            if path:
                # The event can arrive before the window is built, when the
                # app is being launched BY the double-click itself.
                if self._open_handler is None:
                    self._pending.append(path)
                else:
                    self._open_handler(path)
            return True
        return super().event(e)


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
    app = ViewerApplication(sys.argv)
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
    app.set_open_handler(win.open_file)

    def warm_up():
        # The engine and the render workers are deferred so the window can
        # appear first; load them now, before the user opens anything.
        try:
            from .worker import fitz
            if hasattr(fitz, "_load"):
                fitz._load()
            win.pool.ensure_started()
        except Exception:
            pass
    QTimer.singleShot(400, warm_up)
    for f in files:
        win.open_file(f)
    if not files and settings.get("restore_session", True):
        # Last session's documents open AFTER the window is on screen, one
        # at a time. Opening them all first meant waiting for every drawing
        # to load before anything appeared - with five tabs open that was
        # most of the wait.
        session = [p for p in (settings.get("session", []) or [])
                   if os.path.exists(p)]
        idx = settings.get("session_index", 0)

        def open_next(i=0):
            if i >= len(session):
                return
            try:
                win.open_file(session[i])
            except Exception as e:
                print("could not reopen %s: %s" % (session[i], e))
            if isinstance(idx, int) and 0 <= idx <= i < win.tabs.count():
                # Show the tab that was in front last time as soon as it is
                # there, rather than after the whole set has loaded.
                win.tabs.setCurrentIndex(idx)
            if i + 1 < len(session):
                QTimer.singleShot(0, lambda: open_next(i + 1))
        if session:
            QTimer.singleShot(0, open_next)
    rc = app.exec()
    server.close()
    return rc
