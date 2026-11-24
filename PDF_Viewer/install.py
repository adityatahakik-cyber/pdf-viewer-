#!/usr/bin/env python3
"""
PDF_Viewer - one-step installer for Windows and macOS.

Double-click the launcher for your system:
    Windows :  Install on Windows.bat
    macOS   :  Install on Mac.command

Or run this directly:  python install.py          (build a standalone app)
                       python install.py --run     (just run it, no build)

It creates a private virtual environment next to this file, installs the two
libraries it needs (PySide6 and PyMuPDF) once, then builds a standalone app
that runs offline with no Python needed. Internet is used only during this
one build step.
"""
import os
import sys
import shutil
import subprocess
import platform

HERE = os.path.dirname(os.path.abspath(__file__))
APP_NAME = "PDF_Viewer"      # user-facing name (Mac .app / Windows shortcut)
PYI_NAME = "PDF_Viewer"             # internal folder/exe name (no spaces)
IS_WIN = os.name == "nt"
IS_MAC = sys.platform == "darwin"
VENV = os.path.join(HERE, ".venv")
REQS = ["PySide6-Essentials>=6.6", "PyMuPDF>=1.24"]


# ------------------------------------------------------------------ helpers
def line():
    print("-" * 64)


def venv_python():
    return os.path.join(VENV, "Scripts" if IS_WIN else "bin",
                        "python.exe" if IS_WIN else "python")


def run(cmd, **kw):
    print("  >", " ".join(os.path.basename(c) if i == 0 else c for i, c in enumerate(cmd)))
    subprocess.check_call(cmd, **kw)


def ensure_python_ok():
    if sys.version_info < (3, 9):
        fail("This needs Python 3.9 or newer. You have %d.%d.\n"
             "Install a current Python from python.org and try again."
             % sys.version_info[:2])


def fail(msg):
    line()
    print("COULD NOT FINISH:\n")
    print(msg)
    line()
    pause()
    sys.exit(1)


def pause():
    # Keep the window open when double-clicked.
    try:
        input("\nPress Enter to close this window. ")
    except (EOFError, KeyboardInterrupt):
        pass


# ------------------------------------------------------------------ steps
def make_venv():
    if os.path.isfile(venv_python()):
        print("Using the existing setup in .venv")
        return
    print("Creating a private Python environment (.venv)...")
    run([sys.executable, "-m", "venv", VENV])


def install_libs():
    py = venv_python()
    print("Installing the libraries (first time only, needs internet)...")
    run([py, "-m", "pip", "install", "--upgrade", "pip", "--quiet"])
    run([py, "-m", "pip", "install", "--quiet"] + REQS)


def run_only():
    """Start the app straight from source, no build."""
    make_venv()
    install_libs()
    line()
    print("Starting %s ..." % APP_NAME)
    line()
    py = venv_python()
    if IS_WIN:
        pyw = os.path.join(VENV, "Scripts", "pythonw.exe")
        py = pyw if os.path.isfile(pyw) else py
        subprocess.Popen([py, os.path.join(HERE, "main.py")])
    else:
        subprocess.call([py, os.path.join(HERE, "main.py")])


def build():
    make_venv()
    install_libs()
    py = venv_python()
    print("Installing the build tool (PyInstaller)...")
    run([py, "-m", "pip", "install", "--quiet", "pyinstaller>=6.0"])

    icon = os.path.join("resources", "app.ico" if IS_WIN else "app.icns")
    if IS_MAC and not os.path.isfile(os.path.join(HERE, icon)):
        make_icns()
        icon = os.path.join("resources", "app.icns")

    # clean previous output
    for d in ("build", "dist"):
        shutil.rmtree(os.path.join(HERE, d), ignore_errors=True)
    for spec in ("PDF_Viewer.spec", "%s.spec" % APP_NAME):
        p = os.path.join(HERE, spec)
        if os.path.isfile(p):
            os.remove(p)

    print("Building the standalone app (this takes a few minutes)...")
    cmd = [py, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
           "--name", PYI_NAME,
           "--exclude-module", "tkinter", "--exclude-module", "unittest",
           "--exclude-module", "pydoc", "--exclude-module", "test"]
    if os.path.isfile(os.path.join(HERE, icon)):
        cmd += ["--icon", icon]
    if IS_MAC:
        cmd += ["--osx-bundle-identifier", "in.cripl.mechpdf",
                "--name", APP_NAME]          # .app shows the friendly name
    cmd += ["main.py"]
    run(cmd, cwd=HERE)
    report_result()


def report_result():
    line()
    print("DONE. Your app is ready and runs offline from now on.\n")
    if IS_WIN:
        exe = os.path.join(HERE, "dist", PYI_NAME, "%s.exe" % PYI_NAME)
        print("  Program : %s" % exe)
        print("  Folder  : %s" % os.path.join(HERE, "dist", PYI_NAME))
        print("\n  Move the whole '%s' folder anywhere (e.g. Program Files or\n"
              "  your Desktop). Double-click %s.exe to start.\n"
              "  To make it open PDFs: right-click a PDF > Open with > Choose\n"
              "  another app > browse to %s.exe > Always." % (PYI_NAME, PYI_NAME, PYI_NAME))
    else:
        app = os.path.join(HERE, "dist", "%s.app" % APP_NAME)
        print("  App : %s" % app)
        print("\n  Drag '%s.app' into your Applications folder.\n"
              "  First launch: right-click it > Open > Open (this clears the\n"
              "  'unidentified developer' warning, once).\n"
              "  To open PDFs with it: right-click a PDF > Open With > Other >\n"
              "  pick %s > tick 'Always Open With'." % (APP_NAME, APP_NAME))
    line()
    pause()


def make_icns():
    """Build a macOS .icns from the PNG icon, using the app's own icon painter."""
    try:
        import importlib.util
        png = os.path.join(HERE, "resources", "app_icon.png")
        # render a 1024 px PNG via the venv (which has PySide6)
        helper = os.path.join(HERE, "resources", "_mk_png.py")
        with open(helper, "w") as f:
            f.write(
                "import os,sys\n"
                "os.environ.setdefault('QT_QPA_PLATFORM','offscreen')\n"
                "sys.path.insert(0, %r)\n" % HERE +
                "from PySide6.QtWidgets import QApplication\n"
                "app=QApplication([])\n"
                "from app import icons\n"
                "icons.pixmap('app',1024).save(%r)\n" % png)
        run([venv_python(), helper])
        os.remove(helper)
        iconset = os.path.join(HERE, "resources", "app.iconset")
        shutil.rmtree(iconset, ignore_errors=True)
        os.makedirs(iconset)
        from subprocess import check_call
        for sz in (16, 32, 64, 128, 256, 512, 1024):
            check_call(["sips", "-z", str(sz), str(sz), png,
                        "--out", os.path.join(iconset, "icon_%dx%d.png" % (sz, sz))],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if sz <= 512:
                check_call(["sips", "-z", str(sz * 2), str(sz * 2), png, "--out",
                            os.path.join(iconset, "icon_%dx%d@2x.png" % (sz, sz))],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        check_call(["iconutil", "-c", "icns", iconset,
                    "-o", os.path.join(HERE, "resources", "app.icns")])
        shutil.rmtree(iconset, ignore_errors=True)
    except Exception as e:
        print("  (Could not build a Mac icon, continuing without one: %s)" % e)


# ------------------------------------------------------------------ main
def main():
    os.chdir(HERE)
    line()
    print("  %s  -  installer" % APP_NAME)
    print("  System: %s %s, Python %d.%d"
          % (platform.system(), platform.machine(), *sys.version_info[:2]))
    line()
    ensure_python_ok()
    args = sys.argv[1:]
    try:
        if "--run" in args:
            run_only()
        else:
            build()
    except subprocess.CalledProcessError as e:
        fail("A step failed (see the messages above).\n"
             "The most common cause is no internet during the first run.\n"
             "Connect to the internet and run this again.\n\nDetail: %s" % e)
    except Exception as e:
        fail("Unexpected problem: %s" % e)


if __name__ == "__main__":
    main()
