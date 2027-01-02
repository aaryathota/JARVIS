"""The robot's windows: the character, his speech bubble, and the two web pages (quick panel and control centre)."""

import ctypes
import json
import math
import mimetypes
import os
import time
from ctypes import wintypes

from PySide6.QtCore import (Property, QBuffer, QByteArray, QEasingCurve, QEvent, QFile, QIODevice, QObject, QPoint, QPropertyAnimation,
                            QRect, QRectF, QSize, Qt, QTimer, QUrl, Signal, Slot)
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetrics, QGuiApplication, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import (QWebEnginePage, QWebEngineProfile, QWebEngineScript, QWebEngineSettings, QWebEngineUrlScheme,
                                     QWebEngineUrlSchemeHandler)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QHBoxLayout, QToolButton, QWidget

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
FLOATING = Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.NoDropShadowWindowHint

import jarvis_events

user32 = ctypes.WinDLL("user32")                       # our own copy: others declare the same functions differently on windll
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]


def register_scheme():
    """jarvis://app/ serves companion/web and nothing else. Must run before QApplication."""
    scheme = QWebEngineUrlScheme(b"jarvis")
    scheme.setSyntax(QWebEngineUrlScheme.Syntax.Host)
    scheme.setFlags(QWebEngineUrlScheme.Flag.SecureScheme | QWebEngineUrlScheme.Flag.CorsEnabled | QWebEngineUrlScheme.Flag.LocalScheme
                    | QWebEngineUrlScheme.Flag.LocalAccessAllowed)
    QWebEngineUrlScheme.registerScheme(scheme)


class _Files(QWebEngineUrlSchemeHandler):
    def requestStarted(self, job):
        name = job.requestUrl().path().lstrip("/")
        if name == "qwebchannel.js":
            source = QFile(":/qtwebchannel/qwebchannel.js")
            source.open(QIODevice.ReadOnly)
            data = bytes(source.readAll())
        else:
            path = os.path.realpath(os.path.join(WEB, name))
            if not path.startswith(os.path.realpath(WEB) + os.sep) or not os.path.isfile(path):
                job.fail(job.Error.UrlNotFound)
                return
            with open(path, "rb") as f:
                data = f.read()
        kind = "text/javascript" if name.endswith(".js") else mimetypes.guess_type(name)[0] or "application/octet-stream"
        buffer = QBuffer(job)
        buffer.setData(QByteArray(data))
        buffer.open(QIODevice.ReadOnly)
        job.reply(kind.encode(), buffer)


class _Page(QWebEnginePage):
    log = Signal(str)

    def acceptNavigationRequest(self, url, kind, main_frame):
        return url.scheme() == "jarvis"

    def javaScriptConsoleMessage(self, level, message, line, source):
        if level != QWebEnginePage.JavaScriptConsoleMessageLevel.InfoMessageLevel:
            print(f"[WINDOW] {os.path.basename(source)}:{line} {message}")
            self.log.emit(message)


class Web:
    """One private, memory-only browser profile for the robot's own pages"""

    def __init__(self, app):
        self.files = _Files()
        self.profile = QWebEngineProfile(app)
        self.profile.installUrlSchemeHandler(b"jarvis", self.files)

    def page(self, view, name, transparent=False):
        page = _Page(self.profile, view)
        page.setBackgroundColor(Qt.transparent if transparent else QColor("#fdf3f7"))
        view.setPage(page)
        view.setContextMenuPolicy(Qt.NoContextMenu)
        page.load(QUrl(f"jarvis://app/{name}"))
        return page


# ---------------------------------------------------------------------------------------------------- the character
def click_through(widget, on):
    handle = int(widget.winId())
    style = user32.GetWindowLongPtrW(handle, -20)
    user32.SetWindowLongPtrW(handle, -20, style | 0x80020 if on else style & ~0x20)


class RobotWindow(QWidget):
    """A small see-through window. Clicks land on the robot only; the empty area around him passes them through."""

    clicked, petted, twice, menu = Signal(), Signal(), Signal(), Signal(QPoint)
    dragging, dropped, files, hover = Signal(bool), Signal(), Signal(list), Signal(bool)
    BASE = QSize(122, 127)

    def __init__(self, web):
        super().__init__(None, FLOATING | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("JARVIS")
        self.view = QWebEngineView(self)
        self.view.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.view.setFocusPolicy(Qt.NoFocus)
        self.page = web.page(self.view, "robot.html", transparent=True)
        self.ready = False
        self.page.loadFinished.connect(self._loaded)
        self.glass = QWidget(self)                     # catches the mouse above the web view
        self.glass.setMouseTracking(True)
        self.glass.installEventFilter(self)
        self.glass.setAcceptDrops(True)
        self.glass.setCursor(Qt.PointingHandCursor)
        self.glass.setAccessibleName("JARVIS robot")
        self._queue, self._sent = [], {}
        self._press = self._grab = None
        self._moved = self._over = False
        self._through = None
        self._strokes = []
        self.zoom = 1.0
        self.glide = QPropertyAnimation(self, b"pos", self)

    def set_size(self, scale):
        self.resize(self.BASE * scale)

    def resizeEvent(self, _):
        self.view.setGeometry(self.rect())
        self.glass.setGeometry(self.rect())
        self.glass.raise_()

    def _loaded(self, ok):
        self.ready = ok
        for code in self._queue:
            self.page.runJavaScript(code)
        self._queue.clear()

    def js(self, name, *args):
        code = f"jarvis.{name}({','.join(json.dumps(a) for a in args)})"
        if self.ready:
            self.page.runJavaScript(code)
        elif name not in ("look", "level", "word"):
            self._queue.append(code)

    def put(self, name, value):
        """Like js(), but only when the value changed"""
        if self._sent.get(name) != value:
            self._sent[name] = value
            self.js(name, value)

    def head(self):
        """The middle of his head on the screen"""
        return self.mapToGlobal(QPoint(self.width() // 2, int(self.height() * (1 - .56 * self.zoom))))

    def over_body(self, point):
        """Is this screen position on the robot? Two ellipses, head and body, that follow his size."""
        p = self.mapFromGlobal(point)
        x, y = (p.x() / self.width() - .5) / self.zoom, (1 - p.y() / self.height()) / self.zoom
        return (x / .4) ** 2 + ((y - .57) / .3) ** 2 <= 1 or (x / .24) ** 2 + ((y - .24) / .22) ** 2 <= 1

    def watch(self, cursor):
        """Called many times a second: who gets the mouse, and is it resting on him?"""
        over = self._press is not None or (self.isVisible() and not jarvis_events.hands and self.over_body(cursor))
        if over != (self._through is False):
            handle = int(self.winId())
            style = user32.GetWindowLongPtrW(handle, -20)
            user32.SetWindowLongPtrW(handle, -20, (style | 0x80000) & ~0x20 if over else style | 0x80020)
            self._through = not over
        if over != self._over:
            self._over = over
            self.hover.emit(over)

    def eventFilter(self, _, event):
        kind = event.type()
        if kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            self.glide.stop()
            self._press, self._grab, self._moved = event.globalPosition().toPoint(), self.pos(), False
        elif kind == QEvent.MouseButtonDblClick:
            self.twice.emit()
        elif kind == QEvent.MouseMove:
            here = event.globalPosition().toPoint()
            if self._press is None:
                self._stroke(here.x())
            elif self._moved or (here - self._press).manhattanLength() > 6:
                if not self._moved:
                    self._moved = True
                    self.dragging.emit(True)
                self.move(self._grab + here - self._press)
        elif kind == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton and self._press is not None:
            self._press = None
            if self._moved:
                self.dragging.emit(False)
                self.dropped.emit()
            else:
                self.clicked.emit()
        elif kind == QEvent.ContextMenu:
            self.menu.emit(event.globalPos())
        elif kind == QEvent.DragEnter:
            if any(u.isLocalFile() for u in event.mimeData().urls()):
                event.acceptProposedAction()
                self.js("gesture", "peek")
        elif kind == QEvent.DragMove:
            event.acceptProposedAction()
        elif kind == QEvent.Drop:
            event.acceptProposedAction()
            self.files.emit([u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()])
        else:
            return False
        return True

    def _stroke(self, x):
        """Moving the mouse back and forth over his head counts as petting him"""
        now = time.monotonic()
        self._strokes = [s for s in self._strokes if now - s[0] < 1.3] + [(now, x)]
        turns, direction, far = 0, 0, self._strokes[0][1]
        for _, at in self._strokes:
            if abs(at - far) > 14:
                new = 1 if at > far else -1
                turns += direction not in (0, new)
                direction, far = new, at
        if turns >= 4:
            self._strokes = []
            self.petted.emit()

    def travel(self, to, ms=520):
        if ms and to != self.pos():
            self.glide.stop()
            self.glide.setDuration(ms)
            self.glide.setEasingCurve(QEasingCurve.InOutSine if ms > 700 else QEasingCurve.OutCubic)
            self.glide.setStartValue(self.pos())
            self.glide.setEndValue(to)
            self.glide.start()
        else:
            self.move(to)


# ---------------------------------------------------------------------------------------------------- speech bubble
_ICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{}" stroke-width="1.7" '
         'stroke-linecap="round" stroke-linejoin="round">{}</svg>')
ICONS = {
    "mic": '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3"/>',
    "mic_off": '<path d="M9 9v2a3 3 0 0 0 4.6 2.5M15 10.500V6a3 3 0 0 0-5.700-1.300M5.500 11.500a6.500 6.500 0 0 0 10.300 5.300M18.500 11.500a6.500 6.500 0 0 1-.6 2.700M12 18v3M4 3l16 17"/>',
    "chat": '<path d="M20 11.5a7.500 7.500 0 0 1-11 6.600L4 19.500l1.500-4.700A7.500 7.500 0 1 1 20 11.500Z"/><path d="M9 10.500h6M9 13.500h3.500"/>',
    "apps": '<rect x="4" y="4" width="6.500" height="6.500" rx="1.800"/><rect x="13.500" y="4" width="6.500" height="6.500" rx="1.800"/><rect x="4" y="13.500" width="6.500" height="6.500" rx="1.800"/><rect x="13.500" y="13.500" width="6.500" height="6.500" rx="1.800"/>',
    "screen": '<rect x="3.5" y="5" width="17" height="11.500" rx="2"/><path d="M9 20h6M12 16.500V20"/>',
    "music": '<path d="M9 17.500V6l10-2v11.500"/><circle cx="6.500" cy="17.500" r="2.500"/><circle cx="16.500" cy="15.500" r="2.500"/>',
    "play": '<rect x="3" y="5.500" width="18" height="13" rx="4"/><path d="m10.500 9.300 4.500 2.700-4.500 2.700Z"/>',
    "search": '<circle cx="10.500" cy="10.500" r="6"/><path d="m15 15 5 5"/>',
    "film": '<rect x="4" y="9.500" width="16" height="10" rx="1.500"/><path d="m4.500 9 14.500-4M9 7.700l2 2M14 6.300l2 2.200"/>',
    "mail": '<rect x="3.500" y="5.500" width="17" height="13" rx="2.500"/><path d="m4.500 7.500 7.500 6 7.500-6"/>',
    "bolt": '<path d="M13 3 5.500 13.500H11L10 21l8-11h-5.500Z"/>',
    "check": '<path d="m5 12.500 4.500 4.500L19 7.500"/>',
    "settings": '<path d="M4 7h9M18 7h2M4 17h3M12 17h8"/><circle cx="15.500" cy="7" r="2.300"/><circle cx="9.500" cy="17" r="2.300"/>',
}


def icon(name, color="#0b7550"):
    picture = QPixmap(48, 48)
    picture.fill(Qt.transparent)
    painter = QPainter(picture)
    QSvgRenderer(QByteArray(_ICON.format(color, ICONS[name]).encode())).render(painter)
    painter.end()
    return QIcon(picture)


class Wave(QWidget):
    """Microphone level as moving bars: flat when nothing is heard"""

    def __init__(self, parent):
        super().__init__(parent)
        self.setFixedHeight(26)
        self.bars, self.level = [0.0] * 23, 0.0

    def feed(self, level):
        self.level = max(level, self.level * .7)

    def tick(self):
        self.bars = self.bars[1:] + [self.level]
        self.level *= .82
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        step, middle = self.width() / len(self.bars), self.height() / 2
        for i, value in enumerate(self.bars):
            tall = 3 + value * (self.height() - 4)
            p.setBrush(QColor(43, 179, 126, int(90 + 165 * min(1, value * 1.6))))
            p.drawRoundedRect(QRectF(i * step + step * .25, middle - tall / 2, step * .5, tall), 2, 2)


class Bubble(QWidget):
    """Glass card beside the robot: what he says, and the four controls when the mouse is on him"""

    pressed, opened = Signal(str), Signal()
    WIDE, PAD, EDGE = 236, 14, 12

    def __init__(self):
        super().__init__(None, FLOATING | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.text, self.controls, self.side = "", False, "left"
        self.typeface = QFont("Segoe UI Variable Text", 10)
        self.setFont(self.typeface)
        self.wave = Wave(self)
        self.row = QWidget(self)
        layout = QHBoxLayout(self.row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.buttons = {}
        for name, label in (("mic", "Talk to JARVIS"), ("chat", "Open chat"), ("apps", "Control centre"), ("settings", "Settings")):
            button = QToolButton(self.row)
            button.setIcon(icon(name))
            button.setIconSize(QSize(21, 21))
            button.setFixedSize(42, 42)
            button.setToolTip(label)
            button.setAccessibleName(label)
            button.setCursor(Qt.PointingHandCursor)
            button.setStyleSheet("QToolButton{border:1px solid rgba(243,160,196,.7);border-radius:21px;background:rgba(255,255,255,.75)}"
                                 "QToolButton:hover{background:#dff7eb;border-color:#3ccf95}QToolButton:pressed{background:#c6f3de}")
            button.clicked.connect(lambda _=False, n=name: self.pressed.emit(n))
            layout.addWidget(button)
            self.buttons[name] = button
        self.fade = QPropertyAnimation(self, b"windowOpacity", self)
        self.fade.finished.connect(lambda: self.hide() if self.windowOpacity() < .05 else None)
        self.timer = QTimer(self, singleShot=True, timeout=self.say_nothing)

    def say(self, text, seconds=None):
        text = " ".join(text.split())
        self.text = text if len(text) <= 190 else text[:185].rsplit(" ", 1)[0] + "…"
        self.timer.start(int(1000 * (seconds or min(14, 2.6 + len(self.text) / 17))))
        self._arrange()

    def say_nothing(self):
        self.text = ""
        self._arrange()

    def show_controls(self, on):
        if on != self.controls:
            self.controls = on
            self._arrange()

    def _lines(self):
        return QFontMetrics(self.typeface).boundingRect(QRect(0, 0, self.WIDE - 2 * self.PAD, 900), Qt.TextWordWrap, self.text).height()

    def _arrange(self):
        if not self.text and not self.controls:
            self._fade(0, 130)
            return
        high, y = 2 * self.EDGE + 2 * self.PAD - 2, self.EDGE + self.PAD - 1
        self.text_box = QRect(self.EDGE + self.PAD, y, self.WIDE - 2 * self.PAD, self._lines() if self.text else 0)
        y += self.text_box.height()
        for part, tall in ((self.wave, 26), (self.row, 42)):
            part.setVisible(self.controls)
            if self.controls:
                y += 8 if y > self.EDGE + self.PAD else 0
                part.setGeometry(self.EDGE + self.PAD + (5 if part is self.row else 0), y, self.WIDE - 2 * self.PAD - (10 if part is self.row else 0), tall)
                y += tall
        self.resize(self.WIDE + 2 * self.EDGE, y + self.PAD + self.EDGE - 1)
        self.place()
        self.update()
        self._fade(1, 170)

    def _fade(self, to, ms):
        if to and not self.isVisible():
            self.setWindowOpacity(0)
            self.show()
        if self.isVisible() and (self.fade.state() == self.fade.State.Stopped and abs(self.windowOpacity() - to) > .01 or self.fade.endValue() != to):
            self.fade.stop()
            self.fade.setDuration(ms)
            self.fade.setStartValue(self.windowOpacity())
            self.fade.setEndValue(float(to))
            self.fade.start()

    anchor = None                                    # the robot's window

    def place(self):
        robot, screen = self.anchor.geometry(), self.anchor.screen().availableGeometry()
        self.side = "left" if robot.center().x() > screen.center().x() else "right"
        inset = int(robot.width() * (.5 - .42 * self.anchor.zoom))
        x = robot.left() + inset - self.width() + 4 if self.side == "left" else robot.right() - inset - 4
        y = self.anchor.head().y() - self.height() // 2 - 6
        self.move(min(max(x, screen.left()), screen.right() - self.width()), min(max(y, screen.top()), screen.bottom() - self.height()))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        box = QRectF(self.rect()).adjusted(self.EDGE, self.EDGE, -self.EDGE, -self.EDGE)
        shape = QPainterPath()
        shape.addRoundedRect(box, 18, 18)
        tail, y = QPainterPath(), min(max(self.anchor.head().y() - self.y(), box.top() + 26), box.bottom() - 26)
        x, out = (box.right() - 1, 9) if self.side == "left" else (box.left() + 1, -9)
        tail.moveTo(x, y - 8)
        tail.quadTo(x + out * .4, y - 2, x + out, y + 2)
        tail.quadTo(x + out * .3, y + 5, x, y + 8)
        shape = shape.united(tail)
        p.setPen(Qt.NoPen)
        for spread in range(8, 0, -1):               # soft shadow
            p.setPen(QPen(QColor(122, 58, 90, 5), spread * 2.2))
            p.setBrush(Qt.NoBrush)
            p.drawPath(shape.translated(0, 2))
        glass = QLinearGradient(box.topLeft(), box.bottomLeft())
        glass.setColorAt(0, QColor(255, 253, 254, 249))
        glass.setColorAt(1, QColor(238, 250, 244, 245))
        p.setBrush(glass)
        p.setPen(QPen(QColor(243, 160, 196, 220), 1.3))
        p.drawPath(shape)
        if self.text:
            p.setFont(self.typeface)
            p.setPen(QColor("#2f2a3c"))
            p.drawText(self.text_box, Qt.TextWordWrap, self.text)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.opened.emit()


# ---------------------------------------------------------------------------------------------------- panel and control centre
class Bridge(QObject):
    """The web pages call Python through here: call(id, action, json) is answered with reply(id, json)"""

    reply, event = Signal(int, str), Signal(str)

    def __init__(self, services, pool, later):
        super().__init__()
        self.services, self.pool, self.later = services, pool, later

    @Slot(int, str, str)
    def call(self, number, name, args):
        self.pool.submit(self._work, number, name, args)

    def _work(self, number, name, args):
        from companion.services import Problem
        try:
            answer = {"ok": True, "value": self.services.call(name, json.loads(args))}
        except Problem as e:
            answer = {"ok": False, "error": str(e)}
        except Exception as e:
            print(f"[WINDOW] {name}: {type(e).__name__}: {e}")
            answer = {"ok": False, "error": "That didn't work. The log has the details."}
        self.later("reply", (number, json.dumps(answer, default=str)))


class PageWindow(QWidget):
    closed = Signal()

    def __init__(self, web, bridge, name, flags, transparent):
        super().__init__(None, flags)
        if transparent:
            self.setAttribute(Qt.WA_TranslucentBackground)
        self.view = QWebEngineView(self)
        self.page = web.page(self.view, name, transparent)
        self.channel = QWebChannel(self.page)
        self.channel.registerObject("bridge", bridge)
        self.page.setWebChannel(self.channel)

    def resizeEvent(self, _):
        self.view.setGeometry(self.rect())

    def closeEvent(self, event):
        self.closed.emit()
        event.accept()


class Panel(PageWindow):
    """The quick panel, standing next to the robot"""

    SIZE = QSize(396, 590)

    def __init__(self, web, bridge):
        super().__init__(web, bridge, "panel.html", FLOATING, True)
        self.setWindowTitle("JARVIS panel")
        self.resize(self.SIZE)
        self.hiding = QTimer(self, singleShot=True, interval=170, timeout=self._gone)
        self.up = False

    def open(self, robot):
        self.hiding.stop()
        self.up = True
        self.place(robot)
        self.page.setLifecycleState(QWebEnginePage.LifecycleState.Active)
        self.show()
        self.activateWindow()
        self.view.setFocus()
        self.page.runJavaScript("window.appear && appear(true)")

    def place(self, robot):
        box, screen = robot.geometry(), robot.screen().availableGeometry()
        self.resize(self.SIZE.width(), min(self.SIZE.height(), screen.height() - 16))
        left = box.center().x() > screen.center().x()
        x = box.left() - self.width() + 12 if left else box.right() - 12
        self.move(min(max(x, screen.left() + 4), screen.right() - self.width() - 4),
                  min(max(box.bottom() - self.height() + 8, screen.top() + 4), screen.bottom() - self.height() - 4))

    def shut(self):
        if self.up:
            self.up = False
            self.page.runJavaScript("window.appear && appear(false)")
            self.hiding.start()

    def _gone(self):
        self.hide()
        self.page.setLifecycleState(QWebEnginePage.LifecycleState.Frozen)


# ---------------------------------------------------------------------------------------------------- Windows helpers
def hide_from_capture(widgets, hide):
    """Leave these windows out of a screenshot"""
    for widget in widgets:
        if widget and widget.isVisible():
            user32.SetWindowDisplayAffinity(wintypes.HWND(int(widget.winId())), 0x11 if hide else 0)


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]


user32.GetForegroundWindow.restype = wintypes.HWND
user32.MonitorFromWindow.argtypes, user32.MonitorFromWindow.restype = [wintypes.HWND, wintypes.DWORD], wintypes.HMONITOR
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo)]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetClassNameW.argtypes = user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]


def _front():
    """(window in front, its class) or (None, "") for the desktop and taskbar"""
    front, name = user32.GetForegroundWindow(), ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(front, name, 64)
    return (None, "") if not front or name.value in ("Progman", "WorkerW", "Shell_TrayWnd", "XamlExplorerHostIslandWindow") else (front, name.value)


def front_window(screen):
    """Where the window you are using is, in Qt's units, or None"""
    front, box = _front()[0], wintypes.RECT()
    if not front or not user32.GetWindowRect(front, ctypes.byref(box)):
        return None
    corner, scale = screen.geometry().topLeft(), screen.devicePixelRatio()
    place = lambda x, y: QPoint(int(corner.x() + (x - corner.x()) / scale), int(corner.y() + (y - corner.y()) / scale))
    found = QRect(place(box.left, box.top), place(box.right, box.bottom))
    return found if screen.geometry().intersects(found) else None


def front_title():
    """Title of the window you are using. It stays on this PC: he only uses it to say something fitting."""
    front, text = _front()[0], ctypes.create_unicode_buffer(300)
    if front:
        user32.GetWindowTextW(front, text, 300)
    return text.value


def open_titles():
    """Titles of every open window. They stay on this PC (companion/habits.py)."""
    found, text = [], ctypes.create_unicode_buffer(300)

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        if user32.IsWindowVisible(wintypes.HWND(hwnd)) and user32.GetWindowTextW(hwnd, text, 300):
            found.append(text.value)
        return True
    user32.EnumWindows(each, 0)
    return found


class _LastInput(ctypes.Structure):
    _fields_ = [("size", wintypes.UINT), ("time", wintypes.DWORD)]


def idle_seconds():
    """Since you last touched the mouse or keyboard"""
    info = _LastInput(ctypes.sizeof(_LastInput))
    user32.GetLastInputInfo(ctypes.byref(info))
    return ((ctypes.windll.kernel32.GetTickCount() - info.time) & 0xFFFFFFFF) / 1000


def full_screen_app():
    """Is a game, presentation, video or full-screen app in front?"""
    state = ctypes.c_int()
    ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
    if state.value in (3, 4):                        # full-screen game, presentation mode
        return True
    front, _ = _front()
    if not front:
        return False
    rect, info = wintypes.RECT(), _MonitorInfo(size=ctypes.sizeof(_MonitorInfo))
    user32.GetWindowRect(front, ctypes.byref(rect))
    user32.GetMonitorInfoW(user32.MonitorFromWindow(front, 2), ctypes.byref(info))
    m = info.monitor
    return (rect.left, rect.top, rect.right, rect.bottom) == (m.left, m.top, m.right, m.bottom)
