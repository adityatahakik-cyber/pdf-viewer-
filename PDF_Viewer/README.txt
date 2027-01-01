PDF_Viewer
==========
An offline PDF viewer and markup tool for Windows and macOS.
No internet connection is used at any time. Nothing is sent anywhere.

Publisher: MECH


STARTING UP
-----------
The window appears first; the PDF engine, the render helpers and anything
else heavy load behind it in the first moment after. Documents left open from
last time are reopened one at a time once the window is up, so five drawings
no longer mean waiting for all five before anything appears.

On Windows the app is installed as a folder rather than a single file. A
one-file build has to unpack itself into a temporary folder on every launch,
which was most of the wait.

On a Mac the very first launch after a download is still slow, because macOS
checks the whole app once; from the second launch it is quick.


WHAT IT DOES
------------
Phase 1 - Viewing
  Open PDF, XPS, EPUB, CBZ, FB2 and MOBI files
  Several documents open at once in tabs; with two or more open, a Close All
  button sits at the right end of the tab row (also File > Close All,
  Ctrl+Shift+W, or right-click a tab for Close Others). Closing asks about
  each file with unsaved markup; Cancel stops the sweep with that file and
  the rest still open
  Pages render in background processes, so the window never freezes
  Zoom with Ctrl + mouse wheel, fit width, fit page, actual size, marquee zoom
  Single page, continuous and two-page spreads
  Rotate the view without changing the file
  Page thumbnails, bookmarks, text selection and copy
  Search with match case and whole words
  Clickable links, back and forward navigation
  Print, including oversized drawings scaled to fit the paper
  Password-protected files
  Full screen and presentation mode
  Remembers the page and zoom for every file you open
  Status bar shows paper size and the cursor position in millimetres

Phase 2 - Markup
  Highlight, underline and strikethrough on selected text
  Comments: click a spot, type the comment, see it listed in the Comments panel
  Text boxes
  Pen (freehand), line, arrow, rectangle, ellipse
  Stamps: APPROVED, REJECTED, DRAFT, FOR REVIEW
  Seven colours
  Comments panel listing every markup in the document
  Undo and redo
  Save, Save As, and Flatten (bakes markup in so it cannot be edited)

Phase 3 - Pages
  Insert blank pages, duplicate pages, delete pages
  Rotate pages permanently (unlike the view rotation above)
  Reorder pages by dragging thumbnails
  Reverse the whole page order
  Extract pages to a new PDF, optionally one file per page
  Combine several PDFs into one
  Split a PDF into chunks, by page ranges, or one file per page
  Export pages as PNG or JPG at up to 600 dpi
  Create a PDF from image files, at image size or on A4/A3/Letter
  Compress a PDF (often 50-90 percent smaller)
  Fill in PDF form fields - click a field to type, tick or choose


Phase 4 - Review
  Compare two revisions of a drawing: the overlay shows geometry removed
    since the old revision in red, and geometry added in blue, with
    unchanged linework in grey. Reports which pages changed.
  Snapshot: drag a box around any area to copy it to the clipboard as a
    picture, re-rendered at 300 dpi so it stays sharp in a report
  Make scanned pages searchable (OCR), if Tesseract is installed


Phase 5 - Signatures and dates
  Bring your signature in from a photo or scan; the paper background is
    removed automatically so only the ink lands on the page
  Signatures are saved for next time; keep several if you need to
  Click once to place a signature, in three sizes
  Date stamp: click to place today's date

Phase 6 - Reading comfort
  Night mode (light text on dark) and sepia mode (warm paper)
  Your own bookmarks, separate from the ones inside the PDF
  Two-page view with the cover page on its own, like a book

Phase 7 - Everyday workflow
  Show in Folder, Save a Copy, pin files to the top of the recent list,
  open every PDF in a folder at once

Phase 8 - Settings
  Preferences: default zoom and layout, markup defaults, appearance
  Change, remove or add the keyboard shortcut for any command
  Reopens the documents you had open last time
  Remembers the window position, including on a second monitor


THE RIBBON
----------
Commands are grouped into tabs across the top, the way Excel does it:

  Home             open, save, print, undo, page navigation, zoom, tools, find
                   File > Close All (Ctrl+Shift+W) closes every tab at once;
                   right-clicking a tab offers Close, Close Others, Close All
                   and Show in Folder
                   (the menu bar has no Markup menu: the Markup tab is it)
  Markup           highlight, underline, strike, text box, pen, shapes, comment
  Pages            insert, duplicate, rotate, delete, combine, split, export
  Review           compare revisions, snapshot, make scans searchable
  Sign and Stamp   signature, date, stamps
  View             page layout, reading mode, bookmarks, Preferences

Click a tool to use it. Click the same tool again to put it away.


COMMENTS
--------
Markup > Comment (or press N), click where the comment belongs, and type it.
A small yellow marker shows on the page and the comment is listed in the
Comments panel on the left. Double-click a marker, or any other markup, to
read or change its comment. Comments are saved into the PDF in the standard
way, so Adobe Reader and other programs show them too.


SIGNATURES
----------
Sign and Stamp > Manage opens the signature window. Choose a photo or scan of
your signature written on white paper. The paper background is removed
automatically, so only the ink is placed on the page. Untick "Remove the
paper background" if you would rather keep the picture as it is.

Press Save Signature to keep it, then Use Selected. Click the page where it
should go. Pick Small, Medium or Large before you click. You can keep several
signatures and choose between them.

For a clean result, write on plain white paper with a dark pen, photograph or
scan it straight on in good light, and crop roughly around the signature.

Until you save the document you can still select a placed signature and
press Delete. When you save, the signature becomes part of the page itself,
so whoever receives the file cannot move it or remove it with one click.
Use Save As if you want to keep an unsigned original.

This is a picture of your signature, not a certificate-based digital
signature. See the note at the end of this file.

READING MODES AND BOOKMARKS
---------------------------
View > Night or Sepia changes how pages look on screen only. The file and
anything you print stay exactly as they are.

View > Add Bookmark (Ctrl+B) remembers the page you are on under a name you
choose. Your bookmarks are listed at the top of the Bookmarks panel and are
kept on this computer, not written into the PDF, so bookmarking never marks
a document as changed.


PREFERENCES AND SHORTCUTS
-------------------------
View > Preferences (Ctrl+,).

  General      zoom and layout for newly opened files, what the side panel
               shows, whether to reopen last time's documents
  Markup       starting colour, stamp, line thickness, date format
  Shortcuts    every command with its shortcut. Double-click a shortcut
               and press the new keys. Backspace leaves the command with
               no shortcut. If the keys are already used, you are asked
               before they are moved. Reset All to Default undoes it all.
  Appearance   reading mode, form field shading, thumbnail size, and the
               text size of the menus, ribbon and panels

F1 lists the shortcuts as they are now, including any you have changed.


HOW TO USE THE PAGE TOOLS
-------------------------
Most page work happens in the Pages panel on the left (press F4 to show it).

  Drag a thumbnail            move that page somewhere else
  Ctrl + click thumbnails     pick several pages at once
  Right-click a thumbnail     insert, rotate, duplicate, extract or delete
  Delete key                  delete the selected pages

The Document menu does the same things to the page you are looking at.
File > Create / Combine and File > Export hold the multi-file tools.


IMPORTANT - SAVING
------------------
Ctrl+Z undoes page edits as well as markup, so a deletion or a reorder can
be taken back. On documents over 600 pages the undo history is not kept for
page edits, because copying the file each time would be slow.

Page edits and markup are held in memory until you save. Printing,
exporting pictures, extracting pages and snapshots do include markup you
have not saved yet.

  Ctrl+S            save back into the same file
  Ctrl+Shift+S      save to a new file, leaving the original alone

If you close a document with unsaved changes, you are asked first. Choosing
Discard throws the changes away and leaves your original file untouched. If
you are unsure about an edit, use Save As and keep the original.


FORM FIELDS
-----------
Fillable fields are shaded light blue. Click one to fill it in: type for a
text field, click to tick a checkbox, or pick from the list for a dropdown.
Turn the shading off under View > Highlight Form Fields.
Fields marked read-only by whoever made the form cannot be changed.


COMPARING TWO REVISIONS
----------------------
Review > Compare Revisions. Choose the old file and the new file, then pick
where to save the comparison. The result is a new PDF, one page per page
pair:

  red     geometry that was in the old revision and is now gone
  blue    geometry that is new in this revision
  grey    unchanged

Sensitivity decides how faint a mark has to be before it is ignored. Use Low
on scans with speckle, High when you need every mark caught. Detail sets the
comparison resolution; 150 dpi suits most drawings, 300 dpi is slower but
catches thin lines.

If the two files have different page counts, pages are still matched one to
one and the extra pages are shown on their own, labelled.


TEXT BOXES AND MOVING MARKUP
----------------------------
Markup > Text, then drag a box. The box shows as a dashed outline while you
drag it, so you can see the shape you are making. Type the text when asked.
An empty box is not kept.

Text size is set by the box beside Colour on the Markup tab. It applies to
the next text box you draw, and to the one selected now, so a box can be
resized after the fact. Any size can be typed, not only the listed ones.

With the Select tool, every piece of markup can be dragged to move it, and
has handles at its corners and sides to resize it - text boxes, rectangles,
ellipses, stamps, signatures, flag notes, lines, arrows and pen marks alike.
Ctrl+Z undoes a move or a resize in one step. A placed text box keeps a faint
dotted outline on screen so you can find and grab it; that guide is never
printed or saved into the PDF.


PRINTING DRAWINGS
-----------------
Print (Ctrl+P) asks how the page should go on paper before the printer is
chosen:

  Colour            print as it looks on screen
  Black and white   with "Print coloured markup solid black" on, red and blue
                    markup prints black so it stays readable beside the
                    linework; with it off, colours become grey by brightness.
                    Greys and scanned shading keep their tone either way.
  Line weight       Normal, Medium or Heavy. Thin linework on a drawing
                    printed at a reduced scale can come out faint; Medium and
                    Heavy thicken it on paper only, and never change the file.

The settings can be remembered for next time. Both work on the printed page,
so they apply to the drawing and to markup alike.


MAKING A PDF SMALLER
--------------------
Pages > Compress. Choose the file, then how hard to squeeze:

  Tidy the file only      rebuilds the file and drops unused parts. Images
                          are untouched, so a scan barely shrinks.
  Halve the resolution    a 300 dpi scan becomes 150 dpi. Still fine to read
                          on screen and print at A4. Use this most of the time.
  Quarter the resolution  a 300 dpi scan becomes 75 dpi. Much smaller, but
                          small text and thin lines soften.

Your original is never changed; the smaller copy is saved separately. When it
finishes you are told the size before and after and exactly what was done, for
example "images 300 dpi to 150 dpi". If a file cannot be made smaller it says
so rather than reporting a saving that did not happen.

Most of the size in a scanned drawing is its images, which is why the
resolution settings matter and tidying alone does little. A PDF exported from
CAD has almost no image data, so expect little change from any setting.


FLAG NOTES ON DRAWINGS
----------------------
Sign and Stamp > Flag Note, or press B. Click to drop a numbered balloon
against a dimension. Choose Circle, Square or Triangle, and a size.

Colour is set by the box beside Shape on the Sign and Stamp tab. It is the
flag note's own colour, separate from the Markup colour, so flag notes can
stay red while the pen is blue. It changes the one selected now as well as
the next one placed, and so does Shape.

The "Next" box in the ribbon shows the label the next click will place, and
you can type over it. Type A1 and the run continues A2, A3, A4 - letters work
anywhere in the label. Type a label with no number, such as NOTE, and it is
placed exactly as typed. Numbering continues from the highest number already
in the document for whatever prefix you are using, so reopening a drawing and
adding more does not restart at 1. You can also double-click any balloon to
change its label afterwards.

The tool stays active so you can work down a drawing; press Esc to stop.
Balloons are opaque, so they mask the linework under them, and they are
written into the PDF as real content, so any reader shows them.

While a flag note, signature, stamp or date tool is active, a faint preview
follows the cursor showing exactly what will be placed and where.


OCR FOR SCANNED DRAWINGS
------------------------
Review > Make Scanned Pages Searchable adds an invisible text layer so you
can search and select text on a scan. Your original file is not changed; the
searchable version is saved separately.

This needs Tesseract, a separate free program, which is not bundled because
it would add about 50 MB to every download:

  Windows   install from github.com/UB-Mannheim/tesseract/wiki
  macOS     brew install tesseract

PDF_Viewer finds it automatically once installed. Without it, the OCR option
explains this instead of failing.


KEYBOARD SHORTCUTS
------------------
Press F1 inside the program for the full list.


INSTALLING
----------
Windows
  Run PDF_Viewer_Setup.exe. It installs the program into Program Files, adds
  a Start menu entry, offers a desktop shortcut, and registers PDF_Viewer in
  the "Open with" list for PDF files. It does NOT take over as your default
  PDF program; to make it the default, right-click a PDF, choose "Open with"
  then "Choose another app", pick PDF_Viewer and tick "Always use this app".

  Windows may warn that the publisher is unknown, because the installer is
  not signed with a paid code-signing certificate. Click "More info" then
  "Run anyway". Code signing costs a few hundred dollars a year and is the
  only way to remove that warning.

  To remove it: Settings > Apps > PDF_Viewer > Uninstall, or the Start menu
  entry. Your preferences, signatures and bookmarks are left in place so a
  reinstall picks up where you left off.

  If you would rather not install anything, use PDF_Viewer_Windows.zip
  instead: unzip it and run PDF_Viewer.exe straight from the folder. It needs
  no installation and works from a USB stick.

macOS
  The download arrives as a zip inside a zip, because GitHub wraps every
  download in one of its own. Unzip it twice: the first gives you
  PDF_Viewer_Mac.zip, the second gives you PDF_Viewer.app.

  On macOS the normal Mac window frame is used, not the Windows XP one, so
  the window cannot end up underneath the system menu bar. You can switch to
  the XP frame under View if you prefer the look.

  Drag PDF_Viewer.app to Applications. The first time, right-click it and
  choose Open, then confirm. Do not double-click it the first time: because
  the app is not signed by Apple, double-clicking gives a dead end instead of
  an Open button.

  If macOS says the app "is damaged and can't be opened", it is not damaged.
  That message appears when a downloaded app has no signature macOS trusts.
  Open Terminal (Cmd+Space, type terminal) and run both of these:

      sudo codesign --force --deep --sign - /Applications/PDF_Viewer.app
      xattr -cr /Applications/PDF_Viewer.app

  The first asks for your Mac password; nothing appears as you type it. Then
  open the app normally. Builds from October 2026 onwards are already signed
  this way, so only the second line should be needed, and often neither.

  If it instead says Apple "could not verify" the app, open System Settings >
  Privacy & Security, scroll down, and press "Open Anyway". Removing that
  prompt for good needs a paid Apple Developer account.

  To make PDF_Viewer the default for PDFs: open PDF_Viewer and choose
  Edit > Make Default PDF App. It asks macOS directly and tells you plainly
  whether macOS agreed. The manual route also works: right-click any PDF in Finder,
  choose Get Info, set "Open with" to PDF_Viewer, then press "Change All".
  The app has to have been opened once before macOS lists it. If it still
  does not appear in the list, run this in Terminal and try again:

      /System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f /Applications/PDF_Viewer.app

Settings are stored per user:
  Windows   %APPDATA%\PDF_Viewer
  macOS     ~/.config/PDF_Viewer

Removing the program does not delete that folder. Delete it by hand if you
want to clear your preferences, saved signatures and bookmarks.
