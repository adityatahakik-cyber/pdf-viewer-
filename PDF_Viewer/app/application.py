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

    theme.apply(app)
    app.setWindowIcon(icons.icon("app"))
    settings = Settings()
    win = MainWindow(settings)
    top = XPShell(win) if settings.get("xp_frame", True) else win
    geo = settings.get("geometry")
    if geo:
        top.restoreGeometry(QByteArray.fromBase64(geo.encode()))
    else:
        top.resize(1200, 820)
    top.show()
    if settings.get("maximized"):
        if isinstance(top, XPShell):
            top.set_maximized_state(True)
        else:
            top.showMaximized()
    server = _start_server(win.open_files)
    for f in files:
        win.open_file(f)
    rc = app.exec()
    server.close()
    return rc
