"""Excel-style ribbon: tabs across the top, each holding labelled groups.

Kept in Windows XP Luna colours so it still matches the rest of the app.
A group is a titled column of buttons; a tab is a row of groups.
"""
from PySide6.QtCore import Qt, QSize, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QWidget, QFrame, QVBoxLayout, QHBoxLayout,
                               QGridLayout, QLabel, QToolButton, QSizePolicy,
                               QTabWidget, QComboBox, QLineEdit, QButtonGroup,
                               QScrollArea)

BIG_ICON = QSize(22, 22)
SMALL_ICON = QSize(16, 16)


class RibbonButton(QToolButton):
    """One command. Large buttons show the icon above the label."""

    def __init__(self, action, big=False, label=None, parent=None):
        super().__init__(parent)
        self.setDefaultAction(action)
        self.setAutoRaise(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        text = label if label is not None else _short(action.text())
        if big:
            self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            self.setIconSize(BIG_ICON)
            k = max(0.85, min(1.6, self.font().pointSizeF() / 9.0))
            self.setMinimumWidth(int(44 * k))
            self.setMaximumWidth(int(80 * k))
            self.setSizePolicy(QSizePolicy.Policy.Preferred,
                               QSizePolicy.Policy.Expanding)
            # QToolButton elides instead of wrapping, so break the label
            # across two lines ourselves rather than showing "Pr...ge".
            text = _wrap_two_lines(text)
        else:
            self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            self.setIconSize(SMALL_ICON)
            self.setSizePolicy(QSizePolicy.Policy.Preferred,
                               QSizePolicy.Policy.Fixed)
            # Three of these stacked set the height of the whole ribbon, so
            # keep each one to its text plus a hair, not the default padding.
            line = self.fontMetrics().height()
            self.setFixedHeight(max(SMALL_ICON.height() + 2, line + 5))
        self._label = text
        self.setText(text)
        # keep the full wording in the tooltip
        if not self.toolTip():
            self.setToolTip(_short(action.text()))
        # setDefaultAction re-copies the action's text whenever the action
        # changes (enable, check, icon). Re-apply our shorter label after it.
        try:
            action.changed.connect(self._restore_label)
        except Exception:
            pass

    def _restore_label(self):
        if self.text() != self._label:
            self.setText(self._label)


def _short(text):
    t = (text or "").replace("&", "")
    if t.endswith("..."):
        t = t[:-3]
    return t.strip()


def _wrap_two_lines(text):
    """Split a label into at most two balanced lines."""
    words = text.split()
    if len(words) < 2:
        return text
    if len(words) == 2:
        return "\n".join(words)
    # find the split that balances the two lines best
    best, best_cost = 1, None
    for i in range(1, len(words)):
        a = len(" ".join(words[:i]))
        b = len(" ".join(words[i:]))
        cost = abs(a - b) + max(0, max(a, b) - 13) * 3
        if best_cost is None or cost < best_cost:
            best, best_cost = i, cost
    return " ".join(words[:best]) + "\n" + " ".join(words[best:])


class RibbonGroup(QFrame):
    """A titled box of related commands, like Excel's Font or Clipboard."""

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setObjectName("RibbonGroup")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(3, 0, 3, 0)
        outer.setSpacing(0)
        self.body = QWidget()
        self.grid = QGridLayout(self.body)
        self.grid.setContentsMargins(1, 1, 1, 0)
        self.grid.setHorizontalSpacing(2)
        self.grid.setVerticalSpacing(0)
        outer.addWidget(self.body, 1)
        cap = QLabel(title)
        cap.setObjectName("RibbonGroupTitle")
        # Sized relative to the interface text, so it scales with it instead
        # of being pinned to a pixel size that is tiny on a Mac.
        cf = cap.font()
        cf.setPointSizeF(max(6.5, cap.font().pointSizeF() * 0.86))
        cap.setFont(cf)
        cap.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        outer.addWidget(cap)
        self._col = 0
        self._small_row = 0

    # --- layout helpers -----------------------------------------------
    def add_big(self, action, label=None):
        """One tall button spanning all three rows."""
        b = RibbonButton(action, big=True, label=label)
        self.grid.addWidget(b, 0, self._col, 3, 1)
        self._col += 1
        self._small_row = 0
        return b

    def add_small(self, action, label=None):
        """Small button; three stack vertically before starting a new column."""
        b = RibbonButton(action, big=False, label=label)
        self.grid.addWidget(b, self._small_row, self._col)
        self._small_row += 1
        if self._small_row >= 3:
            self._small_row = 0
            self._col += 1
        return b

    def add_widget(self, widget, label=None, span=3):
        """Drop in a combo box, search field or similar."""
        if label:
            holder = QWidget()
            hl = QHBoxLayout(holder)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(4)
            lab = QLabel(label)
            lab.setObjectName("RibbonFieldLabel")
            hl.addWidget(lab)
            hl.addWidget(widget, 1)
            widget = holder
        self.grid.addWidget(widget, self._small_row, self._col)
        self._small_row += 1
        if self._small_row >= 3:
            self._small_row = 0
            self._col += 1
        return widget

    def next_column(self):
        """Force the following small buttons into a fresh column."""
        if self._small_row:
            self._small_row = 0
            self._col += 1


class RibbonTab(QWidget):
    """A row of groups, shown when its tab is selected."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("RibbonTab")
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(3, 0, 3, 0)
        self.row.setSpacing(2)
        self._stretch_added = False

    def add_group(self, title):
        g = RibbonGroup(title)
        if self._stretch_added:
            self.row.insertWidget(self.row.count() - 1, g)
        else:
            self.row.addWidget(g)
        return g

    def finish(self):
        """Push the groups left and leave the rest empty."""
        if not self._stretch_added:
            self.row.addStretch(1)
            self._stretch_added = True


class Ribbon(QTabWidget):
    """The whole ribbon: a row of tabs, each holding groups of tools."""

    collapsedChanged = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Ribbon")
        self.setDocumentMode(False)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.tabBar().setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._tabs = {}
        self._areas = {}
        self.collapsed = False

    def add_tab(self, key, title, index=None):
        t = RibbonTab()
        # Each tab sits in a scroll area. On a narrow screen a wide tab then
        # scrolls sideways instead of forcing the whole window wider than
        # the monitor.
        area = QScrollArea()
        area.setObjectName("RibbonScroll")
        area.setWidget(t)
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        area.viewport().setAutoFillBackground(False)
        if index is None:
            self.addTab(area, title)
        else:
            self.insertTab(index, area, title)
        self._tabs[key] = t
        self._areas[key] = area
        return t

    def tab(self, key):
        return self._tabs.get(key)

    def show_tab(self, key):
        area = self._areas.get(key)
        if area is not None:
            self.setCurrentWidget(area)

    def set_collapsed(self, on):
        """Hide the tools and leave only the row of tab names."""
        on = bool(on)
        if on == self.collapsed:
            return
        self.collapsed = on
        for area in self._areas.values():
            area.setVisible(not on)
        if on:
            self.setMaximumHeight(self.tabBar().sizeHint().height() + 2)
        else:
            self.setMaximumHeight(16777215)
        self.collapsedChanged.emit(on)

    def mouseDoubleClickEvent(self, e):
        if self.tabBar().geometry().contains(e.position().toPoint()):
            self.set_collapsed(not self.collapsed)
            return
        super().mouseDoubleClickEvent(e)

    def set_tab_text_size(self, pt):
        """Set the tab-name text size.

        A styled QTabBar takes its font from the stylesheet, so setFont on the
        tab bar is ignored; the size has to go into the rule itself.
        """
        self._tab_pt = round(float(pt), 2)
        self.setStyleSheet(RIBBON_QSS + (
            "\n#Ribbon > QTabBar::tab { font-size: %.2fpt; }" % self._tab_pt))

    def fit_height(self):
        """Fix the height so a scroll bar never squeezes the buttons.

        The sideways scroll bar appears whenever a tab is wider than the
        window, so its height has to be reserved up front or it clips the
        group captions along the bottom.
        """
        h = max((t.sizeHint().height() for t in self._tabs.values()), default=96)
        bar = 0
        for area in self._areas.values():
            bar = max(bar, area.horizontalScrollBar().sizeHint().height())
        for area in self._areas.values():
            area.setFixedHeight(h + bar + 2)


# ---------------------------------------------------------------------
# Luna-flavoured styling for the ribbon only
# ---------------------------------------------------------------------
RIBBON_QSS = """
/* Explicit colours everywhere: the app must look the same whether Windows
   is in light or dark mode, so nothing here is left transparent and every
   text colour is stated. */
#RibbonHolder { background: #ECE9D8; border: none;
    border-bottom: 1px solid #8CA5C4; }
#Ribbon { background: #ECE9D8; }
#Ribbon::pane { border: 1px solid #8CA5C4; border-top: none;
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #FBFBF8, stop:1 #ECE9D8); }
#Ribbon > QTabBar { background: #ECE9D8; }
#Ribbon > QTabBar::tab { background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #EFEEE4, stop:1 #DBD8C6);
    border: 1px solid #A9B6C8; border-bottom: none;
    border-top-left-radius: 3px; border-top-right-radius: 3px;
    padding: 2px 12px; margin-right: 2px; color: #1B3A68; }
#Ribbon > QTabBar::tab:selected { background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #FFFFFF, stop:1 #FBFBF8);
    border-color: #8CA5C4; color: #0A2A55; font-weight: bold; }
#Ribbon > QTabBar::tab:hover:!selected { background: #F6F4E8; color: #0A2A55; }
#RibbonTab { background: transparent; }
QScrollArea#RibbonScroll { background: transparent; border: none; }
QScrollArea#RibbonScroll > QWidget { background: transparent; }
#RibbonScroll QScrollBar:horizontal { height: 7px; background: #ECE9D8; border: none; }
#RibbonScroll QScrollBar::handle:horizontal { background: #A9B6C8; border-radius: 3px;
    min-width: 30px; }
#RibbonScroll QScrollBar::add-line:horizontal, #RibbonScroll QScrollBar::sub-line:horizontal {
    width: 0px; }
#RibbonGroup { background: transparent;
    border-left: 1px solid #D6D3C2; border-right: 1px solid #D6D3C2;
    border-radius: 2px; }
#RibbonGroupTitle { color: #5A6472; padding: 0px; margin: 0px;
    background: transparent; }
#RibbonFieldLabel { color: #1B3A68; background: transparent; }
#RibbonGroup QLabel { color: #1B3A68; background: transparent; }
#RibbonGroup QToolButton { border: 1px solid transparent; border-radius: 3px;
    padding: 0px 3px; color: #0A2A55; background: transparent; }
#RibbonGroup QToolButton:hover { border-color: #F8B636;
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #FFF3D0, stop:1 #FFE08A); color: #0A2A55; }
#RibbonGroup QToolButton:pressed, #RibbonGroup QToolButton:checked {
    border-color: #C08A20; color: #0A2A55;
    background: qlineargradient(x1:0,y1:0,x2:0,y2:1,
        stop:0 #FFD98A, stop:1 #FFC24E); }
#RibbonGroup QToolButton:disabled { color: #9A9A90; background: transparent; }
#RibbonGroup QComboBox { background: #FFFFFF; color: #000000;
    border: 1px solid #7F9DB9; border-radius: 2px; padding: 1px 3px; }
#RibbonGroup QComboBox QAbstractItemView { background: #FFFFFF;
    color: #000000; selection-background-color: #316AC5;
    selection-color: #FFFFFF; border: 1px solid #7F9DB9; }
#RibbonGroup QLineEdit { background: #FFFFFF; color: #000000;
    border: 1px solid #7F9DB9; border-radius: 2px; padding: 1px 3px; }
"""
