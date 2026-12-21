"""The windows: the floating Shiro face, speech bubbles above it, and the chat window.

Qt (PySide6) draws everything. All agent work happens on the brain's thread; its events
reach this thread through a Qt signal (Bridge), which is the safe way to touch widgets
from another thread.
"""
import os
import time

import yaml
from PySide6.QtCore import (QEasingCurve, QObject, QParallelAnimationGroup, QPoint, QPointF,
                            QPropertyAnimation, QRect, QRectF, Qt, QTimer, Signal)
from PySide6.QtGui import QAction, QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import (QApplication, QFrame, QGraphicsDropShadowEffect, QGraphicsOpacityEffect,
                               QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from agent import persona, startup
from agent.app import look

FLOATING = Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
FONT = "Segoe UI"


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


class Bridge(QObject):
    """Carries the brain's events (from its thread) to the window thread."""
    event = Signal(str, object)

    def emit_event(self, name, **data):
        self.event.emit(name, data)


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
        self.timer = QTimer(self, interval=33, timeout=self.update)   # ~30 frames a second
        self.timer.start()

    def set_state(self, state):
        self.state = state
        self.setToolTip(f"{persona.name(self.app.settings)}: {look.state_words(state, self.app.brain.wake_phrase())}")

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

    def play_click(self):
        now = time.monotonic()
        self.clicked_at = now
        self.ripples = [r for r in self.ripples if now - r < 1] + [now, now + 0.12]

    # -- drawing
    def paintEvent(self, event):
        now = time.monotonic()
        t = now - self.born
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(look.ICON / 2, look.ICON / 2 + 4)
        colour = QColor(look.STATE_COLOURS.get(self.state, "#9aa0a6"))

        # ripples from clicks
        for start in self.ripples:
            r = look.ripple(now - start)
            if r:
                radius, alpha = r
                ring = QColor(colour)
                ring.setAlphaF(0.55 * alpha)
                p.setPen(QPen(ring, 3))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(c, radius, radius)

        # the state ring
        p.setBrush(Qt.BrushStyle.NoBrush)
        if self.state == "thinking":                       # a spinning arc
            pen = QPen(colour, 4)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            rect = QRectF(c.x() - 37, c.y() - 37, 74, 74)
            p.drawArc(rect, int(-t * 360 * 16) % (360 * 16), 110 * 16)
            p.drawArc(rect, int(-t * 360 * 16 + 180 * 16) % (360 * 16), 110 * 16)
        else:
            if self.state == "listening":
                glow = look.breathe(t)
            elif self.state in {"speaking", "hearing"}:
                glow = look.breathe(t, period=0.45)
            elif self.state in {"waiting", "starting"}:
                glow = look.breathe(t, period=1.2)
            else:
                glow = 0.35
            halo = QColor(colour)
            halo.setAlphaF(0.18 + 0.25 * glow)
            p.setPen(QPen(halo, 6 + 5 * glow))
            p.drawEllipse(c, 36, 36)
            p.setPen(QPen(colour, 3))
            p.drawEllipse(c, 36, 36)

        # the face, squished after a click, a little bigger on hover
        sx, sy = look.squish(now - self.clicked_at)
        grow = 1.05 if self.hover and not self.dragging else (0.94 if self.pressed_at else 1.0)
        p.save()
        p.translate(c)
        p.scale(sx * grow, sy * grow)
        self._draw_face(p, t)
        p.restore()

        if self.state == "asleep":                          # z z z
            p.setPen(QColor("#9aa0a6"))
            for i, size in enumerate((9, 11, 13)):
                p.setFont(QFont(FONT, size, QFont.Weight.Bold))
                y = (t * 0.6 + i * 0.33) % 1
                p.drawText(QPointF(c.x() + 22 + i * 6, c.y() - 22 - y * 14), "z")
        p.end()

    def _draw_face(self, p, t):
        r = look.FACE
        fur, ear, dark = QColor("#fbfaf7"), QColor("#efe7dc"), QColor("#2b2b2b")
        p.setPen(Qt.PenStyle.NoPen)
        # shadow
        p.setBrush(QColor(0, 0, 0, 40))
        p.drawEllipse(QPointF(0, 3), r, r)
        # ears
        for side in (-1, 1):
            ear_path = QPainterPath()
            ear_path.moveTo(side * r * 0.95, -r * 0.15)
            ear_path.quadTo(side * r * 1.15, -r * 1.25, side * r * 0.35, -r * 0.92)
            ear_path.closeSubpath()
            p.setBrush(ear)
            p.drawPath(ear_path)
        # head
        p.setBrush(fur)
        p.drawEllipse(QPointF(0, 0), r, r)
        # eyes
        p.setBrush(dark)
        asleep = self.state == "asleep"
        look_up = -3 if self.state == "thinking" else 0
        open_ = 0.0 if asleep else look.blink(t + 1.3)
        for side in (-1, 1):
            eye = QPointF(side * r * 0.36, -r * 0.12 + look_up)
            if open_ < 0.2:
                p.setPen(round_pen(dark, 2.2))
                p.drawArc(QRectF(eye.x() - 4.5, eye.y() - 3, 9, 6), 200 * 16, 140 * 16)
                p.setPen(Qt.PenStyle.NoPen)
            else:
                p.drawEllipse(eye, 3.6, 4.4 * open_)
                p.setBrush(QColor("#ffffff"))
                p.drawEllipse(QPointF(eye.x() + 1.2, eye.y() - 1.4 * open_), 1.1, 1.1)
                p.setBrush(dark)
        # cheeks
        p.setBrush(QColor(255, 150, 150, 70))
        for side in (-1, 1):
            p.drawEllipse(QPointF(side * r * 0.62, r * 0.25), 5, 3)
        # nose
        p.setBrush(dark)
        p.drawEllipse(QPointF(0, r * 0.22), 4.2, 3.2)
        # mouth: opens and closes while speaking
        p.setPen(round_pen(dark, 1.8))
        p.setBrush(Qt.BrushStyle.NoBrush)
        if self.state == "speaking":
            open_mouth = 2 + 3 * abs((t * 5) % 2 - 1)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#c4555b"))
            p.drawEllipse(QPointF(0, r * 0.5), 4.5, open_mouth)
        else:
            for side in (-1, 1):
                p.drawArc(QRectF(side * 5 - 5, r * 0.28, 10, 8), 200 * 16 if side < 0 else 200 * 16, 140 * 16)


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

    def add(self, text, mine):
        while self.layout_.count() >= 3:
            old = self.layout_.takeAt(0).widget()
            old.deleteLater()
        label = QLabel(text if len(text) < 400 else text[:400] + "…")
        label.setWordWrap(True)
        label.setFont(QFont(FONT, 10))
        natural = label.fontMetrics().horizontalAdvance(max(label.text().splitlines() or [""], key=len)) + 34
        label.setFixedWidth(min(look.BUBBLE_MAX_W, natural))   # a fixed width, or Qt squeezes wrapped text
        label.setStyleSheet(
            "QLabel { background: %s; color: %s; border-radius: 14px; padding: 8px 12px; }"
            % (("#4c8dff", "white") if mine else ("#ffffff", "#1f2328")))
        shadow = QGraphicsDropShadowEffect(blurRadius=14, offset=QPointF(0, 2), color=QColor(0, 0, 0, 70))
        label.setGraphicsEffect(shadow)
        self.layout_.addWidget(label, alignment=Qt.AlignmentFlag.AlignRight if mine else Qt.AlignmentFlag.AlignLeft)
        self.fit()
        self.reposition()
        if not self.isVisible():
            self.setWindowOpacity(0.0)
            self.show()
        self._animate(self.windowOpacity(), 1.0, slide=True)
        self.hide_timer.start(int(look.bubble_seconds(text) * 1000))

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
        fade.setDuration(260)
        fade.setStartValue(start)
        fade.setEndValue(end)
        self.anim.addAnimation(fade)
        if slide:
            move = QPropertyAnimation(self, b"pos", self)
            move.setDuration(320)
            move.setStartValue(self.pos() + QPoint(0, 14))
            move.setEndValue(self.pos())
            move.setEasingCurve(QEasingCurve.Type.OutBack)
            self.anim.addAnimation(move)
        if done:
            self.anim.finished.connect(done)
        self.anim.start()

    def fade_out(self):
        self._animate(self.windowOpacity(), 0.0, done=self.clear)

    def clear(self):
        self.hide()
        while self.layout_.count():
            self.layout_.takeAt(0).widget().deleteLater()

    def mousePressEvent(self, event):
        self.clear()
        self.app.open_chat()


# ---------------------------------------------------------------- the chat window

CHAT_STYLE = """
#panel { background: #f7f7f8; border-radius: 16px; }
#header { background: transparent; }
#title { font: 600 11pt "Segoe UI"; color: #1f2328; }
#status { font: 9pt "Segoe UI"; color: #6b7280; }
#close { border: none; font: 13pt "Segoe UI"; color: #6b7280; background: transparent; padding: 0 6px; }
#close:hover { color: #1f2328; }
QScrollArea { border: none; background: transparent; }
#messages { background: transparent; }
QLineEdit { border: 1px solid #d0d4da; border-radius: 16px; padding: 0 14px; min-height: 34px; font: 10pt "Segoe UI";
            color: #1f2328; selection-background-color: #4c8dff; selection-color: white;
            background: white; }
QLineEdit:focus { border-color: #4c8dff; }
#send { border: none; border-radius: 16px; background: #4c8dff; color: white; font: 600 10pt "Segoe UI";
        padding: 0 16px; min-height: 36px; max-height: 36px; }
#send:hover { background: #3b7bf0; }
QPushButton[class="choice"] { border: 1px solid #c9d6f2; border-radius: 12px; background: white; color: #1f4fbf;
          padding: 6px 10px; font: 10pt "Segoe UI"; text-align: left; }
QPushButton[class="choice"]:hover { background: #eef3ff; }
QPushButton[class="choice"]:disabled { color: #9aa0a6; border-color: #e3e6ea; }
"""


class ChatWindow(QWidget):
    def __init__(self, app):
        # a normal window, not a "tool" window: Windows reliably gives it the keyboard
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle(persona.name(app.settings))
        self.app = app
        self.last_small = None
        self.pending_ask = None      # a question waiting for a typed answer
        self.drag_from = None
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(look.CHAT_W + 24, look.CHAT_H + 24)
        self.setStyleSheet(CHAT_STYLE)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        panel = QFrame(objectName="panel")
        panel.setGraphicsEffect(QGraphicsDropShadowEffect(blurRadius=24, offset=QPointF(0, 4),
                                                          color=QColor(0, 0, 0, 90)))
        outer.addWidget(panel)
        box = QVBoxLayout(panel)
        box.setContentsMargins(14, 10, 14, 14)
        box.setSpacing(8)

        header = QFrame(objectName="header")
        top = QHBoxLayout(header)
        top.setContentsMargins(0, 0, 0, 0)
        names = QVBoxLayout()
        names.setSpacing(0)
        self.title = QLabel(persona.name(app.settings), objectName="title")
        self.status = QLabel("", objectName="status")
        names.addWidget(self.title)
        names.addWidget(self.status)
        top.addLayout(names)
        top.addStretch()
        close = QPushButton("✕", objectName="close", clicked=self.app.close_chat)
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        top.addWidget(close)
        box.addWidget(header)
        self.header = header

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget(objectName="messages")
        self.messages = QVBoxLayout(inner)
        self.messages.setContentsMargins(0, 0, 4, 0)
        self.messages.setSpacing(8)
        self.messages.addStretch()
        self.scroll.setWidget(inner)
        box.addWidget(self.scroll, 1)
        self.scroll.verticalScrollBar().rangeChanged.connect(
            lambda _min, high: self.scroll.verticalScrollBar().setValue(high))

        row = QHBoxLayout()
        self.input = QLineEdit(placeholderText=f"Type to {persona.name(app.settings)}…")
        self.input.returnPressed.connect(self.send)
        send = QPushButton("Send", objectName="send", clicked=self.send)
        send.setCursor(Qt.CursorShape.PointingHandCursor)
        row.addWidget(self.input, 1)
        row.addWidget(send)
        box.addLayout(row)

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
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        if side in ("right", "centre"):
            row.addStretch(1)
        row.addWidget(widget)
        if side in ("left", "centre"):
            row.addStretch(1)
        self.messages.addLayout(row)
        self.last_small = None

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
        label = self._label(text, int(look.CHAT_W * 0.78), 34,
                            "QLabel { background: %s; color: %s; border-radius: 14px; padding: 8px 12px; }"
                            % (("#4c8dff", "white") if mine else ("white", "#1f2328")))
        self._add(label, "right" if mine else "left")
        self._fade_in(label)

    def add_small(self, text, centre=False):
        if text == self.last_small:       # don't repeat the same note line after line
            return
        label = self._label(text, int(look.CHAT_W * 0.9), 8, "QLabel { color: #6b7280; }", size=9)
        self._add(label, "centre" if centre else "left")
        self.last_small = text

    def add_question(self, qid, kind, text, options):
        card = QFrame()
        card.setStyleSheet("QFrame { background: white; border-radius: 14px; }")
        card.setMaximumWidth(int(look.CHAT_W * 0.88))
        col = QVBoxLayout(card)
        col.setContentsMargins(12, 10, 12, 10)
        col.setSpacing(6)
        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet("QLabel { font: 10pt 'Segoe UI'; color: #1f2328; }")
        col.addWidget(label)
        buttons = []

        def pick(value, chosen):
            for b in buttons:
                b.setEnabled(False)
            chosen.setText("✓ " + chosen.text())
            self.app.brain.answer(qid, value)

        if kind == "confirm":
            row = QHBoxLayout()
            for word, value in (("Yes", True), ("No", False)):
                b = QPushButton(word)
                b.setProperty("class", "choice")
                b.clicked.connect(lambda _=False, v=value, btn=b: pick(v, btn))
                buttons.append(b)
                row.addWidget(b)
            col.addLayout(row)
        elif kind == "choose":
            for index, option in enumerate(options):
                b = QPushButton(f"{index + 1}. {option}")
                b.setProperty("class", "choice")
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.clicked.connect(lambda _=False, i=index, btn=b: pick(i, btn))
                buttons.append(b)
                col.addWidget(b)
            skip = QPushButton("None of these")
            skip.setProperty("class", "choice")
            skip.clicked.connect(lambda _=False, btn=skip: pick(None, btn))
            buttons.append(skip)
            col.addWidget(skip)
        else:   # ask: the next thing typed is the answer
            hint = QLabel("Type your answer below (or leave it empty and press Enter to skip).")
            hint.setWordWrap(True)
            hint.setStyleSheet("QLabel { color: #6b7280; font: 9pt 'Segoe UI'; }")
            col.addWidget(hint)
            self.pending_ask = qid
            self.input.setPlaceholderText("Your answer…")
        self._add(card, "left")
        self._fade_in(card)

    def _fade_in(self, widget):
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", widget)
        anim.setDuration(220)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.finished.connect(lambda: widget.setGraphicsEffect(None))
        anim.start()

    def send(self):
        text = self.input.text().strip()
        self.input.clear()
        if self.pending_ask is not None:
            qid, self.pending_ask = self.pending_ask, None
            self.input.setPlaceholderText(f"Type to {persona.name(self.app.settings)}…")
            if text:
                self.add_message(text, mine=True)
            self.app.brain.answer(qid, text)
            return
        if text:
            self.add_message(text, mine=True)      # shows at once, even while Shiro is busy
            self.app.brain.send_text(text)

    # -- opening and closing with a little zoom from the icon
    def open_from(self, icon_rect, target):
        end = QRect(target, self.size())
        start = QRect(icon_rect.center() - QPoint(40, 40), self.size() * 0.2)
        self.setWindowOpacity(0.0)
        self.setGeometry(start)
        self.show()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()
        self.anim = QParallelAnimationGroup(self)
        for prop, a, b, ms in ((b"geometry", start, end, 260), (b"windowOpacity", 0.0, 1.0, 200)):
            anim = QPropertyAnimation(self, prop, self)
            anim.setDuration(ms)
            anim.setStartValue(a)
            anim.setEndValue(b)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            self.anim.addAnimation(anim)
        self.anim.start()
        QTimer.singleShot(60, self.take_keyboard)
        QTimer.singleShot(300, self.take_keyboard)

    def take_keyboard(self):
        self.raise_()
        self.activateWindow()
        self.input.setFocus(Qt.FocusReason.ActiveWindowFocusReason)

    def close_to(self, icon_rect):
        end = QRect(icon_rect.center() - QPoint(40, 40), self.size() * 0.2)
        self.anim = QParallelAnimationGroup(self)
        for prop, a, b in ((b"geometry", self.geometry(), end), (b"windowOpacity", 1.0, 0.0)):
            anim = QPropertyAnimation(self, prop, self)
            anim.setDuration(200)
            anim.setStartValue(a)
            anim.setEndValue(b)
            anim.setEasingCurve(QEasingCurve.Type.InCubic)
            self.anim.addAnimation(anim)
        self.anim.finished.connect(self.hide)
        self.anim.start()


# ---------------------------------------------------------------- the app

class ShiroApp:
    def __init__(self, settings, brain_factory, state_file, log):
        self.qt = QApplication.instance() or QApplication([])
        self.qt.setQuitOnLastWindowClosed(False)
        light_theme(self.qt)       # Shiro's own colours, even when Windows is in dark mode
        self.settings = settings
        self.state_file = state_file
        self.log = log
        self.bridge = Bridge()
        self.bridge.event.connect(self.on_event)
        self.brain = brain_factory(self.bridge.emit_event)

        self.icon = FloatingIcon(self)
        self.bubbles = Bubbles(self)
        self.chat = ChatWindow(self)
        x, y = self._saved_position()
        self.icon.move(x, y)
        self.icon.set_state("starting")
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
                pass

    # -- chat window
    def open_chat(self):
        if self.chat.isVisible():
            self.chat.raise_()
            self.chat.activateWindow()
            return
        self.bubbles.clear()
        x, y = look.place_chat(self.icon.x(), self.icon.y(), screen_rect(self.icon.geometry().center()))
        self.chat.open_from(self.icon.geometry(), QPoint(x - 12, y - 12))   # -12: the shadow margin

    def close_chat(self):
        if self.chat.isVisible():
            self.chat.close_to(self.icon.geometry())

    def toggle_chat(self):
        self.close_chat() if self.chat.isVisible() else self.open_chat()

    # -- right-click menu
    def show_menu(self, point):
        menu = QMenu()
        name = persona.name(self.settings)
        status = QAction(f"{name}: {look.state_words(self.icon.state, self.brain.wake_phrase())}", menu, enabled=False)
        menu.addAction(status)
        menu.addSeparator()
        menu.addAction("Open chat", self.open_chat)
        if self.icon.state not in {"asleep", "text-only", "starting", "waiting", "error"}:
            menu.addAction("Test microphone", self.test_microphone)
        if self.icon.state == "asleep":
            menu.addAction("Wake (microphone on)", self.brain.wake)
        elif self.icon.state != "text-only":
            menu.addAction("Sleep (microphone off)", self.brain.sleep)
        at_login = QAction("Start when I sign in", menu, checkable=True, checked=startup.shortcut_path().exists())
        at_login.toggled.connect(self.toggle_startup)
        menu.addAction(at_login)
        menu.addAction("Show log", lambda: os.startfile(self.log.path))  # noqa: S606
        menu.addSeparator()
        menu.addAction(f"Quit {name}", self.quit)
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
            if data["value"] == "hearing" and not chat_open:
                self.bubbles.add("Listening…", mine=False)
            self.chat.status.setText(look.state_words(data["value"], self.brain.wake_phrase()))
        elif name == "heard":
            if data.get("source") == "chat":       # already shown when you pressed Enter
                return
            self.chat.add_message(data["text"], mine=True)
            if not chat_open:
                self.bubbles.add(data["text"], mine=True)
        elif name == "reply":
            self.chat.add_message(data["text"], mine=False)
            if not chat_open:
                self.bubbles.add(data["text"], mine=False)
        elif name == "action":
            self.chat.add_small(data["text"])
        elif name == "notice":
            self.chat.add_small(data["text"], centre=True)
            if not chat_open:
                self.bubbles.add(data["text"], mine=False)
        elif name == "question":
            self.chat.add_question(data["id"], data["kind"], data["text"], data["options"])
            self.open_chat()       # typed questions need the window
        elif name == "quit":
            QTimer.singleShot(300, self.quit)

    def quit(self):
        self.brain.quit()
        self.icon.hide()
        self.bubbles.hide()
        self.chat.hide()
        self.qt.quit()

    def run(self):
        self.brain.start()
        return self.qt.exec()
