"""The windows: the floating Jarvis face, speech bubbles above it, and the chat window.

Qt (PySide6) draws everything. All agent work happens on the brain's thread; its events
reach this thread through a Qt signal (Bridge), which is the safe way to touch widgets
from another thread.

Smoothness notes (Windows): see-through windows are expensive to resize and to blur, so
nothing here resizes a window in an animation or uses QGraphicsDropShadowEffect. The face
is a few arcs and two gradients per frame (look.orb_frame), cheap to draw.
"""
import os
import time

import yaml
from PySide6.QtCore import (QEasingCurve, QObject, QParallelAnimationGroup, QPoint, QPointF,
                            QPropertyAnimation, QRectF, Qt, QTimer, Signal)
from PySide6.QtGui import (QAction, QColor, QFont, QGuiApplication, QIcon, QPainter, QPalette, QPen, QPixmap,
                           QRadialGradient)
from PySide6.QtWidgets import (QApplication, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QLineEdit,
                               QMenu, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from agent import persona, startup
from agent.app import look
from agent.app.desktop import fullscreen_app_running
from agent.app.routine_window import TOOLTIP_STYLE, RoutineWindow

FLOATING = Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
FONT = "Segoe UI"
SUGGESTIONS = ["Who are you?", "What's the weather?", "Open android folder", "Play a song on YouTube"]


def round_pen(colour, width):
    pen = QPen(colour, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    return pen


def screen_rect(point=None):
    screen = QGuiApplication.screenAt(point) if point is not None else None
    geo = (screen or QGuiApplication.primaryScreen()).availableGeometry()
    return geo.x(), geo.y(), geo.width(), geo.height()


def light_theme(qt):
    """Fusion style with a light palette, so text is never white on white in dark mode."""
    qt.setStyle("Fusion")
    palette = QPalette()
    for role, colour in ((QPalette.ColorRole.Window, "#f7f7f8"), (QPalette.ColorRole.WindowText, "#1f2328"),
                         (QPalette.ColorRole.Base, "#ffffff"), (QPalette.ColorRole.AlternateBase, "#f0f1f3"),
                         (QPalette.ColorRole.Text, "#1f2328"), (QPalette.ColorRole.Button, "#ffffff"),
                         (QPalette.ColorRole.ButtonText, "#1f2328"), (QPalette.ColorRole.Highlight, "#4c8dff"),
                         (QPalette.ColorRole.HighlightedText, "#ffffff"), (QPalette.ColorRole.ToolTipBase, "#ffffff"),
                         (QPalette.ColorRole.ToolTipText, "#1f2328"), (QPalette.ColorRole.PlaceholderText, "#9aa0a6")):
        palette.setColor(role, QColor(colour))
    qt.setPalette(palette)


def app_icon(log=print):
    """QIcon from assets/jarvis.ico, drawing that file first if it's missing. None if it can't."""
    path = startup.icon_file()
    if not path.exists():
        try:
            from agent.app.icon import write_ico  # noqa: PLC0415
            write_ico(path)
        except Exception as e:     # Pillow missing, folder read-only…: a plain icon is OK
            log(f"(couldn't draw the app icon: {e})")
            return None
    return QIcon(str(path))


def soft_shadow(painter, rect, radius, depth=10):
    """A cheap drop shadow: a few faint rounded rectangles, no blur effect."""
    painter.setPen(Qt.PenStyle.NoPen)
    for i in range(depth, 0, -2):
        painter.setBrush(QColor(0, 0, 0, int(5 + (depth - i) * 1.2)))
        painter.drawRoundedRect(rect.adjusted(-i / 2, -i / 2 + 3, i / 2, i / 2 + 3), radius + i / 2, radius + i / 2)


class Bridge(QObject):
    """Carries the brain's events (from its thread) to the window thread."""
    event = Signal(str, object)

    def emit_event(self, name, **data):
        self.event.emit(name, data)


# ---------------------------------------------------------------- drawing the orb

def paint_orb(p, centre, frame, scale=1.0):
    """Draw one look.orb_frame() at `centre`: glow, dark glass, rings, orbiting lights, core."""
    def qcolour(rgb, alpha):
        c = QColor(*rgb)
        c.setAlphaF(max(0.0, min(1.0, alpha)))
        return c

    glow_r, rgb, glow_a = frame["glow"]
    glow = QRadialGradient(centre, glow_r * scale)
    glow.setColorAt(0.0, qcolour(rgb, glow_a))
    glow.setColorAt(0.55, qcolour(rgb, glow_a * 0.6))
    glow.setColorAt(1.0, qcolour(rgb, 0.0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(glow)
    p.drawEllipse(centre, glow_r * scale, glow_r * scale)
    p.setBrush(QColor(8, 16, 28, 235))                        # dark glass behind the rings
    p.drawEllipse(centre, 25 * scale, 25 * scale)

    p.setBrush(Qt.BrushStyle.NoBrush)
    for radius, width, start, span, colour, alpha in frame["arcs"]:
        p.setPen(round_pen(qcolour(colour, alpha), width * scale))
        r = radius * scale
        if span >= 360:
            p.drawEllipse(centre, r, r)
        else:
            p.drawArc(QRectF(centre.x() - r, centre.y() - r, 2 * r, 2 * r), int(start * 16) % (360 * 16), int(span * 16))
    p.setPen(Qt.PenStyle.NoPen)
    for x, y, r, colour, alpha in frame["dots"]:
        p.setBrush(qcolour(colour, alpha))
        p.drawEllipse(QPointF(centre.x() + x * scale, centre.y() + y * scale), r * scale, r * scale)

    core_r, rgb, bright = frame["core"]
    core = QRadialGradient(QPointF(centre.x() - core_r * 0.25 * scale, centre.y() - core_r * 0.3 * scale),
                           core_r * 1.2 * scale)
    white = tuple(int(c + (255 - c) * bright) for c in rgb)
    core.setColorAt(0.0, qcolour(white, 1.0))
    core.setColorAt(0.45, qcolour(rgb, 0.55 + 0.45 * bright))
    core.setColorAt(1.0, qcolour(tuple(int(c * 0.55) for c in rgb), 0.9))
    p.setBrush(core)
    p.drawEllipse(centre, core_r * scale, core_r * scale)


class OrbPictures:
    """Still pictures of the orb (for the chat header), one per state, made once."""

    def __init__(self, ratio=1.0, size=look.ICON):
        self.ratio, self.size, self.images = ratio, size, {}

    def get(self, state):
        image = self.images.get(state)
        if image is None:
            image = QPixmap(int(self.size * self.ratio), int(self.size * self.ratio))
            image.setDevicePixelRatio(self.ratio)
            image.fill(Qt.GlobalColor.transparent)
            p = QPainter(image)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            paint_orb(p, QPointF(self.size / 2, self.size / 2), look.orb_frame(state, 0.4))
            p.end()
            self.images[state] = image
        return image


# ---------------------------------------------------------------- the floating face

class FloatingIcon(QWidget):
    def __init__(self, app):
        super().__init__(None, FLOATING)
        self.app = app
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(look.ICON, look.ICON)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.state = "starting"
        self.born = time.monotonic()
        self.clicked_at = -10.0
        self.ripples = []
        self.pressed_at = None
        self.press_offset = QPoint()
        self.dragging = False
        self.hover = False
        self.pictures = OrbPictures(ratio=self.devicePixelRatioF() or 1.0)
        self.timer = QTimer(self, interval=40, timeout=self._tick)     # see look.frame_interval
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.start()

    def _tick(self):
        """Draw the next frame, at a rate that fits what's happening."""
        animating = time.monotonic() - self.clicked_at < 1.0 or bool(self.ripples) or self.dragging
        interval = look.frame_interval(self.state, self.hover, animating)
        if self.timer.interval() != interval:
            self.timer.setInterval(interval)
        self.update()

    def set_state(self, state):
        self.state = state
        self.setToolTip(f"{persona.name(self.app.settings)}: {look.state_words(state, self.app.brain.wake_phrase())}")

    def face_image(self, state=None):
        return self.pictures.get(state or self.state)

    # -- mouse: click opens the chat, drag moves, right-click shows the menu
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.pressed_at = event.globalPosition().toPoint()
            self.press_offset = self.pressed_at - self.pos()
            self.dragging = False

    def mouseMoveEvent(self, event):
        if self.pressed_at is None:
            return
        point = event.globalPosition().toPoint()
        if not self.dragging and (point - self.pressed_at).manhattanLength() > 5:
            self.dragging = True
        if self.dragging:
            self.move(point - self.press_offset)
            self.app.icon_moved()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or self.pressed_at is None:
            return
        self.pressed_at = None
        if self.dragging:
            self.dragging = False
            x, y = look.clamp_to_screen(self.x(), self.y(), screen_rect(self.geometry().center()))
            self.move(x, y)
            self.app.icon_moved(save=True)
        else:
            self.play_click()
            self.app.toggle_chat()

    def contextMenuEvent(self, event):
        self.app.show_menu(event.globalPos())

    def enterEvent(self, event):
        self.hover = True

    def leaveEvent(self, event):
        self.hover = False

    def pause(self, paused):
        """Stop drawing entirely (e.g. while a full-screen video plays)."""
        if paused:
            self.timer.stop()
        elif not self.timer.isActive():
            self.timer.start()

    def play_click(self):
        now = time.monotonic()
        self.clicked_at = now
        self.ripples = [r for r in self.ripples if now - r < 1] + [now, now + 0.12]

    # -- drawing: the orb from look.orb_frame, squished after a click, plus click ripples
    def paintEvent(self, event):
        now = time.monotonic()
        t = now - self.born
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(look.ICON / 2, look.ICON / 2)
        colour = QColor(look.STATE_COLOURS.get(self.state, "#7f9cb8"))

        self.ripples = [start for start in self.ripples if now - start < 1]
        for start in self.ripples:                         # the shockwave after a click
            r = look.ripple(now - start)
            if r:
                radius, alpha = r
                ring = QColor(colour)
                ring.setAlphaF(0.6 * alpha)
                p.setPen(QPen(ring, 2.5))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(c, radius + 6, radius + 6)

        sx, sy = look.squish(now - self.clicked_at)
        press = 0.94 if self.pressed_at and not self.dragging else 1.0
        p.save()
        p.translate(c)
        p.scale(sx * press, sy * press)
        paint_orb(p, QPointF(0, 0), look.orb_frame(self.state, t, hover=self.hover and not self.dragging))
        p.restore()

        if self.state == "asleep":                          # z z z
            p.setPen(QColor("#9aa0a6"))
            for i, size in enumerate((8, 10, 12)):
                p.setFont(QFont(FONT, size, QFont.Weight.Bold))
                y = (t * 0.6 + i * 0.33) % 1
                p.drawText(QPointF(c.x() + 24 + i * 6, c.y() - 20 - y * 14), "z")
        p.end()


# ---------------------------------------------------------------- speech bubbles above the face

class Bubbles(QWidget):
    """Up to three short bubbles stacked above the icon; they fade in, then away."""

    def __init__(self, app):
        super().__init__(None, FLOATING | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.app = app
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(6, 6, 6, 14)
        self.layout_.setSpacing(6)
        self.hide_timer = QTimer(self, singleShot=True, timeout=self.fade_out)
        self.thinking_label = None
        self.thinking_tick = 0
        self.thinking_timer = QTimer(self, timeout=self._tick_thinking)

    def add(self, text, mine, kind=None):
        self.stop_thinking(refit=False)            # a new line replaces "Thinking…"
        while self.layout_.count() >= 3:
            self.layout_.takeAt(0).widget().deleteLater()
        kind = kind or ("mine" if mine else "reply")
        label = QLabel(text if len(text) < 400 else text[:400] + "…")
        label.setWordWrap(True)
        label.setFont(QFont(FONT, look.BUBBLE_FONT))
        longest = "Thinking..." if kind == "thinking" else max(label.text().splitlines() or [""], key=len)
        natural = label.fontMetrics().horizontalAdvance(longest) + 38
        label.setFixedWidth(min(look.BUBBLE_MAX_W, natural))   # a fixed width, or Qt squeezes wrapped text
        label.setStyleSheet(look.bubble_css(kind))
        self.layout_.addWidget(label, alignment=Qt.AlignmentFlag.AlignRight if mine else Qt.AlignmentFlag.AlignLeft)
        self.fit()
        self.reposition()
        if not self.isVisible():
            self.setWindowOpacity(0.0)
            self.show()
        self._animate(self.windowOpacity(), 1.0, slide=True)
        if kind == "thinking":
            self.hide_timer.stop()                 # stays until the answer (or 60 s, in case none comes)
            self.hide_timer.start(60_000)
        else:
            self.hide_timer.start(int(look.bubble_seconds(text) * 1000))
        return label

    def thinking(self):
        """A "Thinking…" bubble with moving dots, until the reply replaces it. It waits 0.6 s
        first, so quick answers (opening an app) don't flash it."""
        self.want_thinking = True
        QTimer.singleShot(600, self._show_thinking)

    def _show_thinking(self):
        if not getattr(self, "want_thinking", False) or self.thinking_label is not None:
            return
        self.thinking_tick = 0
        self.thinking_label = self.add(look.thinking_text(0), mine=False, kind="thinking")
        self.thinking_timer.start(400)

    def _tick_thinking(self):
        if self.thinking_label is None:
            self.thinking_timer.stop()
            return
        self.thinking_tick += 1
        self.thinking_label.setText(look.thinking_text(self.thinking_tick))

    def stop_thinking(self, refit=True):
        self.want_thinking = False
        self.thinking_timer.stop()
        label, self.thinking_label = self.thinking_label, None
        if label is None:
            return
        for i in range(self.layout_.count()):
            if self.layout_.itemAt(i).widget() is label:
                self.layout_.takeAt(i)
                label.deleteLater()
                break
        if refit:
            if self.layout_.count() == 0:
                self.hide()
            else:
                self.fit()
                self.reposition()

    def fit(self):
        """Size the window to the wrapped text. (adjustSize() under-measures word-wrapped
        labels, and the text then spills down over the face.)"""
        labels = [self.layout_.itemAt(i).widget() for i in range(self.layout_.count())]
        width = max([label.width() for label in labels] + [60]) + 12
        height = sum(label.heightForWidth(label.width()) for label in labels)
        height += 6 + 14 + 6 * max(0, len(labels) - 1)          # margins and spacing
        self.setFixedSize(width, height)

    def reposition(self):
        icon = self.app.icon
        x, y = look.place_bubbles(icon.x(), icon.y(), self.width(), self.height(),
                                  screen_rect(icon.geometry().center()))
        self.move(x, y)

    def _animate(self, start, end, slide=False, done=None):
        self.anim = QParallelAnimationGroup(self)
        fade = QPropertyAnimation(self, b"windowOpacity", self)
        fade.setDuration(200)
        fade.setStartValue(start)
        fade.setEndValue(end)
        self.anim.addAnimation(fade)
        if slide:
            move = QPropertyAnimation(self, b"pos", self)
            move.setDuration(260)
            move.setStartValue(self.pos() + QPoint(0, 10))
            move.setEndValue(self.pos())
            move.setEasingCurve(QEasingCurve.Type.OutCubic)
            self.anim.addAnimation(move)
        if done:
            self.anim.finished.connect(done)
        self.anim.start()

    def fade_out(self):
        self._animate(self.windowOpacity(), 0.0, done=self.clear)

    def clear(self):
        self.hide()
        self.want_thinking = False
        self.thinking_timer.stop()
        self.thinking_label = None
        while self.layout_.count():
            self.layout_.takeAt(0).widget().deleteLater()

    def mousePressEvent(self, event):
        self.clear()
        self.app.open_chat()


# ---------------------------------------------------------------- the chat window

CHAT_STYLE = """
#title { font: 600 11pt "Segoe UI"; color: #1f2328; }
#status { font: 9pt "Segoe UI"; color: #6b7280; }
#close { border: none; font: 12pt "Segoe UI"; color: #6b7280; background: transparent; padding: 2px 8px;
         border-radius: 8px; }
#close:hover { color: #1f2328; background: #eceef1; }
QScrollArea { border: none; background: transparent; }
#messages { background: transparent; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 4px 0 4px 0; }
QScrollBar::handle:vertical { background: #c9cdd3; border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #9aa0a6; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; background: none; border: none; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }
QLineEdit { border: 1px solid #d0d4da; border-radius: 16px; padding: 0 14px; min-height: 34px; font: 10pt "Segoe UI";
            color: #1f2328; background: white; selection-background-color: #4c8dff; selection-color: white; }
QLineEdit:focus { border-color: #4c8dff; }
#send { border: none; border-radius: 16px; background: #4c8dff; color: white; font: 600 10pt "Segoe UI";
        padding: 0 16px; min-height: 36px; max-height: 36px; }
#send:hover { background: #3b7bf0; }
QPushButton[class="choice"] { border: 1px solid #d5def0; border-radius: 12px; background: #f7f9ff; color: #1f4fbf;
                              padding: 7px 12px; font: 10pt "Segoe UI"; text-align: left; }
QPushButton[class="choice"]:hover { background: #e9f0ff; border-color: #9fbaf5; }
QPushButton[class="choice"]:disabled { color: #9aa0a6; border-color: #e3e6ea; background: #fafafa; }
QPushButton[class="cancel"] { border: none; background: transparent; color: #8a9099; font: 9pt "Segoe UI";
                              padding: 4px 8px; text-align: left; }
QPushButton[class="cancel"]:hover { color: #d0453f; }
QPushButton[class="chip"] { border: 1px solid #dfe3e8; border-radius: 14px; background: white; color: #374151;
                            padding: 6px 12px; font: 9pt "Segoe UI"; }
QPushButton[class="chip"]:hover { border-color: #4c8dff; color: #1f4fbf; }
"""


class ChatWindow(QWidget):
    RADIUS = 16
    MARGIN = 14         # room around the panel for the painted shadow

    def __init__(self, app):
        # a normal window, not a "tool" window: Windows reliably gives it the keyboard
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle(persona.name(app.settings))
        self.app = app
        self.last_small = None
        self.pending_ask = None      # a question waiting for a typed answer
        self.cards = {}              # question id -> its buttons (to lock them once answered)
        self.voice_card = None       # buttons of the spoken question on screen
        self.thinking_row = None
        self.drag_from = None
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(look.CHAT_W + 2 * self.MARGIN, look.CHAT_H + 2 * self.MARGIN)
        self.setStyleSheet(CHAT_STYLE)

        box = QVBoxLayout(self)
        box.setContentsMargins(self.MARGIN + 14, self.MARGIN + 10, self.MARGIN + 14, self.MARGIN + 14)
        box.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(10)
        self.avatar = QLabel()
        self.avatar.setFixedSize(34, 34)
        top.addWidget(self.avatar)
        names = QVBoxLayout()
        names.setSpacing(0)
        self.title = QLabel(persona.name(app.settings), objectName="title")
        status_row = QHBoxLayout()
        status_row.setSpacing(6)
        self.dot = QLabel()
        self.dot.setFixedSize(8, 8)
        self.status = QLabel("", objectName="status")
        status_row.addWidget(self.dot)
        status_row.addWidget(self.status)
        status_row.addStretch()
        names.addWidget(self.title)
        names.addLayout(status_row)
        top.addLayout(names, 1)
        close = QPushButton("✕", objectName="close", clicked=self.app.close_chat)
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.setToolTip("Close (Esc)")
        top.addWidget(close)
        box.addLayout(top)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget(objectName="messages")
        self.messages = QVBoxLayout(inner)
        self.messages.setContentsMargins(0, 4, 6, 4)
        self.messages.setSpacing(8)
        self.messages.addStretch()
        self.scroll.setWidget(inner)
        box.addWidget(self.scroll, 1)
        self.scroll.verticalScrollBar().rangeChanged.connect(
            lambda _min, high: self.scroll.verticalScrollBar().setValue(high))
        self._add_suggestions()

        row = QHBoxLayout()
        self.input = QLineEdit(placeholderText=f"Type to {persona.name(app.settings)}…")
        self.input.returnPressed.connect(self.send)
        send = QPushButton("Send", objectName="send", clicked=self.send)
        send.setCursor(Qt.CursorShape.PointingHandCursor)
        row.addWidget(self.input, 1)
        row.addWidget(send)
        box.addLayout(row)

        self.dots_timer = QTimer(self, interval=350, timeout=self._tick_dots)
        self.dots = 0

    # -- the panel, with a painted shadow (cheap) instead of a blur effect (slow)
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        panel = QRectF(self.MARGIN, self.MARGIN, look.CHAT_W, look.CHAT_H)
        soft_shadow(p, panel, self.RADIUS)
        p.setPen(QPen(QColor("#e3e6ea"), 1))
        p.setBrush(QColor("#f7f7f8"))
        p.drawRoundedRect(panel, self.RADIUS, self.RADIUS)
        p.end()

    def set_status(self, state, words):
        colour = look.STATE_COLOURS.get(state, "#9aa0a6")
        self.dot.setStyleSheet(f"QLabel {{ background: {colour}; border-radius: 4px; }}")
        self.status.setText(words)
        face = self.app.icon.face_image(state)
        self.avatar.setPixmap(face.scaled(int(34 * face.devicePixelRatio()), int(34 * face.devicePixelRatio()),
                                          Qt.AspectRatioMode.KeepAspectRatio,
                                          Qt.TransformationMode.SmoothTransformation))
        if state == "thinking":
            self.show_thinking()
        elif state in {"listening", "hearing", "asleep", "text-only", "error"}:
            self.hide_thinking()

    # -- moving the window by its header
    def mousePressEvent(self, event):
        self.take_keyboard()
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() < 70:
            self.drag_from = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event):
        if self.drag_from is not None:
            self.move(event.globalPosition().toPoint() - self.drag_from)

    def mouseReleaseEvent(self, event):
        self.drag_from = None

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.app.close_chat()

    # -- messages
    def _add(self, widget, side):
        """One row: the widget pushed left, right or centred by stretch (word-wrapped labels
        added with an alignment flag get squeezed to a sliver, so no flags here)."""
        if widget is not getattr(self, "dots_label", None):
            self.hide_thinking()
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        if side in ("right", "centre"):
            row.addStretch(1)
        row.addWidget(widget)
        if side in ("left", "centre"):
            row.addStretch(1)
        self.messages.addLayout(row)
        self.last_small = None
        return row

    def _label(self, text, max_width, padding, style, size=10):
        label = QLabel(text)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        label.setFont(QFont(FONT, size))           # set before measuring, so the width is right
        label.setStyleSheet(style)
        natural = label.fontMetrics().horizontalAdvance(max(text.splitlines() or [""], key=len)) + padding
        label.setFixedWidth(min(max_width, natural))       # short text: its own width; long: wraps
        return label

    def add_message(self, text, mine):
        if mine:                          # the suggestions go once you've said something
            self._remove_suggestions()
        label = self._label(text, int(look.CHAT_W * 0.78), 34,
                            "QLabel { background: %s; color: %s; border: 1px solid %s; border-radius: 14px; "
                            "padding: 8px 12px; }"
                            % (("#4c8dff", "white", "#3f7ef0") if mine else ("white", "#1f2328", "#e6e8ec")))
        self._add(label, "right" if mine else "left")
        self._fade_in(label)

    def add_small(self, text, centre=False, ok=True):
        if text == self.last_small:       # don't repeat the same note line after line
            return
        colour = "#6b7280" if ok else "#c2413b"
        label = self._label(text, int(look.CHAT_W * 0.9), 8, f"QLabel {{ color: {colour}; }}", size=9)
        self._add(label, "centre" if centre else "left")
        self.last_small = text

    # -- "Jarvis is thinking…"
    def show_thinking(self):
        if self.thinking_row is not None:
            return
        self.dots_label = self._label("•  ∙  ∙", 80, 34, "QLabel { background: white; color: #8a9099; "
                                      "border: 1px solid #e6e8ec; border-radius: 14px; padding: 8px 12px; }")
        self.thinking_row = self._add(self.dots_label, "left")
        self.dots_timer.start()

    def _tick_dots(self):
        self.dots = (self.dots + 1) % 3
        self.dots_label.setText("  ".join("•" if i == self.dots else "∙" for i in range(3)))

    def hide_thinking(self):
        if self.thinking_row is None:
            return
        self.dots_timer.stop()
        self._remove_row(self.thinking_row)
        self.thinking_row = None

    def _remove_row(self, row):
        while row.count():
            item = row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.messages.removeItem(row)
        row.deleteLater()

    # -- suggestions when the chat is empty
    def _add_suggestions(self):
        self.suggestions = QWidget()
        col = QVBoxLayout(self.suggestions)
        col.setContentsMargins(0, 0, 0, 0)
        hint = QLabel("Try saying or typing:")
        hint.setStyleSheet("QLabel { color: #8a9099; font: 9pt 'Segoe UI'; }")
        col.addWidget(hint)
        for text in SUGGESTIONS:
            chip = QPushButton(text)
            chip.setProperty("class", "chip")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _=False, t=text: self.send(t))
            col.addWidget(chip, alignment=Qt.AlignmentFlag.AlignLeft)
        self.messages.addWidget(self.suggestions)

    def _remove_suggestions(self):
        if self.suggestions is not None:
            self.suggestions.deleteLater()
            self.messages.removeWidget(self.suggestions)
            self.suggestions = None

    # -- questions: buttons to click (typed and spoken questions alike) and always a way out
    def add_question(self, qid, kind, text, options, voice=False):
        """A card with the answers as buttons. For a spoken question (qid None), a click
        answers it as if you'd said it; for a typed question it answers the card directly."""
        self.lock_voice_card()
        card = QFrame()
        card.setStyleSheet("QFrame#card { background: white; border: 1px solid #e6e8ec; border-radius: 14px; }")
        card.setObjectName("card")
        card.setMaximumWidth(int(look.CHAT_W * 0.88))
        col = QVBoxLayout(card)
        col.setContentsMargins(12, 10, 12, 8)
        col.setSpacing(6)
        if not voice:                         # a spoken question is already in the chat as his words
            label = QLabel(text)
            label.setWordWrap(True)
            label.setStyleSheet("QLabel { font: 10pt 'Segoe UI'; color: #1f2328; }")
            col.addWidget(label)
        buttons = []

        def answer(value, spoken_value, chosen):
            for b in buttons:
                b.setEnabled(False)
            if chosen is not None:
                chosen.setText("✓ " + chosen.text())
            if qid is None:                   # spoken question: answer it like typing it
                self.app.brain.send_text(spoken_value)
            else:
                self.app.brain.answer(qid, value)

        def button(caption, value, spoken_value, css="choice", into=col):
            b = QPushButton(caption)
            b.setProperty("class", css)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False: answer(value, spoken_value, b if css == "choice" else None))
            buttons.append(b)
            into.addWidget(b)
            return b

        if kind == "confirm":
            row = QHBoxLayout()
            button("Yes", True, "yes", into=row)
            button("No", False, "no", into=row)
            col.addLayout(row)
        elif kind == "choose":
            for index, option in enumerate(options):
                button(f"{index + 1}. {option}", index, str(index + 1))
        else:   # ask: the next thing typed is the answer
            hint = QLabel("Type your answer below, or paste a link.")
            hint.setWordWrap(True)
            hint.setStyleSheet("QLabel { color: #6b7280; font: 9pt 'Segoe UI'; }")
            col.addWidget(hint)
            if qid is not None:
                self.pending_ask = qid
            self.input.setPlaceholderText("Your answer…")
            self.take_keyboard()
        button("Cancel this", "__cancel__", "cancel", css="cancel")
        self._add(card, "left")
        self._fade_in(card)
        if qid is None:
            self.voice_card = buttons
        else:
            self.cards[qid] = buttons

    def lock(self, qid):
        for b in self.cards.pop(qid, []):
            b.setEnabled(False)

    def lock_voice_card(self):
        for b in self.voice_card or []:
            b.setEnabled(False)
        self.voice_card = None

    def _fade_in(self, widget):
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", widget)
        anim.setDuration(160)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.finished.connect(lambda: widget.setGraphicsEffect(None))
        anim.start()

    def send(self, text=None):
        text = (text if isinstance(text, str) else self.input.text()).strip()
        self.input.clear()
        self.input.setPlaceholderText(f"Type to {persona.name(self.app.settings)}…")
        if self.pending_ask is not None:
            qid, self.pending_ask = self.pending_ask, None
            if text:
                self.add_message(text, mine=True)
            self.lock(qid)
            self.app.brain.answer(qid, text)
            return
        if text:
            self.add_message(text, mine=True)      # shows at once, even while Jarvis is busy
            self.lock_voice_card()
            self.app.brain.send_text(text)

    # -- opening and closing: fade and a short slide (moving is cheap; resizing is not)
    def open_at(self, target):
        self.setWindowOpacity(0.0)
        self.move(target + QPoint(0, 18))
        self.show()
        self._animate(target + QPoint(0, 18), target, 0.0, 1.0, QEasingCurve.Type.OutCubic)
        QTimer.singleShot(60, self.take_keyboard)
        QTimer.singleShot(300, self.take_keyboard)

    def close_down(self):
        self._animate(self.pos(), self.pos() + QPoint(0, 14), self.windowOpacity(), 0.0,
                      QEasingCurve.Type.InCubic, done=self.hide)

    def _animate(self, start, end, fade_from, fade_to, curve, done=None):
        self.anim = QParallelAnimationGroup(self)
        for prop, a, b, ms in ((b"pos", start, end, 200), (b"windowOpacity", fade_from, fade_to, 180)):
            anim = QPropertyAnimation(self, prop, self)
            anim.setDuration(ms)
            anim.setStartValue(a)
            anim.setEndValue(b)
            anim.setEasingCurve(curve)
            self.anim.addAnimation(anim)
        if done:
            self.anim.finished.connect(done)
        self.anim.start()

    def take_keyboard(self):
        self.raise_()
        self.activateWindow()
        self.input.setFocus(Qt.FocusReason.ActiveWindowFocusReason)


# ---------------------------------------------------------------- the app

class JarvisApp:
    def __init__(self, settings, brain_factory, state_file, log):
        self.qt = QApplication.instance() or QApplication([])
        self.qt.setQuitOnLastWindowClosed(False)
        light_theme(self.qt)       # Jarvis's own colours, even when Windows is in dark mode
        self.qt.setStyleSheet(TOOLTIP_STYLE)          # dark rounded tooltips everywhere, not the grey boxes
        self.app_icon = app_icon(log)
        if self.app_icon is not None:
            self.qt.setWindowIcon(self.app_icon)      # the taskbar and title bars (routine window)
        self.settings = settings
        self.state_file = state_file
        self.log = log
        self.bridge = Bridge()
        self.bridge.event.connect(self.on_event)
        self.brain = brain_factory(self.bridge.emit_event)

        self.icon = FloatingIcon(self)
        self.bubbles = Bubbles(self)
        self.chat = ChatWindow(self)
        self.routine_window = None     # made the first time it's needed
        x, y = self._saved_position()
        self.icon.move(x, y)
        self.hidden_for_fullscreen = False
        self.fullscreen_check = QTimer(interval=1500, timeout=self.keep_out_of_the_way)
        self.fullscreen_check.start()
        self.icon.set_state("starting")
        self.chat.set_status("starting", look.state_words("starting", self.brain.wake_phrase()))
        self.icon.show()

    # -- remembering where the icon was
    def _saved_position(self):
        try:
            saved = yaml.safe_load(self.state_file.read_text(encoding="utf-8")) or {}
            x, y = saved["icon"]["x"], saved["icon"]["y"]
            return look.clamp_to_screen(x, y, screen_rect(QPoint(x + 40, y + 40)))
        except Exception:
            return look.default_icon_position(screen_rect())

    def icon_moved(self, save=False):
        if self.bubbles.isVisible():
            self.bubbles.reposition()
        if save:
            try:
                self.state_file.write_text(yaml.safe_dump({"icon": {"x": self.icon.x(), "y": self.icon.y()}}),
                                           encoding="utf-8")
            except OSError:
                pass    # where the icon was isn't saved this time; it starts in the corner next time

    # -- full-screen videos and games: hide, and draw nothing, until they're done
    def keep_out_of_the_way(self, busy=None):
        busy = fullscreen_app_running() if busy is None else busy
        if busy and not self.hidden_for_fullscreen and not self.chat.isVisible():
            self.hidden_for_fullscreen = True
            self.icon.pause(True)
            self.icon.hide()
            self.bubbles.clear()
            self.log("(hidden: something is full screen)")
        elif not busy and self.hidden_for_fullscreen:
            self.hidden_for_fullscreen = False
            self.icon.show()
            self.icon.pause(False)

    # -- chat window
    def open_chat(self):
        if self.chat.isVisible():
            self.chat.take_keyboard()
            return
        self.bubbles.clear()
        x, y = look.place_chat(self.icon.x(), self.icon.y(), screen_rect(self.icon.geometry().center()))
        m = ChatWindow.MARGIN
        self.chat.open_at(QPoint(x - m, y - m))

    # -- routines window
    def routines(self, name=""):
        if self.routine_window is None:
            self.routine_window = RoutineWindow(self)
        self.routine_window.open_on(name)

    def close_chat(self):
        if self.chat.isVisible():
            self.chat.close_down()

    def toggle_chat(self):
        self.close_chat() if self.chat.isVisible() else self.open_chat()

    # -- right-click menu: dark and rounded, like the orb
    MENU_STYLE = """
    QMenu { background: #0e1621; border: 1px solid #22364d; border-radius: 12px; padding: 6px;
            font: 10pt "Segoe UI"; color: #e3ebf3; }
    QMenu::item { padding: 8px 22px 8px 10px; border-radius: 8px; margin: 1px 0; }
    QMenu::item:selected { background: #15324a; color: #ffffff; }
    QMenu::item:disabled { color: #8fb0c9; background: transparent; }
    QMenu::separator { height: 1px; background: #22364d; margin: 5px 8px; }
    QMenu::icon { padding-left: 6px; }
    QMenu::indicator { width: 0; height: 0; }
    """

    def _dot(self, colour, size=10):
        image = QPixmap(size, size)
        image.fill(Qt.GlobalColor.transparent)
        p = QPainter(image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(colour))
        p.drawEllipse(1, 1, size - 2, size - 2)
        p.end()
        return QIcon(image)

    def show_menu(self, point):
        menu = QMenu()
        menu.setWindowFlags(menu.windowFlags() | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.NoDropShadowWindowHint)
        menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)     # lets the corners be round
        menu.setStyleSheet(self.MENU_STYLE)
        name = persona.name(self.settings)
        state = self.icon.state
        status = QAction(self._dot(look.STATE_COLOURS.get(state, "#7f9cb8")),
                         f"{name} · {look.state_words(state, self.brain.wake_phrase())}", menu, enabled=False)
        menu.addAction(status)
        menu.addSeparator()
        menu.addAction("💬   Open chat", self.open_chat)
        menu.addAction("🧩   Routines", self.routines)
        if state not in {"asleep", "text-only", "starting", "waiting", "error"}:
            menu.addAction("🎤   Test microphone", self.test_microphone)
        if state == "asleep":
            menu.addAction("☀️   Wake (microphone on)", self.brain.wake)
        elif state != "text-only":
            menu.addAction("🌙   Sleep (microphone off)", self.brain.sleep)
        on = startup.shortcut_path().exists()
        at_login = QAction(("✅   " if on else "⬜   ") + "Start when I sign in", menu)
        at_login.triggered.connect(lambda: self.toggle_startup(not on))
        menu.addAction(at_login)
        menu.addAction("📄   Show log", lambda: os.startfile(self.log.path))  # noqa: S606
        menu.addSeparator()
        menu.addAction(f"⏻   Quit {name}", self.quit)
        menu.exec(point)

    def test_microphone(self):
        self.open_chat()
        self.brain.test_microphone()

    def toggle_startup(self, on):
        ok, message = startup.install() if on else startup.remove()
        self.chat.add_small(message, centre=True)
        if not self.chat.isVisible():
            self.bubbles.add(message, mine=False)

    # -- events from the brain
    def on_event(self, name, data):
        chat_open = self.chat.isVisible()
        if name == "state":
            self.icon.set_state(data["value"])
            self.chat.set_status(data["value"], look.state_words(data["value"], self.brain.wake_phrase()))
            if data["value"] == "hearing" and not chat_open and not self.hidden_for_fullscreen:
                self.bubbles.add("Listening…", mine=False)
            elif data["value"] == "thinking" and not chat_open and not self.hidden_for_fullscreen:
                self.bubbles.thinking()
            elif data["value"] != "thinking":
                self.bubbles.stop_thinking()
        elif name == "heard":
            if data.get("source") == "chat":       # already shown when you pressed Enter
                return
            self.chat.lock_voice_card()
            self.chat.add_message(data["text"], mine=True)
            if not chat_open and not self.hidden_for_fullscreen:
                self.bubbles.add(data["text"], mine=True)
        elif name == "reply":
            self.chat.add_message(data["text"], mine=False)
            if not chat_open and not self.hidden_for_fullscreen:
                self.bubbles.add(data["text"], mine=False)
        elif name == "action":
            self.chat.add_small(data["text"], ok=data.get("ok", True))
        elif name == "notice":
            self.chat.add_small(data["text"], centre=True)
            if not chat_open and not self.hidden_for_fullscreen:
                self.bubbles.add(data["text"], mine=False)
        elif name == "question":
            voice = data.get("voice", False)
            self.chat.add_question(data["id"], data["kind"], data["text"], data["options"], voice=voice)
            if not voice:
                self.open_chat()       # typed questions need the window; spoken ones can be answered aloud
        elif name == "answered":
            self.chat.lock(data["id"])
        elif name == "routine":
            show_on_run = (self.settings.get("agent") or {}).get("routine_window_on_run", True)
            if data.get("event") == "open":
                self.routines(data.get("name", ""))
            elif self.routine_window is not None or (data.get("event") == "start" and show_on_run):
                if self.routine_window is None:
                    self.routine_window = RoutineWindow(self)
                self.routine_window.on_routine(data)
        elif name == "quit":
            QTimer.singleShot(300, self.quit)

    def quit(self):
        self.brain.quit()
        self.icon.hide()
        self.bubbles.hide()
        self.chat.hide()
        self.qt.quit()

    def watch_microphones(self):
        """Tell the brain when a microphone is plugged in or removed (a Bluetooth headset, 24 Dec):
        it opened the default one at start and would keep listening there. Windows' own list is
        checked every 2 s (agent/voice/devices.py); Qt Multimedia only if that list can't be read."""
        from agent.voice import devices  # noqa: PLC0415
        default, names = devices.microphones()
        if names is not None:
            self.log("Microphones: " + "; ".join(names) + f" (default: {default})")
            self.brain.mic_changed(default, names, initial=True)
            self._mics = (default, names)

            def check():
                try:
                    now = devices.microphones()
                except Exception:
                    return
                if now[1] is not None and now != self._mics:
                    self._mics = now
                    self.log("Microphones changed: " + "; ".join(now[1]) + f" (default: {now[0]})")
                    self.brain.mic_changed(*now)
            self.mic_timer = QTimer(self.qt)
            self.mic_timer.timeout.connect(check)
            self.mic_timer.start(2000)
            return
        try:
            from PySide6.QtMultimedia import QMediaDevices  # noqa: PLC0415
        except Exception as e:                   # no Qt Multimedia: microphones aren't followed
            self.log(f"   (microphone changes not followed: {e})")
            return
        self.media_devices = QMediaDevices(self.qt)

        def now():
            try:
                return (QMediaDevices.defaultAudioInput().description(),
                        [d.description() for d in QMediaDevices.audioInputs()])
            except Exception:
                return "", None

        def changed():
            name, inputs = now()
            self.brain.mic_changed(name, inputs)
        name, inputs = now()
        self.brain.mic_changed(name, inputs, initial=True)     # what's there at start: not "new"
        self.media_devices.audioInputsChanged.connect(changed)

    def run(self):
        self.brain.start()
        self.watch_microphones()
        return self.qt.exec()
