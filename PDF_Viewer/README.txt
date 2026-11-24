PDF_Viewer 2.0 (Phase 2 - markup)
Offline PDF viewer for Windows and macOS, with a Windows XP look.


====================================================================
 INSTALL  -  pick your system and double-click one file
====================================================================

WINDOWS
  1. Install Python from python.org if you don't have it
     (during setup, tick "Add python.exe to PATH").
  2. Double-click:   Install on Windows.bat
  3. Wait a few minutes. When it finishes it tells you where the
     program is: dist\PDF_Viewer\PDF_Viewer.exe
  4. Move that whole PDF_Viewer folder anywhere you like and double-
     click PDF_Viewer.exe to start. No internet needed after this.

macOS
  1. Install Python 3 from python.org if you don't have it.
  2. In Finder, double-click:   Install on Mac.command
     (If macOS blocks it: right-click the file > Open > Open.)
  3. Wait a few minutes. It builds "PDF_Viewer.app" in the
     dist folder.
  4. Drag "PDF_Viewer.app" into Applications. First launch:
     right-click it > Open > Open (clears the warning, once).

That's the whole process. The installer makes a private setup in a
.venv folder and downloads the two libraries once; after the build
the app runs fully offline with no Python needed.


====================================================================
 JUST TRY IT FIRST (no build, needs Python)
====================================================================
  Windows:  Run without installing (Windows).bat
  macOS  :  Run without installing (Mac).command
This starts the viewer straight away. Good for a quick look before
building the standalone app.


====================================================================
 MAKE IT OPEN PDFs BY DEFAULT  (optional)
====================================================================
  Windows: right-click any PDF > Open with > Choose another app >
           browse to PDF_Viewer.exe > tick "Always".
  macOS  : right-click any PDF > Open With > Other > pick
           "PDF_Viewer" > tick "Always Open With".


====================================================================
 WHAT IT DOES
====================================================================
Open (menu, drag-and-drop, double-click, recent list), tabs, fast
tiled rendering in background processes, zoom (presets, Ctrl/Cmd +
wheel, fit width/page, actual size, marquee zoom), single /
continuous / two-page, rotate view, thumbnails, bookmarks, text
select + copy, search with match case / whole words, clickable
links, back/forward, print, document properties, password PDFs,
full screen, presentation mode, remembers the page and zoom of
every file, page size + cursor X/Y in mm on the status bar.
Press F1 inside the app for all keyboard shortcuts.

Phase 2 markup tools:
Highlight (Ctrl+H), underline (Ctrl+U), strikethrough (Ctrl+Shift+K),
sticky notes (N), text boxes (T), freehand pen (P), line, arrow,
rectangle, ellipse, revision cloud (C), stamps (APPROVED, REJECTED,
DRAFT, FOR REVIEW). Pick a colour from the toolbar dropdown.
All markup saves into the PDF as standard annotations - Adobe Reader
and every other PDF viewer will see them. Ctrl+Z / Ctrl+Y undo and redo.
Save with Ctrl+S, or File > Flatten to bake the markup permanently
into the page before sending to a supplier.


====================================================================
 STACK & FILES
====================================================================
Python + PySide6 (Qt) + PyMuPDF. No browser, no web engine.

  main.py            start-up
  install.py         the cross-platform installer (both OSes)
  app/pdfview.py     page area: layout, zoom, tiles, selection, links
  app/pool.py        background render processes
  app/worker.py      MuPDF rendering + search
  app/panels.py      thumbnails, bookmarks, search panel, tabs
  app/mainwindow.py  menus, toolbar, status bar, print, dialogs
  app/xpframe.py     XP blue title bar and window frame
  app/theme.py       XP Luna colours for every control
  app/icons.py       toolbar icons, drawn in code
  installer.iss      optional Windows Setup.exe (Inno Setup, advanced)
  Settings: Windows %APPDATA%\PDF_Viewer , macOS ~/.config/PDF_Viewer


====================================================================
 NOTES
====================================================================
- macOS and Windows builds must each be made on that system:
  a Mac app cannot be built on Windows, or the reverse. Run the
  installer on each machine where you want the app.
- The XP blue title bar is drawn by the app, so it looks the same
  on both systems. If it ever misbehaves, turn it off in
  View > Use XP Window Frame (uses the native window next launch).
- PyMuPDF is AGPL: fine for personal and in-house company use.
  Selling or distributing the program outside needs a commercial
  MuPDF licence.
