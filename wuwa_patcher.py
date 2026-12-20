# -*- coding: utf-8 -*-
"""WuWa Patcher — apply a Wuthering Waves preload without waiting for the launcher."""
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal, QTimer, QPointF, QRectF, QSize
from PySide6.QtGui import (QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QTextCursor,
                           QGuiApplication, QPolygonF)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QFileDialog, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton,
                               QSizeGrip, QVBoxLayout, QWidget, QToolButton, QSizePolicy)

import wuwa_core as core

APP_NAME = "WuWa Patcher"
APP_VERSION = "1.0"

ACC = "#FFD400"
BG = "#0c0d0f"
PANEL = "#141619"
PANEL2 = "#1a1c20"
LINE = "#2a2d33"
LINE2 = "#3a3e45"
TEXT = "#e8e7e3"
MUTED = "#80858d"
DIM = "#555a62"
ERR = "#ff5a4e"
WARN = "#ffb020"
OK = "#d9f27a"

UI_FONTS = ["Bahnschrift", "Segoe UI", "Inter", "Roboto"]
MONO_FONTS = ["Cascadia Mono", "Consolas", "JetBrains Mono", "DejaVu Sans Mono"]


def res_path(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "assets", name)


def settings_path():
    root = os.environ.get("APPDATA") or os.path.join(Path.home(), ".config")
    p = Path(root) / APP_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p / "settings.json"


def ui_font(size, weight=QFont.Normal, spacing=0.0):
    f = QFont()
    f.setFamilies(UI_FONTS)
    f.setPointSizeF(size)
    f.setWeight(weight)
    if spacing:
        f.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
    return f


def mono_font(size):
    f = QFont()
    f.setFamilies(MONO_FONTS)
    f.setPointSizeF(size)
    f.setStyleHint(QFont.Monospace)
    return f


def fmt_bytes(n):
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.2f} GB"
    if n >= 1024 ** 2:
        return f"{n / 1024 ** 2:.0f} MB"
    return f"{n / 1024:.0f} KB"


def tip(title, body):
    return (f"<table width='330' cellpadding='0' cellspacing='0'><tr><td>"
            f"<span style='color:{ACC}; font-weight:600; letter-spacing:1px'>{title.upper()}</span><br>"
            f"<span style='color:{TEXT}'>{body}</span></td></tr></table>")


# ----------------------------------------------------------------- assets
def write_check_svg():
    d = Path(tempfile.gettempdir()) / "wuwa_patcher_ui"
    d.mkdir(exist_ok=True)
    svg = d / "check.svg"
    svg.write_text(
        "<svg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 16 16'>"
        "<path d='M3.5 8.4 L6.6 11.4 L12.6 4.8' fill='none' stroke='#141210' stroke-width='2.2' "
        "stroke-linecap='square'/></svg>", encoding="utf-8")
    return svg.as_posix()


def stylesheet(check_svg):
    return f"""
    QWidget {{ color: {TEXT}; background: transparent; }}
    QToolTip {{ background: {PANEL2}; color: {TEXT}; border: 1px solid {ACC}; padding: 8px 10px; }}
    QMessageBox, QDialog {{ background: {PANEL}; }}
    QMessageBox QLabel {{ color: {TEXT}; }}
    QMessageBox QPushButton {{ min-width: 90px; }}
    QPushButton#Clean {{ background: transparent; border: 1px solid {LINE2}; color: {TEXT}; padding: 4px 14px; }}
    QPushButton#Clean:hover {{ border-color: {WARN}; color: {WARN}; }}
    QPushButton#Clean:disabled {{ color: {DIM}; border-color: {LINE}; }}

    QLineEdit {{
        background: #0f1012; border: 1px solid {LINE}; border-radius: 6px; padding: 7px 10px;
        selection-background-color: {ACC}; selection-color: #000;
    }}
    QLineEdit:hover {{ border-color: {LINE2}; }}
    QLineEdit:focus {{ border-color: {ACC}; }}

    QPushButton {{
        background: {PANEL2}; border: 1px solid {LINE2}; border-radius: 0; padding: 7px 16px; color: {TEXT};
    }}
    QPushButton:hover {{ border-color: {ACC}; color: {ACC}; }}
    QPushButton:pressed {{ background: #23252a; }}
    QPushButton:disabled {{ color: {DIM}; border-color: {LINE}; }}

    QPushButton#Seg {{ background: #0f1012; border: 1px solid {LINE}; padding: 8px 18px; color: {MUTED}; border-radius: 0; }}
    QPushButton#Seg[side="r"] {{ border-left: none; }}
    QPushButton#Seg:hover {{ color: {TEXT}; border-color: {LINE2}; }}
    QPushButton#Seg:checked {{ background: {ACC}; color: #111; border-color: {ACC}; }}

    QPushButton#Ghost {{ background: transparent; border: none; color: {MUTED}; padding: 4px 8px; }}
    QPushButton#Ghost:hover {{ color: {ACC}; }}

    QToolButton#Win, QToolButton#WinClose {{
        background: rgba(255,255,255,18); border: 1px solid rgba(255,255,255,22); color: {TEXT};
        padding: 0; border-radius: 16px; }}
    QToolButton#Win:hover {{ background: rgba(255,255,255,40); }}
    QToolButton#WinClose:hover {{ background: #c4352b; border-color: #c4352b; color: white; }}
    QToolButton#Win:pressed, QToolButton#WinClose:pressed {{ background: rgba(255,255,255,28); }}

    QCheckBox {{ spacing: 10px; color: {TEXT}; padding: 3px 0; }}
    QCheckBox:disabled {{ color: {DIM}; }}
    QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {LINE2}; background: #0f1012; border-radius: 4px; }}
    QCheckBox::indicator:hover {{ border-color: {ACC}; }}
    QCheckBox::indicator:checked {{ background: {ACC}; border-color: {ACC}; image: url({check_svg}); }}
    QCheckBox::indicator:disabled {{ border-color: {LINE}; background: #121315; }}
    QCheckBox::indicator:checked:disabled {{ background: #5c5014; border-color: #5c5014; }}

    QPlainTextEdit#Console {{
        background: #08090a; border: 1px solid {LINE}; border-radius: 8px; padding: 8px; color: {TEXT};
        selection-background-color: {ACC}; selection-color: #000;
    }}
    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {LINE2}; min-height: 30px; border-radius: 3px; }}
    QScrollBar::handle:vertical:hover {{ background: {ACC}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QScrollBar:horizontal {{ height: 0; }}
    """


# ----------------------------------------------------------------- custom widgets
class Panel(QFrame):
    """Chamfered panel with a numbered section header, Endfield style."""

    def __init__(self, index, title, parent=None):
        super().__init__(parent)
        self.index, self.title = index, title
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(18, 40, 18, 16)
        self.body.setSpacing(10)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        c = 10
        path = QPainterPath()
        path.addRoundedRect(r, 10, 10)
        p.fillPath(path, QColor(PANEL))
        p.setPen(QPen(QColor(LINE), 1))
        p.drawPath(path)
        # accent mark
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(ACC))
        p.drawRoundedRect(QRectF(r.left() + 14, r.top() - 0.5, 28, 3), 1.5, 1.5)
        # header
        p.setFont(mono_font(8.5))
        p.setPen(QColor(ACC))
        p.drawText(QPointF(r.left() + 18, r.top() + 25), f"{self.index:02d}")
        p.setFont(ui_font(9.5, QFont.DemiBold, 2.2))
        p.setPen(QColor(TEXT))
        p.drawText(QPointF(r.left() + 44, r.top() + 25), self.title.upper())
        fm = p.fontMetrics()
        x = r.left() + 44 + fm.horizontalAdvance(self.title.upper()) + 14
        p.setPen(QPen(QColor(LINE), 1))
        p.drawLine(QPointF(x, r.top() + 21), QPointF(r.right() - c - 10, r.top() + 21))


class Root(QWidget):
    """Rounded window body with a translucent outer frame (FModel-like)."""
    FRAME = 9
    RADIUS = 22

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        win = self.window()
        maxed = win.isMaximized() or win.isFullScreen()
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        rad = 0 if maxed else self.RADIUS
        if not maxed:
            outer = QPainterPath()
            outer.addRoundedRect(r, rad, rad)
            p.fillPath(outer, QColor(255, 255, 255, 46))
            p.setPen(QPen(QColor(255, 255, 255, 72), 1))
            p.drawPath(outer)
        f = 0 if maxed else self.FRAME
        inner = QPainterPath()
        ir = r.adjusted(f, f, -f, -f)
        inner.addRoundedRect(ir, max(rad - f, 0), max(rad - f, 0))
        p.fillPath(inner, QColor(BG))
        p.setPen(QPen(QColor(0, 0, 0, 160), 1))
        p.drawPath(inner)


class Hazard(QWidget):
    """Small diagonal hazard stripe."""

    def __init__(self, w=64, h=10, parent=None):
        super().__init__(parent)
        self.setFixedSize(w, h)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setClipRect(self.rect())
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(ACC))
        h = self.height()
        for x in range(-h, self.width() + h, 9):
            p.drawPolygon(QPolygonF([QPointF(x, h), QPointF(x + h, 0), QPointF(x + h + 4, 0), QPointF(x + 4, h)]))


class Bar(QWidget):
    """Thin segmented progress bar."""

    def __init__(self, height=6, parent=None):
        super().__init__(parent)
        self.setFixedHeight(height)
        self.value = 0.0
        self.busy = False
        self._phase = 0.0

    def set(self, v):
        self.value = max(0.0, min(1.0, v))
        self.update()

    def tick(self):
        self._phase = (self._phase + 0.02) % 1.0
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect()
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(r), r.height() / 2, r.height() / 2)
        p.setClipPath(clip)
        p.fillRect(r, QColor("#0f1012"))
        w = int(r.width() * self.value)
        if w > 0:
            p.fillRect(0, 0, w, r.height(), QColor(ACC))
        if self.busy and self.value < 1.0:
            x = int(r.width() * self._phase)
            p.fillRect(x, 0, 40, r.height(), QColor(255, 212, 0, 60))
        p.setPen(QColor(BG))
        for x in range(0, r.width(), 6):
            p.drawLine(x, 0, x, r.height())


class StatusDot(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(10, 10)
        self.set_state(None)

    def set_state(self, ok):
        c = DIM if ok is None else (ACC if ok else ERR)
        self.setStyleSheet(f"background:{c}; border:none; border-radius:5px;")


class TitleBar(QWidget):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setFixedHeight(52)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 0, 12, 0)
        lay.setSpacing(10)
        icon = QLabel()
        icon.setPixmap(QIcon(res_path("icon.png")).pixmap(QSize(22, 22)))
        lay.addWidget(icon)
        name = QLabel("WUWA PATCHER")
        name.setFont(ui_font(11.5, QFont.Bold, 3))
        lay.addWidget(name)
        sub = QLabel(f"//  PRELOAD TOOL  ·  v{APP_VERSION}")
        sub.setFont(mono_font(8))
        sub.setStyleSheet(f"color:{MUTED};")
        lay.addWidget(sub)
        lay.addStretch(1)
        lay.addWidget(Hazard(70, 10))
        lay.addSpacing(14)
        for txt, obj, slot in (("—", "Win", win.showMinimized), ("✕", "WinClose", win.close)):
            if obj == "WinClose":
                lay.addSpacing(4)
            b = QToolButton()
            b.setObjectName(obj)
            b.setText(txt)
            b.setFixedSize(32, 32)
            b.setFont(ui_font(10))
            b.clicked.connect(slot)
            lay.addWidget(b)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.win.windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, e):
        self.win.showNormal() if self.win.isMaximized() else self.win.showMaximized()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setPen(QColor(LINE))
        p.drawLine(0, self.height() - 1, self.width(), self.height() - 1)


class VersionCard(QWidget):
    """Big 'installed → preload' header with stats."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(92)
        self.info = None

    def set_info(self, info):
        self.info = info
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect()
        info = self.info
        x = 4
        # labels
        p.setFont(mono_font(8))
        p.setPen(QColor(MUTED))
        p.drawText(x, 18, "INSTALLED")
        big = ui_font(30, QFont.Bold, 1)
        p.setFont(big)
        p.setPen(QColor("#9a9ea5"))
        cur = info.installed if info else "—"
        p.drawText(x, 62, cur)
        x += p.fontMetrics().horizontalAdvance(cur) + 22
        # arrow
        p.setPen(QPen(QColor(ACC), 2))
        p.drawLine(x, 48, x + 34, 48)
        p.drawLine(x + 26, 41, x + 34, 48)
        p.drawLine(x + 26, 55, x + 34, 48)
        x += 52
        p.setFont(mono_font(8))
        p.setPen(QColor(MUTED))
        p.drawText(x, 18, "PRELOAD")
        p.setFont(big)
        p.setPen(QColor(ACC))
        nv = info.version if info and not info.error else "—"
        p.drawText(x, 62, nv)
        x += p.fontMetrics().horizontalAdvance(nv) + 34

        # stats
        if info and not info.error:
            stats = [("PACKS", " + ".join(info.packs).upper() or "—"),
                     ("GROUPS", str(info.groups)),
                     ("PATCHED", fmt_bytes(info.patched_bytes)),
                     ("DOWNLOAD", fmt_bytes(info.download_bytes)),
                     ("FILES", str(info.files))]
            for k, v in stats:
                p.setPen(QPen(QColor(LINE), 1))
                p.drawLine(x - 14, 26, x - 14, 64)
                p.setFont(mono_font(7.5))
                p.setPen(QColor(MUTED))
                p.drawText(x, 36, k)
                p.setFont(ui_font(12, QFont.DemiBold, 0.5))
                p.setPen(QColor(TEXT))
                p.drawText(x, 60, v)
                x += max(p.fontMetrics().horizontalAdvance(v), 60) + 30

        # status badge
        if info is None:
            text, col = "NO DATA", DIM
        elif info.error:
            text, col = "PRELOAD NOT FOUND", ERR
        elif info.complete is False:
            text, col = "DOWNLOADING", WARN
        elif info.installed == info.version:
            text, col = "UP TO DATE", OK
        else:
            text, col = "READY", ACC
        p.setFont(ui_font(9, QFont.Bold, 2.5))
        tw = p.fontMetrics().horizontalAdvance(text) + 28
        br = QRectF(r.right() - tw - 2, 30, tw, 28)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(col))
        p.drawRoundedRect(br, 6, 6)
        p.setPen(QColor("#111"))
        p.drawText(br, Qt.AlignCenter, text)
        # baseline
        p.setPen(QPen(QColor(LINE), 1))
        p.drawLine(0, r.bottom() - 6, r.right(), r.bottom() - 6)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(ACC))
        p.drawRoundedRect(QRectF(0, r.bottom() - 7.5, 60, 3), 1.5, 1.5)


# ----------------------------------------------------------------- worker
class Worker(QThread):
    log = Signal(str, str)
    progress = Signal(dict)
    finished_ok = Signal(bool, str)

    def __init__(self, action, opt):
        super().__init__()
        self.action, self.opt = action, opt
        self.cancel = threading.Event()

    def run(self):
        eng = core.Engine(lambda lv, t: self.log.emit(lv, t), lambda d: self.progress.emit(d), self.cancel)
        try:
            if self.action == "check":
                eng.dry_run(self.opt)
            elif self.action == "patch":
                eng.run(self.opt)
            elif self.action == "restore":
                eng.restore(self.opt.game)
            elif self.action == "clean":
                eng.clean_client_state(self.opt.game)
            self.finished_ok.emit(True, "")
        except core.Cancelled:
            self.finished_ok.emit(False, "stopped by user — run again to resume")
        except core.PatchError as e:
            self.finished_ok.emit(False, str(e))
        except Exception as e:  # noqa
            import traceback
            self.finished_ok.emit(False, f"{type(e).__name__}: {e}\n{traceback.format_exc()}")


# ----------------------------------------------------------------- main window
OPTIONS = [
    ("backup", "Backup replaced files", True, "inplace",
     "Every game file that gets replaced or deleted is moved to "
     "<i>_preload_backup_&lt;old&gt;_to_&lt;new&gt;</i> in the game folder first. Moving is instant on the "
     "same drive. Required for <b>Restore</b>. Needs extra space about the size of the changed files."),
    ("verify_dst", "Verify patched files", True, None,
     "Hash every file hpatchz produces and compare it with the manifest. In in-place mode nothing is "
     "replaced unless the check passes. Recommended."),
    ("hardlinks", "Use hardlinks", True, None,
     "Full files from the preload (and unchanged game files in separate-folder mode) are hardlinked "
     "instead of copied: instant and no extra space. Works only on the same drive; falls back to copy."),
    ("assemble_chunks", "Assemble chunks", True, None,
     "If the launcher left a file as <i>*_Chunks/chunk_N</i> pieces, glue them together "
     "(every chunk is md5-checked) instead of reporting the file as missing."),
    ("verify_src", "Verify source files", False, None,
     "Hash the installed files each diff is applied to before patching. Slower, but gives a clear "
     "error if the game files were modified or are from another version."),
    ("check_downloads", "Verify preload download", False, None,
     "Hash every downloaded preload file before starting. Slow (tens of GB). hpatchz and the result "
     "check already catch corrupted diffs, so this is usually not needed."),
    ("full_verify", "Full verify at the end", False, None,
     "After patching, hash every file of the new version instead of checking sizes only. "
     "Takes several minutes on a fast SSD."),
    ("force", "Ignore incomplete preload", False, None,
     "Start even if some preload files are missing or still downloading. Groups whose diff is "
     "missing will fail. Use only if you know what you are doing."),
]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(res_path("wuwa_patcher.ico")))
        self.setWindowFlag(Qt.FramelessWindowHint)
        self.setMinimumSize(980, 720)
        self.worker = None
        self.info = None
        self._last_prog = 0

        self.setAttribute(Qt.WA_TranslucentBackground)
        root = Root()
        self.setCentralWidget(root)
        v = QVBoxLayout(root)
        v.setContentsMargins(Root.FRAME + 1, Root.FRAME + 1, Root.FRAME + 1, Root.FRAME + 1)
        v.setSpacing(0)
        v.addWidget(TitleBar(self))

        content = QWidget()
        c = QVBoxLayout(content)
        c.setContentsMargins(22, 16, 22, 22)
        c.setSpacing(14)
        v.addWidget(content, 1)

        self.card = VersionCard()
        c.addWidget(self.card)

        # ---- paths
        paths = Panel(1, "Paths")
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        paths.body.addLayout(grid)
        self.ed_game = self._path_row(grid, 0, "GAME", "dir",
                                      "Folder with <i>Wuthering Waves.exe</i>, <i>LocalGameResources.json</i> "
                                      "and <i>launcherDownload</i>. The preload is read from "
                                      "<i>&lt;game&gt;\\launcherDownload</i>.")
        self.ed_hpatchz = self._path_row(grid, 1, "PATCHER", "exe",
                                         "<i>hpatchz.exe</i> that ships with the Kuro launcher "
                                         "(<i>KuroGames Launcher\\&lt;version&gt;\\hpatchz.exe</i>). The vanilla "
                                         "HDiffPatch build can't read krpdiff headers. Found automatically.")
        c.addWidget(paths)

        # ---- options
        opts = Panel(2, "Options")
        orow = QHBoxLayout()
        orow.setSpacing(22)
        opts.body.addLayout(orow)
        left = QVBoxLayout()
        left.setSpacing(10)
        orow.addLayout(left, 1)
        seg = QHBoxLayout()
        seg.setSpacing(0)
        self.seg_group = QButtonGroup(self)
        self.btn_inplace = self._seg("IN-PLACE", "l", tip(
            "In-place", "Patch the installed game and set its version in the launcher config, like the old "
                        "Fiddler trick. The game won't log in until the update goes live."))
        self.btn_tree = self._seg("SEPARATE FOLDER", "r", tip(
            "Separate folder", "Build the new version in its own folder. Unchanged files are hardlinked, so "
                               "only patched files take space. The installed game and the launcher stay "
                               "untouched — handy for datamining while still playing."))
        seg.addWidget(self.btn_inplace)
        seg.addWidget(self.btn_tree)
        seg.addStretch(1)
        left.addLayout(seg)

        out_row = QHBoxLayout()
        self.lbl_out = QLabel("OUTPUT")
        self.lbl_out.setFont(mono_font(8))
        self.lbl_out.setStyleSheet(f"color:{MUTED};")
        self.lbl_out.setFixedWidth(64)
        self.ed_out = QLineEdit()
        self.ed_out.setPlaceholderText("next to the game:  <game> <version>")
        self.ed_out.setToolTip(tip("Output folder", "Where the separate-folder build goes. Must be on the "
                                                    "same drive as the game for hardlinks."))
        self.btn_out = QPushButton("BROWSE")
        self.btn_out.clicked.connect(lambda: self._browse(self.ed_out, "dir"))
        out_row.addWidget(self.lbl_out)
        out_row.addWidget(self.ed_out, 1)
        out_row.addWidget(self.btn_out)
        left.addLayout(out_row)
        self.lbl_mode = QLabel()
        self.lbl_mode.setWordWrap(True)
        self.lbl_mode.setFont(ui_font(9))
        self.lbl_mode.setStyleSheet(f"color:{MUTED};")
        left.addWidget(self.lbl_mode)
        left.addStretch(1)
        self.btn_clean = QPushButton("CLEAN CLIENT DATA\n(stuck on “Analyzing patch resources”?)")
        self.btn_clean.setObjectName("Clean")
        self.btn_clean.setFont(ui_font(8, QFont.DemiBold, 0.8))
        self.btn_clean.setFixedHeight(40)
        self.btn_clean.setCursor(Qt.PointingHandCursor)
        self.btn_clean.setToolTip(tip(
            "Clean client data",
            "For when the game was rolled back with the launcher's Repair instead of <b>Restore</b>, and now "
            "hangs on <i>Analyzing patch resources</i>. A newer client leaves its hotpatch versions in "
            "<i>Client\\Saved\\DeviceSaved\\DeviceStorage.db</i> and its resources in "
            "<i>Client\\Saved\\Resources\\&lt;newer version&gt;</i>; the older client then tries to "
            "\"revert\" them and gets stuck. This removes only records and folders <b>newer than the installed "
            "version</b> (the database is backed up first). The game then re-downloads its own hotpatch."))
        left.addWidget(self.btn_clean)
        sep = QFrame()
        sep.setFixedWidth(1)
        sep.setStyleSheet(f"background:{LINE};")
        orow.addWidget(sep)

        cg = QGridLayout()
        cg.setHorizontalSpacing(24)
        cg.setVerticalSpacing(2)
        self.checks = {}
        for i, (key, label, default, only, body) in enumerate(OPTIONS):
            cb = QCheckBox(label)
            cb.setChecked(default)
            cb.setToolTip(tip(label, body))
            cb.setCursor(Qt.PointingHandCursor)
            self.checks[key] = (cb, only)
            cg.addWidget(cb, i // 2, i % 2)
        orow.addLayout(cg, 1)
        c.addWidget(opts)

        # ---- action bar
        act = QHBoxLayout()
        act.setSpacing(10)
        self.lbl_stage = QLabel("IDLE")
        self.lbl_stage.setFont(ui_font(10, QFont.Bold, 2))
        self.lbl_stage.setStyleSheet(f"color:{ACC};")
        self.lbl_detail = QLabel("")
        self.lbl_detail.setFont(mono_font(8.5))
        self.lbl_detail.setStyleSheet(f"color:{MUTED};")
        stage_col = QVBoxLayout()
        stage_col.setSpacing(4)
        stage_col.addWidget(self.lbl_stage)
        stage_col.addWidget(self.lbl_detail)
        act.addLayout(stage_col, 1)

        self.btn_check = QPushButton("CHECK")
        self.btn_check.setToolTip(tip("Check", "Read the manifests, make sure the preload is fully "
                                               "downloaded and show what will be patched. Changes nothing."))
        self.btn_restore = QPushButton("RESTORE")
        self.btn_restore.setToolTip(tip("Restore", "Undo an in-place patch using the backup folder: puts the "
                                                   "old files back, restores the launcher config and the game's "
                                                   "own hotpatch data (<i>DeviceStorage.db</i>, "
                                                   "<i>Saved\\Resources\\&lt;old version&gt;</i>) and removes "
                                                   "what the newer client created."))
        self.btn_patch = PatchButton("PATCH")
        for b in (self.btn_check, self.btn_restore):
            b.setFont(ui_font(9.5, QFont.DemiBold, 2))
            b.setFixedHeight(42)
            b.setCursor(Qt.PointingHandCursor)
        act.addWidget(self.btn_check)
        act.addWidget(self.btn_restore)
        act.addWidget(self.btn_patch)
        c.addLayout(act)

        self.bar_all = Bar(6)
        self.bar_cur = Bar(3)
        c.addWidget(self.bar_all)
        c.addWidget(self.bar_cur)
        c.addSpacing(2)

        # ---- console
        con = Panel(3, "Log")
        con.body.setContentsMargins(18, 40, 18, 12)
        self.console = QPlainTextEdit()
        self.console.setObjectName("Console")
        self.console.setReadOnly(True)
        self.console.setFont(mono_font(9))
        self.console.setMaximumBlockCount(20000)
        con.body.addWidget(self.console, 1)
        foot = QHBoxLayout()
        self.lbl_settings = QLabel(f"settings · {settings_path()}")
        self.lbl_settings.setFont(mono_font(7.5))
        self.lbl_settings.setStyleSheet(f"color:{DIM};")
        foot.addWidget(self.lbl_settings, 1)
        for txt, slot in (("COPY", self._copy_log), ("CLEAR", self.console.clear)):
            b = QPushButton(txt)
            b.setObjectName("Ghost")
            b.setFont(ui_font(8.5, QFont.DemiBold, 1.5))
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(slot)
            foot.addWidget(b)
        foot.addWidget(QSizeGrip(self), 0, Qt.AlignBottom | Qt.AlignRight)
        con.body.addLayout(foot)
        c.addWidget(con, 1)

        # ---- wiring
        self.btn_inplace.toggled.connect(self._mode_changed)
        self.btn_check.clicked.connect(lambda: self._start("check"))
        self.btn_patch.clicked.connect(self._patch_or_stop)
        self.btn_restore.clicked.connect(lambda: self._start("restore"))
        self.btn_clean.clicked.connect(self._clean)
        self.ed_game.editingFinished.connect(self._game_changed)
        self.ed_hpatchz.editingFinished.connect(self._refresh)
        self.anim = QTimer(self)
        self.anim.timeout.connect(self._animate)

        self._load_settings()
        self._game_changed()
        self.log("head", f"{APP_NAME} v{APP_VERSION} ready")
        self.log("dim", "hover any option for an explanation")

    # ------------------------------------------------ builders
    def _path_row(self, grid, row, label, kind, body):
        lb = QLabel(label)
        lb.setFont(mono_font(8))
        lb.setStyleSheet(f"color:{MUTED};")
        lb.setFixedWidth(64)
        ed = QLineEdit()
        ed.setToolTip(tip(label.title(), body))
        dot = StatusDot()
        b = QPushButton("BROWSE")
        b.setFont(ui_font(8.5, QFont.DemiBold, 1.5))
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda: self._browse(ed, kind))
        grid.addWidget(lb, row, 0)
        grid.addWidget(ed, row, 1)
        grid.addWidget(dot, row, 2)
        grid.addWidget(b, row, 3)
        ed.dot = dot
        return ed

    def _seg(self, text, pos, tooltip):
        b = QPushButton(text)
        b.setObjectName("Seg")
        b.setProperty("side", pos)
        b.setCheckable(True)
        b.setFont(ui_font(9, QFont.Bold, 2))
        b.setToolTip(tooltip)
        b.setCursor(Qt.PointingHandCursor)
        self.seg_group.addButton(b)
        return b

    # ------------------------------------------------ paths
    def _browse(self, ed, kind):
        start = ed.text() or self.ed_game.text() or str(Path.home())
        if kind == "dir":
            p = QFileDialog.getExistingDirectory(self, "Select folder", start)
        else:
            p, _ = QFileDialog.getOpenFileName(self, "Select hpatchz.exe", start, "hpatchz (hpatchz*.exe hpatchz);;All files (*)")
        if p:
            ed.setText(str(Path(p)))
            if ed is self.ed_game:
                self._game_changed()
            else:
                self._refresh()

    def _game_changed(self):
        game = self.ed_game.text().strip()
        if game:
            if not self.ed_hpatchz.text().strip() or not Path(self.ed_hpatchz.text()).is_file():
                hp = core.find_launcher_hpatchz(game)
                if hp:
                    self.ed_hpatchz.setText(hp)
        self._refresh()

    def _refresh(self):
        game, hp = self.ed_game.text().strip(), self.ed_hpatchz.text().strip()
        pre = self.preload_dir()
        self.ed_game.dot.set_state((Path(game) / "LocalGameResources.json").is_file() and
                                   (Path(pre) / "launcherDownloadConfig.json").is_file() if game else None)
        self.ed_hpatchz.dot.set_state(Path(hp).is_file() if hp else None)
        self.info = core.inspect(game, pre) if game else None
        self.card.set_info(self.info)

    def preload_dir(self):
        g = self.ed_game.text().strip()
        return str(Path(g) / "launcherDownload") if g else ""

    def _mode_changed(self):
        inplace = self.btn_inplace.isChecked()
        self.lbl_mode.setText(
            "Patches the installed game and bumps its version in the launcher config. "
            "Use Restore to go back." if inplace else
            "Builds the new version in its own folder; unchanged files are hardlinked. "
            "The installed game stays playable.")
        for w in (self.lbl_out, self.ed_out, self.btn_out):
            w.setEnabled(not inplace)
        for key, (cb, only) in self.checks.items():
            if only:
                cb.setEnabled((only == "inplace") == inplace)
        self.btn_restore.setEnabled(inplace and self.worker is None)

    # ------------------------------------------------ run
    def _options(self):
        c = {k: cb.isChecked() for k, (cb, _) in self.checks.items()}
        return core.Options(game=self.ed_game.text().strip(), preload=self.preload_dir(),
                            hpatchz=self.ed_hpatchz.text().strip(),
                            mode="inplace" if self.btn_inplace.isChecked() else "tree",
                            out=self.ed_out.text().strip(), **c)

    def _patch_or_stop(self):
        if self.worker:
            self.worker.cancel.set()
            self.btn_patch.setEnabled(False)
            self.btn_patch.setText("STOPPING")
            self.log("warn", "stopping after the current step…")
        else:
            self._start("patch")

    def _ask(self, title, text):
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setIcon(QMessageBox.Warning)
        box.setTextFormat(Qt.RichText)
        box.setText(text)
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Cancel)
        return box.exec() == QMessageBox.Yes

    def _clean(self):
        game = self.ed_game.text().strip()
        if not game or not Path(game).is_dir():
            self.log("err", "game folder is not set")
            return
        try:
            plan = core.plan_clean(game)
        except Exception as e:  # noqa
            self.log("err", f"can't read client data: {e}")
            return
        if not plan["keys"] and not plan["dirs"]:
            self.log("ok", f"nothing to clean — client data matches the installed version {plan['installed']}")
            return
        dirs = "".join(f"<br>&nbsp;&nbsp;• {Path(d).relative_to(game).as_posix()}" for d in plan["dirs"][:8])
        text = (f"Installed version: <b>{plan['installed']}</b><br><br>"
                f"Remove <b>{len(plan['keys'])}</b> hotpatch records newer than it from DeviceStorage.db "
                f"(a backup is made)")
        if plan["dirs"]:
            text += f"<br>and delete <b>{len(plan['dirs'])}</b> folders ({fmt_bytes(plan['bytes'])}):{dirs}"
        text += "<br><br>Close the game first. Continue?"
        if self._ask("Clean client data", text):
            self._start("clean")

    def _start(self, action):
        opt = self._options()
        if action == "patch" and opt.mode == "inplace" and not self._ask(
                "In-place patch",
                "The game will be patched to the new version and <b>won't be playable until the update "
                "is live</b>.<br><br>Don't launch it before that — a newer client rewrites its hotpatch data. "
                "To go back, use <b>Restore</b> (keep <i>Backup replaced files</i> on), not the launcher's Repair."
                "<br><br>Continue?"):
            return
        if not opt.game or not Path(opt.game).is_dir():
            self.log("err", "game folder is not set")
            return
        if action in ("check", "patch") and not (Path(opt.preload) / "launcherDownloadConfig.json").is_file():
            self.log("err", "no preload in the game folder (launcherDownload\\launcherDownloadConfig.json not found)")
            return
        self._save_settings()
        self.worker = Worker(action, opt)
        self.worker.log.connect(self.log)
        self.worker.progress.connect(self._progress)
        self.worker.finished_ok.connect(self._finished)
        self._set_running(True, action)
        self.console.appendPlainText("")
        self.worker.start()

    def _set_running(self, running, action=""):
        for w in (self.btn_check, self.btn_restore, self.btn_clean, self.ed_game, self.ed_hpatchz,
                  self.btn_inplace, self.btn_tree):
            w.setEnabled(not running)
        for cb, _ in self.checks.values():
            cb.setEnabled(not running)
        if running:
            self.btn_patch.setText("STOP")
            self.btn_patch.set_stop(True)
            self.btn_patch.setEnabled(action == "patch")
            self.lbl_stage.setText({"check": "CHECKING", "patch": "PATCHING", "restore": "RESTORING",
                                    "clean": "CLEANING"}[action])
            self.lbl_detail.setText("")
            self.bar_all.set(0)
            self.bar_cur.set(0)
            self.bar_all.busy = True
            self.anim.start(30)
        else:
            self.btn_patch.setText("PATCH")
            self.btn_patch.set_stop(False)
            self.btn_patch.setEnabled(True)
            self.bar_all.busy = False
            self.anim.stop()
            self._mode_changed()

    def _animate(self):
        self.bar_all.tick()

    def _progress(self, d):
        st = d.get("stage")
        if "overall" in d:
            self.bar_all.set(d["overall"])
        if st == "group":
            self.lbl_stage.setText(f"GROUP {d['index']} / {d['total']}")
            self.bar_cur.set(0)
        elif st in ("patch", "verify", "restore"):
            size = d.get("size") or 1
            self.bar_cur.set(d.get("done", 0) / size)
            if st == "patch":
                det = f"{d['name']}  ·  {fmt_bytes(d['done'])} / {fmt_bytes(size)}  ·  {d['speed'] / 1024 ** 2:.0f} MB/s"
            elif st == "verify" and "speed" in d:
                det = f"md5  {d['name']}  ·  {fmt_bytes(d['done'])} / {fmt_bytes(size)}  ·  {d['speed'] / 1024 ** 2:.0f} MB/s"
            else:
                det = f"{st}  {d.get('name', '')}  {d.get('done', 0)} / {size}"
            self.lbl_detail.setText(det)
        elif st == "done":
            self.bar_all.set(1)
            self.bar_cur.set(1)

    def _finished(self, ok, msg):
        action = self.worker.action if self.worker else ""
        self.worker = None
        self._set_running(False)
        if ok:
            self.lbl_stage.setText("COMPLETE" if action != "check" else "CHECK DONE")
            self.lbl_detail.setText("")
        else:
            self.lbl_stage.setText("STOPPED" if msg.startswith("stopped") else "ERROR")
            self.log("warn" if msg.startswith("stopped") else "err", msg)
        self._refresh()

    # ------------------------------------------------ log
    def log(self, level, text):
        col = {"head": ACC, "info": TEXT, "ok": OK, "warn": WARN, "err": ERR, "dim": MUTED}.get(level, TEXT)
        ts = time.strftime("%H:%M:%S")
        esc = (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
               .replace("\n", "<br>").replace("  ", "&nbsp;&nbsp;"))
        mark = {"head": "▍", "ok": "✓", "warn": "!", "err": "✕"}.get(level, "·")
        weight = "font-weight:600;" if level == "head" else ""
        self.console.appendHtml(f"<span style='color:{DIM}'>{ts}</span>&nbsp;"
                                f"<span style='color:{col}'>{mark}</span>&nbsp;"
                                f"<span style='color:{col};{weight}'>{esc}</span>")
        self.console.moveCursor(QTextCursor.End)

    def _copy_log(self):
        QGuiApplication.clipboard().setText(self.console.toPlainText())
        self.log("dim", "log copied to clipboard")

    # ------------------------------------------------ settings
    def _load_settings(self):
        s = {}
        try:
            s = json.loads(settings_path().read_text(encoding="utf-8"))
        except Exception:  # noqa
            pass
        default_game = r"D:\Games\KuroGames Launcher\Wuthering Waves Game"
        self.ed_game.setText(s.get("game", default_game if Path(default_game).is_dir() else ""))
        self.ed_hpatchz.setText(s.get("hpatchz", ""))
        self.ed_out.setText(s.get("out", ""))
        (self.btn_tree if s.get("mode") == "tree" else self.btn_inplace).setChecked(True)
        for k, v in (s.get("options") or {}).items():
            if k in self.checks:
                self.checks[k][0].setChecked(bool(v))
        g = s.get("geometry")
        if g and len(g) == 4:
            self.setGeometry(*g)
        else:
            self.resize(1180, 900)
        self._mode_changed()

    def _save_settings(self):
        g = self.normalGeometry() if self.isMaximized() else self.geometry()
        s = {"game": self.ed_game.text().strip(), "hpatchz": self.ed_hpatchz.text().strip(),
             "out": self.ed_out.text().strip(), "mode": "inplace" if self.btn_inplace.isChecked() else "tree",
             "options": {k: cb.isChecked() for k, (cb, _) in self.checks.items()},
             "geometry": [g.x(), g.y(), g.width(), g.height()]}
        try:
            core.save_json(settings_path(), s)
        except Exception:  # noqa
            pass

    def closeEvent(self, e):
        self._save_settings()
        if self.worker:
            self.worker.cancel.set()
            self.worker.wait(8000)
        e.accept()


class PatchButton(QPushButton):
    """Big chamfered accent button."""

    def __init__(self, text):
        super().__init__(text)
        self.setFixedSize(190, 42)
        self.setCursor(Qt.PointingHandCursor)
        self.setFont(ui_font(11, QFont.Bold, 4))
        self.stop = False
        self.setStyleSheet("border:none; background:transparent;")

    def set_stop(self, v):
        self.stop = v
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        c = 12
        poly = QPolygonF([QPointF(r.left(), r.top()), QPointF(r.right() - c, r.top()),
                          QPointF(r.right(), r.top() + c), QPointF(r.right(), r.bottom()),
                          QPointF(r.left() + c, r.bottom()), QPointF(r.left(), r.bottom() - c)])
        if not self.isEnabled():
            fill, fg = QColor("#3a3420"), QColor("#7a6d3a")
        elif self.stop:
            fill, fg = QColor(ERR if self.underMouse() else "#d8473d"), QColor("#fff")
        else:
            fill, fg = QColor("#ffe14d" if self.underMouse() else ACC), QColor("#111")
        if self.isDown():
            fill = fill.darker(115)
        p.setPen(Qt.NoPen)
        p.setBrush(fill)
        p.drawPolygon(poly)
        p.setPen(QPen(fg.darker(110) if not self.stop else fg, 1))
        for i in range(3):
            x = r.left() + 14 + i * 5
            p.drawLine(QPointF(x, r.top() + 14), QPointF(x, r.bottom() - 14))
        p.setFont(self.font())
        p.setPen(fg)
        p.drawText(r.adjusted(16, 0, 0, 0), Qt.AlignCenter, self.text())

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()


def main():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("wuwa.patcher")
        except Exception:  # noqa
            pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(QIcon(res_path("wuwa_patcher.ico")))
    app.setFont(ui_font(9.5))
    app.setStyleSheet(stylesheet(write_check_svg()))
    w = MainWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
