"""Making PDF_Viewer the system's default PDF app.

macOS: Launch Services is asked directly, through the system framework. No
helper programs, nothing installed. The call is old but still honoured; if a
future macOS removes it, the fallback message explains the Get Info route.

Windows: the app can only be CHOSEN as a default, not set itself (Microsoft
closed that to programs years ago), so the button opens the exact Settings
page for .pdf with PDF_Viewer already registered as a candidate.
"""
import os
import sys
import subprocess

BUNDLE_ID = "in.pdfviewer.app"
PDF_UTI = "com.adobe.pdf"


def can_offer():
    return sys.platform in ("darwin", "win32")


def _mac_set_default():
    import ctypes
    import ctypes.util
    cf = ctypes.CDLL(ctypes.util.find_library("CoreFoundation"))
    cs = ctypes.CDLL(
        "/System/Library/Frameworks/CoreServices.framework/CoreServices")

    cf.CFStringCreateWithCString.restype = ctypes.c_void_p
    cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p,
                                             ctypes.c_char_p,
                                             ctypes.c_uint32]
    kCFStringEncodingUTF8 = 0x08000100

    def cfstr(text):
        return cf.CFStringCreateWithCString(None, text.encode("utf-8"),
                                            kCFStringEncodingUTF8)

    cs.LSSetDefaultRoleHandlerForContentType.restype = ctypes.c_int32
    cs.LSSetDefaultRoleHandlerForContentType.argtypes = [ctypes.c_void_p,
                                                         ctypes.c_uint32,
                                                         ctypes.c_void_p]
    kLSRolesAll = 0xFFFFFFFF
    status = cs.LSSetDefaultRoleHandlerForContentType(
        cfstr(PDF_UTI), kLSRolesAll, cfstr(BUNDLE_ID))
    return int(status)      # 0 means done


def make_default(parent=None):
    """Try to become the default PDF app; returns (ok, message)."""
    if sys.platform == "darwin":
        try:
            status = _mac_set_default()
        except Exception as e:
            return (False, "Could not ask macOS directly (%s).\n\nSet it by "
                           "hand instead: right-click any PDF, Get Info, "
                           "choose PDF_Viewer under \"Open with\", then "
                           "press Change All." % e)
        if status == 0:
            return (True, "Done. PDFs now open in PDF_Viewer.\n\nmacOS "
                          "sometimes keeps showing the old icons until "
                          "Finder catches up; opening a PDF works "
                          "immediately either way.")
        return (False, "macOS refused (code %d). This usually means the app "
                       "is not in the Applications folder, or has not been "
                       "opened once yet.\n\nMove it to Applications, open "
                       "it, and try again - or use right-click > Get Info > "
                       "Open with > Change All on any PDF." % status)
    if sys.platform == "win32":
        try:
            # The Settings page for choosing defaults by file type.
            os.startfile("ms-settings:defaultapps?registeredAppUser=PDF_Viewer")
            return (True, "Windows is showing its Default apps settings.\n\n"
                          "Find .pdf (or PDF_Viewer in the list), choose "
                          "PDF_Viewer, and you are done. Windows requires "
                          "this one click from you; programs are not "
                          "allowed to take a default by themselves.")
        except Exception:
            try:
                subprocess.Popen(["cmd", "/c", "start",
                                  "ms-settings:defaultapps"], shell=False)
                return (True, "Windows is showing its Default apps "
                              "settings. Find .pdf, choose PDF_Viewer.")
            except Exception as e:
                return (False, "Could not open Windows Settings (%s). Open "
                               "Settings > Apps > Default apps and set "
                               ".pdf to PDF_Viewer." % e)
    return (False, "Setting a default app is handled by the operating "
                   "system here; use its file association settings.")
