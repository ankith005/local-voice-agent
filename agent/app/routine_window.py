"""The routine window: your routines as cards on a canvas, joined by arrows.

    ( ▶ Start ) ──▶ [ 1 🌐 open YouTube ] ──(+)──▶ [ 2 📂 open P:\\app ] ──(+)──╮
                                                                              │
                    ╭──(+)──── [ 4 ⏳ wait 5 s ] ◀──(+)── [ 3 🖥️ run npm … ] ◀─╯

- Cards start in rows that fill the window; drag a card (by ⠿ or any empty part of it) anywhere
  and it stays there. The arrows stick to the cards' edges and follow them. "⟲ Tidy" puts
  them back in rows.
- Ctrl + mouse wheel (or − / + / Fit) zooms, the wheel scrolls, dragging the empty canvas pans.
- ⧉ duplicates a step, ⋯ moves it earlier or later, inserts or deletes, (+) inserts one there.
- Long step text is cut with "…"; click it to see and edit the whole thing in a small popup.

Built on QGraphicsView: each card is a normal widget on the canvas (so zooming scales it
crisply); one item behind them paints the cards' white bodies, shadows, arrows and notes.
Everything about steps (meanings, positions, arrows between edges, jumps that follow a moved
step) is in agent/routines.py.
"""
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetrics, QKeySequence, QLinearGradient, QPainter,
                           QPainterPath, QPen, QPolygonF, QShortcut)
from PySide6.QtWidgets import (QFrame, QGraphicsObject, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMenu, QPlainTextEdit, QPushButton,
                               QVBoxLayout, QWidget)

from agent import routines as R

FONT = "Segoe UI"
ACCENT = "#5b6cff"
OK_COLOUR, FAILED_COLOUR, ASK_COLOUR, LINE_COLOUR = "#16a34a", "#e0484d", "#c77700", "#b8c0cf"
STATUS_COLOURS = {"running": ACCENT, "done": OK_COLOUR, "failed": FAILED_COLOUR, "stopped": "#9aa3af"}
ICONS = {"open_website": "🌐", "open_link": "🔗", "open_app": "🚀", "launch_game": "🎮", "close_app": "✖️",
         "close_tabs": "🗂️", "play_video": "▶️", "open_folder": "📂", "open_folder_in": "🧑‍💻", "open_file": "📄",
         "create_folder": "📁", "delete_folder": "🗑️", "open_terminal": "🖥️", "run_project": "🛠️", "set_timer": "⏰",
         "cancel_timer": "⏰", "get_time": "🕒", "get_weather": "🌤️", "web_search": "🔎", "run_mode": "🧭",
         "run_routine": "🔁", "empty_recycle_bin": "♻️", "wait": "⏳", "empty": "✏️", "unknown": "✨"}
# each kind of step has its colour: the card's top edge and header
KIND_COLOURS = {}
for colour, kinds in (("#3b82f6", "open_website open_link play_video close_tabs web_search get_weather"),
                      ("#f59e0b", "open_folder open_folder_in open_file create_folder delete_folder empty_recycle_bin"),
                      ("#475569", "open_terminal run_project"),
                      ("#10b981", "open_app launch_game close_app"),
                      ("#8b5cf6", "wait set_timer cancel_timer get_time"),
                      ("#ec4899", "run_routine run_mode")):
    for k in kinds.split():
        KIND_COLOURS[k] = colour
TOOLTIP_STYLE = """
QToolTip { background: #1f2430; color: #f4f6fb; border: 1px solid #1f2430; border-radius: 6px;
           padding: 5px 9px; font: 9pt "Segoe UI"; }
"""
MENU_STYLE = """
QMenu { background: #ffffff; border: 1px solid #e3e7ee; border-radius: 10px; padding: 5px; font: 10pt "Segoe UI"; }
QMenu::item { padding: 7px 18px 7px 12px; border-radius: 7px; color: #1f2430; }
QMenu::item:selected { background: #eef0ff; color: #2b36b8; }
QMenu::item:disabled { color: #b4bac6; }
QMenu::separator { height: 1px; background: #eef1f5; margin: 4px 6px; }
"""
STYLE = TOOLTIP_STYLE + """
QWidget#routines { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #f6f7fc, stop:1 #eef1f8); }
QWidget#side { background: #ffffff; border: 1px solid #e6e9f0; border-radius: 18px; }
QLabel#heading { font: 600 13pt "Segoe UI"; color: #1f2430; }
QLabel#hint { color: #6b7385; font: 9pt "Segoe UI"; }
QLabel#meaning { color: #5c6577; font: 9pt "Segoe UI"; }
QLabel#warn { color: #9a5b00; font: 8.5pt "Segoe UI"; background: #fff4de; border-radius: 6px; padding: 2px 6px; }
QLabel#status { color: #6b7385; font: 9.5pt "Segoe UI"; }
QLabel#grip { color: #a7afbd; font: 12pt "Segoe UI"; }
QLabel#grip:hover { color: #5b6cff; }
QLabel#icon { font: 13pt "Segoe UI Emoji"; }
QLabel#steptext { color: #1f2430; font: 600 10.5pt "Segoe UI"; border-radius: 6px; padding: 2px 4px; }
QLabel#steptext:hover { background: rgba(91, 108, 255, 25); }
QLabel#itemname { font: 600 10.5pt "Segoe UI"; color: #2a3140; background: transparent; }
QLabel#itemsub { font: 8.5pt "Segoe UI"; color: #8a93a5; background: transparent; }
QListWidget { background: transparent; border: none; outline: 0; }
QListWidget::item { border-radius: 12px; margin: 2px 0; }
QListWidget::item:hover { background: #f3f4fb; }
QListWidget::item:selected { background: #eef0ff; }
QLineEdit#title { font: 600 18pt "Segoe UI"; color: #1f2430; background: transparent; border: 1px solid transparent;
                  border-radius: 9px; padding: 2px 6px; }
QLineEdit#title:hover { background: rgba(255, 255, 255, 150); }
QLineEdit#title:focus { background: #ffffff; border-color: #5b6cff; }
QPushButton { background: #ffffff; border: 1px solid #e0e4ec; border-radius: 10px; padding: 7px 16px;
              font: 10pt "Segoe UI"; color: #2a3140; }
QPushButton:hover { background: #f3f4fb; border-color: #cfd5e2; }
QPushButton:disabled { color: #b4bac6; }
QPushButton#primary { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #6d7bff, stop:1 #4f5ef0);
                      color: #ffffff; border: none; font-weight: 600; padding: 8px 20px; }
QPushButton#primary:hover { background: #4a5af0; }
QPushButton#ghost { border: none; background: transparent; color: #4a5368; text-align: left; padding: 8px 10px; }
QPushButton#ghost:hover { background: #f3f4fb; }
QPushButton#danger { border: none; background: transparent; color: #c43c41; text-align: left; padding: 8px 10px; }
QPushButton#danger:hover { background: #fdeeee; }
QPushButton#tool { border: none; background: transparent; padding: 2px 5px; border-radius: 7px; color: #8a93a5;
                   font: 10.5pt "Segoe UI"; }
QPushButton#tool:hover { background: #eef0ff; color: #2b36b8; }
QPushButton#plus { border: 2px solid #c9d0ff; background: #ffffff; border-radius: 14px; padding: 0; color: #5b6cff;
                   font: 700 12pt "Segoe UI"; }
QPushButton#plus:hover { background: #5b6cff; border-color: #5b6cff; color: #ffffff; }
QPushButton#zoom { border: none; background: transparent; padding: 4px 9px; border-radius: 8px; color: #3a4254;
                   font: 600 10.5pt "Segoe UI"; }
QPushButton#zoom:hover { background: #eef0ff; color: #2b36b8; }
QWidget#zoombar { background: #ffffff; border: 1px solid #e0e4ec; border-radius: 12px; }
QPushButton#first { background: #ffffff; border: 2px dashed #c9d0ff; border-radius: 16px; color: #5b6cff;
                    font: 600 11pt "Segoe UI"; padding: 18px 28px; }
QPushButton#first:hover { background: #eef0ff; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px 4px; }
QScrollBar::handle:horizontal { background: #cfd5e2; border-radius: 4px; min-width: 40px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 4px 2px; }
QScrollBar::handle:vertical { background: #cfd5e2; border-radius: 4px; min-height: 40px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
"""
EDITOR_STYLE = TOOLTIP_STYLE + """
QFrame#editor { background: #ffffff; border: 1px solid #d9deea; border-radius: 14px; }
QPlainTextEdit { background: #f7f8fb; border: 1px solid #e3e7ee; border-radius: 9px; padding: 6px;
                 font: 10.5pt "Segoe UI"; color: #1f2430; }
QPlainTextEdit:focus { border-color: #5b6cff; background: #ffffff; }
QLabel { color: #5c6577; font: 9pt "Segoe UI"; }
QLabel#head { color: #1f2430; font: 600 10pt "Segoe UI"; }
QLabel#warn { color: #9a5b00; background: #fff4de; border-radius: 6px; padding: 3px 7px; }
QPushButton { background: #ffffff; border: 1px solid #e0e4ec; border-radius: 9px; padding: 6px 14px; font: 9.5pt "Segoe UI"; }
QPushButton:hover { background: #f3f4fb; }
QPushButton#primary { background: #5b6cff; color: #ffffff; border: none; font-weight: 600; }
"""


def rgba(colour, alpha):
    """'#1f9d63', 0.08 -> 'rgba(31, 157, 99, 20)' (Qt reads 8-digit hex as alpha-FIRST, so no #rrggbbaa)."""
    c = colour.lstrip("#")
    return f"rgba({int(c[0:2], 16)}, {int(c[2:4], 16)}, {int(c[4:6], 16)}, {int(alpha * 255)})"


def outcome_label(rule):
    if isinstance(rule, int):
        return f"Step {rule}"
    return {"next": "Go on", "stop": "Stop", "ask": "Ask me"}.get(rule, "Go on")


def styled_menu(_owner=None):
    """A menu with no parent: the card that opened it may be rebuilt while it's open."""
    menu = QMenu()
    menu.setStyleSheet(MENU_STYLE)
    return menu


def later(action):
    """Run `action` once the click (or menu) that asked for it has finished.

    Changing the map rebuilds the cards. Doing that while one of those cards, or the list row
    you clicked, is still handling the click deletes the very widget Qt is working with, and
    the whole app crashes (that was the 18:38 crash). A zero-delay timer runs it right after."""
    QTimer.singleShot(0, action)


# ------------------------------------------------------------------ the parts of a card
class OutcomeChip(QPushButton):
    """'✓ Works · Go on ▾': a coloured pill; clicking it shows the choices."""

    def __init__(self, card, key):
        super().__init__(card)
        self.card, self.key = card, key
        self.failed = key == "if_failed"
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("What happens if this step fails" if self.failed else "What happens when this step works")
        self.clicked.connect(self.show_choices)
        self.refresh()

    def value(self):
        return self.card.window.steps[self.card.index][self.key]

    def refresh(self):
        rule = self.value()
        colour = (ASK_COLOUR if rule == "ask" else FAILED_COLOUR) if self.failed else OK_COLOUR
        self.setText(f"{'✗ Fails' if self.failed else '✓ Works'}  →  {outcome_label(rule)}  ▾")
        self.setStyleSheet(f"QPushButton {{ background: {rgba(colour, 0.08)}; color: {colour}; "
                           f"border: 1px solid {rgba(colour, 0.28)}; border-radius: 12px; padding: 4px 10px; "
                           f"font: 600 8.5pt 'Segoe UI'; }} QPushButton:hover {{ background: {rgba(colour, 0.18)}; }}")

    def choices(self):
        count, me = len(self.card.window.steps), self.card.index + 1
        items = [("Ask me what to do", "ask")] if self.failed else []
        items += [("Go on to the next step", "next"), ("Stop the routine", "stop")]
        items += [(f"Go to step {n}", n) for n in range(1, count + 1) if n != me]   # "go to itself" would loop
        return items

    def show_choices(self):
        menu = styled_menu(self)
        options = self.choices()
        for n, (label, value) in enumerate(options):
            if n and isinstance(value, int) and not isinstance(options[n - 1][1], int):
                menu.addSeparator()
            action = menu.addAction(("●   " if value == self.value() else "      ") + label)
            action.triggered.connect(lambda _=False, v=value: later(lambda: self.choose(v)))
        menu.exec(self.card.window.to_global(self.card, self.mapTo(self.card, QPoint(0, self.height() + 2))))

    def choose(self, value):
        self.card.window.steps[self.card.index][self.key] = value
        self.refresh()
        self.card.window.changed()
        self.card.window.flow.refresh()


class Grip(QLabel):
    """⠿ : press and drag to move the card anywhere on the canvas."""

    def __init__(self, card):
        super().__init__("⠿", card)
        self.card = card
        self.setObjectName("grip")
        self.setToolTip("Drag to move this step anywhere")
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mousePressEvent(self, event):
        self.card.mousePressEvent(event)

    def mouseMoveEvent(self, event):
        self.card.mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self.card.mouseReleaseEvent(event)


class StepText(QLabel):
    """The step, cut with '…' when it's long. Click: the whole thing, to read or edit."""

    def __init__(self, card):
        super().__init__(card)
        self.card = card
        self.full = ""
        self.setObjectName("steptext")
        self.setCursor(Qt.CursorShape.IBeamCursor)
        self.setToolTip("Click to see or edit the whole step")

    def set_full(self, text):
        self.full = text
        self.setToolTip(text or "Click to say what this step should do")
        self.redraw()

    def redraw(self):
        width = max(self.width() - 10, 60)
        shown = self.full or "Click to add what Jarvis should do"
        self.setText(QFontMetrics(self.font()).elidedText(shown, Qt.TextElideMode.ElideRight, width))
        self.setStyleSheet("" if self.full else "color: #9aa3b5; font-weight: 400;")

    def resizeEvent(self, event):
        self.redraw()
        super().resizeEvent(event)

    def mousePressEvent(self, event):
        self.card.window.edit_step(self.card)
        event.accept()


class StepEditor(QFrame):
    """A small popup right on the card: the whole step to read and edit, what Jarvis understood."""

    def __init__(self, window, card):
        super().__init__(None, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.window, self.card = window, card
        self.setObjectName("editorwindow")          # see-through; the rounded box inside is what you see
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setStyleSheet(EDITOR_STYLE)
        box = QFrame(self)
        box.setObjectName("editor")
        head = QLabel(f"Step {card.index + 1}: what should Jarvis do?")
        head.setObjectName("head")
        self.text = QPlainTextEdit(window.steps[card.index]["do"])
        self.text.setPlaceholderText("Say it the way you'd say it to Jarvis, e.g. 'open YouTube' or "
                                     "'run npm start in P:\\\\app'")
        self.text.setFixedHeight(84)
        self.text.textChanged.connect(self._preview)
        self.meaning = QLabel()
        self.meaning.setWordWrap(True)
        self.warning = QLabel()
        self.warning.setObjectName("warn")
        self.warning.setWordWrap(True)
        tip = QLabel("Enter to save · Shift+Enter for a new line · Esc to cancel")
        cancel, done = QPushButton("Cancel"), QPushButton("Done")
        done.setObjectName("primary")
        cancel.clicked.connect(self.close)
        done.clicked.connect(self.done)
        buttons = QHBoxLayout()
        buttons.addWidget(tip, 1)
        buttons.addWidget(cancel)
        buttons.addWidget(done)
        inner = QVBoxLayout(box)
        inner.setContentsMargins(14, 12, 14, 12)
        inner.setSpacing(8)
        for widget in (head, self.text, self.meaning, self.warning):
            inner.addWidget(widget)
        inner.addLayout(buttons)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(box)
        self.setFixedWidth(440)
        self._preview()
        self.text.installEventFilter(self)

    def _preview(self):
        meaning, warning = self.window.app.brain.describe_step(self.text.toPlainText())
        self.meaning.setText("→ " + meaning)
        self.warning.setText(("💡 " + warning) if warning else "")
        self.warning.setVisible(bool(warning))

    def eventFilter(self, obj, event):
        if obj is self.text and event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) \
                and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.done()
            return True
        return False

    def done(self):
        self.card.set_text(" ".join(self.text.toPlainText().split()))
        self.close()

    def show_at(self, point):
        self.move(point)
        self.show()
        self.text.setFocus()
        cursor = self.text.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self.text.setTextCursor(cursor)


class StepCard(QFrame):
    def __init__(self, window, index):
        super().__init__()
        self.window, self.index = window, index
        self.status = ""
        self.kind = "empty"
        self.setObjectName("card")
        # see-through: the canvas paints the card's white body, shadow and coloured edge behind it.
        # (Letting the card paint its own see-through background on the canvas came out grey.)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        self.setFixedSize(R.CARD_W, R.CARD_H)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setStyleSheet(STYLE + "QFrame#card { background: transparent; border: none; }")

        self.grip = Grip(self)
        self.number = QLabel(str(index + 1))
        self.number.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.number.setFixedSize(24, 24)
        self.icon = QLabel()
        self.icon.setObjectName("icon")
        self.text = StepText(self)
        tools = []
        for symbol, tip, action in (("⧉", "Duplicate (a copy right after it)", lambda: later(lambda: window.duplicate(self.index))),
                                    ("⋯", "More: move, insert, delete", self.more),
                                    ("🗑", "Delete this step", lambda: later(lambda: window.remove_step(self.index)))):
            button = QPushButton(symbol)
            button.setObjectName("tool")
            button.setToolTip(tip)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(action)
            tools.append(button)
        self.more_button = tools[1]

        self.meaning = QLabel()
        self.meaning.setObjectName("meaning")
        self.meaning.setWordWrap(True)
        self.meaning.setFixedHeight(34)
        self.warning = QLabel()
        self.warning.setObjectName("warn")
        self.if_ok = OutcomeChip(self, "if_ok")
        self.if_failed = OutcomeChip(self, "if_failed")

        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(self.grip)
        top.addWidget(self.number)
        top.addWidget(self.icon)
        top.addWidget(self.text, 1)
        for button in tools:
            top.addWidget(button)
        chips = QHBoxLayout()
        chips.setSpacing(6)
        chips.addWidget(self.if_ok)
        chips.addWidget(self.if_failed)
        chips.addStretch(1)
        column = QVBoxLayout(self)
        column.setContentsMargins(12, 10, 12, 12)
        column.setSpacing(6)
        column.addLayout(top)
        column.addSpacing(6)
        column.addWidget(self.meaning)
        column.addWidget(self.warning)
        column.addStretch(1)
        column.addLayout(chips)
        self.text.set_full(window.steps[index]["do"])
        self.explain()

    def set_text(self, text):
        self.window.steps[self.index]["do"] = text
        self.text.set_full(text)
        self.window.changed()
        self.explain()

    def explain(self):
        brain = self.window.app.brain
        text = self.window.steps[self.index]["do"]
        meaning, warning = brain.describe_step(text)
        self.kind = brain.step_kind(text)
        self.icon.setText(ICONS.get(self.kind, "✨"))
        self.meaning.setText("→ " + meaning)
        metrics = QFontMetrics(self.warning.font())
        self.warning.setText(metrics.elidedText("💡 " + warning, Qt.TextElideMode.ElideRight, R.CARD_W - 40)
                             if warning else "")
        self.warning.setToolTip(warning or "")
        self.warning.setVisible(bool(warning))
        self.set_status(self.status)

    def colour(self):
        return KIND_COLOURS.get(self.kind, "#94a3b8")

    def set_status(self, status, detail=""):
        self.status = status
        colour = self.colour()
        edge = STATUS_COLOURS.get(status, colour)
        filled = status in ("running", "done", "failed")
        self.number.setText({"done": "✓", "failed": "✗", "stopped": "■"}.get(status, str(self.index + 1)))
        self.number.setStyleSheet(f"background: {edge if filled else rgba(colour, 0.15)}; color: "
                                  f"{'#ffffff' if filled else colour}; border-radius: 12px; font: 700 9pt 'Segoe UI';")
        if detail and status == "failed":
            self.warning.setText("✗ " + QFontMetrics(self.warning.font()).elidedText(
                detail, Qt.TextElideMode.ElideRight, R.CARD_W - 50))
            self.warning.setToolTip(detail)
            self.warning.setVisible(True)
        self.window.flow.refresh()

    # dragging the card by any empty part of it (the step text, buttons and chips do their own thing)
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.window.start_move(self, event.globalPosition())
        event.accept()

    def mouseMoveEvent(self, event):
        self.window.move_card(event.globalPosition())
        event.accept()

    def mouseReleaseEvent(self, event):
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.window.end_move()
        event.accept()

    def more(self):
        w, i, count = self.window, self.index, len(self.window.steps)
        menu = styled_menu(self)
        for label, action, enabled in (("◀   Make it an earlier step", lambda: w.move_step(i, -1), i > 0),
                                       ("▶   Make it a later step", lambda: w.move_step(i, 1), i < count - 1),
                                       (None, None, True),
                                       ("＋  Insert a step before", lambda: w.insert_step(i), True),
                                       ("＋  Insert a step after", lambda: w.insert_step(i + 1), True),
                                       ("⧉   Duplicate", lambda: w.duplicate(i), True),
                                       (None, None, True),
                                       ("🗑   Delete", lambda: w.remove_step(i), True)):
            if label is None:
                menu.addSeparator()
                continue
            item = menu.addAction(label)
            item.setEnabled(enabled)
            item.triggered.connect(lambda _=False, a=action: later(a))
        b = self.more_button
        menu.exec(w.to_global(self, b.mapTo(self, QPoint(0, b.height() + 2))))


# ------------------------------------------------------------------ the canvas
class FlowItem(QGraphicsObject):
    """Behind the cards: their white bodies and shadows, Start/End, arrows, the running glow, notes."""

    def __init__(self, window):
        super().__init__()
        self.window = window
        self.rect = QRectF(0, 0, 2000, 1200)
        self.setZValue(-1)

    def refresh(self):
        rect = self.window.scene.sceneRect()
        if rect != self.rect:
            self.prepareGeometryChange()
            self.rect = QRectF(rect)
        self.update()

    def boundingRect(self):
        return self.rect

    def card_rect(self, index):
        """Where card `index` is right now (also while it's being dragged)."""
        win = self.window
        if 0 <= index < len(win.proxies):
            pos = win.proxies[index].pos()
            return (pos.x(), pos.y(), R.CARD_W, R.CARD_H)
        x, y = R.auto_position(index, win.columns)
        return (x, y, R.CARD_W, R.CARD_H)

    def paint(self, p, option, widget=None):
        win = self.window
        steps = win.steps
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not steps:
            return
        rects = [self.card_rect(i) for i in range(len(steps))]

        # Start, joined to the first card
        x0, y0, _, _ = rects[0]
        start = QRectF(x0 - 138, y0 + R.CARD_H / 2 - 17, 96, 34)
        self._pill(p, start, "▶  Start", "#6d7bff", "#4f5ef0")
        self._curve(p, ((start.right(), start.center().y()), (start.right() + 20, start.center().y()),
                        (x0 - 20, y0 + R.CARD_H / 2), (x0, y0 + R.CARD_H / 2)), LINE_COLOUR)

        # arrows between cards: from the nearest edge of one to the facing edge of the other
        end_at = None
        for start_i, target, kind in R.arrows(steps):
            colour = OK_COLOUR if kind == "ok" else FAILED_COLOUR
            dashed = kind == "failed"
            share = 0.42 if kind == "ok" else 0.72
            if target is None:                       # the last card, on to End
                x, y, w, h = rects[start_i]
                end_at = QRectF(x + w + 70, y + h * 0.42 - 15, 70, 30)
                curve = ((x + w, y + h * share), (x + w + 30, y + h * share),
                         (end_at.left() - 30, end_at.center().y()), (end_at.left(), end_at.center().y()))
            else:
                curve = R.connect(rects[start_i], rects[target], share, jump=target != start_i + 1)
            self._curve(p, curve, colour, dashed=dashed)
            if target is not None and target != start_i + 1:          # a jump: say where it goes
                mx, my = R.bezier_point(curve)
                label = f"{'✓ works' if kind == 'ok' else '✗ fails'} → step {target + 1}"
                self._tag(p, QPointF(mx, my), label, colour)

        # the cards' bodies: shadow, white card, a header tinted in the step's colour, a coloured top edge
        for i, (x, y, w, h) in enumerate(rects):
            card = win.cards[i] if i < len(win.cards) else None
            colour = QColor(card.colour() if card else "#94a3b8")
            status = card.status if card else ""
            rect = QRectF(x, y, w, h)
            lifted = win.moving is not None and win.moving[0] is card
            p.setPen(Qt.PenStyle.NoPen)
            for n in range(10 if lifted else 8, 0, -1):
                p.setBrush(QColor(40, 50, 90, (4 if lifted else 3) + (10 - n) * 2))
                p.drawRoundedRect(rect.adjusted(-n / 2, -n / 2 + (8 if lifted else 4), n / 2, n / 2 + (12 if lifted else 6)),
                                  16 + n / 2, 16 + n / 2)
            if status == "running":
                for n in range(14, 0, -2):
                    p.setBrush(QColor(91, 108, 255, 8 + (14 - n) * 3))
                    p.drawRoundedRect(rect.adjusted(-n, -n, n, n), 16 + n, 16 + n)
            p.setBrush(QColor("#ffffff"))
            edge = QColor(STATUS_COLOURS.get(status, "#e3e7ee"))
            p.setPen(QPen(edge, 2 if status else 1))
            p.drawRoundedRect(rect, 16, 16)
            header = QPainterPath()
            header.addRoundedRect(rect.adjusted(1, 1, -1, -1), 15, 15)
            band = QPainterPath()
            band.addRect(QRectF(x, y, w, 46))
            tint = QColor(colour)
            tint.setAlpha(26)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(tint)
            p.drawPath(header.intersected(band))
            top = QPainterPath()
            top.addRect(QRectF(x, y, w, 4))
            p.setBrush(QColor(STATUS_COLOURS.get(status, colour.name())))
            p.drawPath(header.intersected(top))

        self._notes(p, steps, rects)
        if end_at is not None:
            self._pill(p, end_at, "End", "#8a93a5", "#6b7385")

    def _notes(self, p, steps, rects):
        """Above each card, in words: stops, and jumps that arrive at it."""
        arriving = {}
        for start, target, kind in R.arrows(steps):
            if target is not None and target != start + 1:
                arriving.setdefault(target, []).append((start, kind))
        p.setFont(QFont(FONT, 8, QFont.Weight.DemiBold))
        for i, step in enumerate(steps):
            x, y, _, _ = rects[i]
            tags = []
            if step["if_ok"] == "stop":
                tags.append(("✓ stops here when it works", OK_COLOUR))
            if step["if_failed"] == "stop":
                tags.append(("✗ stops here if it fails", FAILED_COLOUR))
            for start, kind in arriving.get(i, []):
                tags.append((f"← from step {start + 1} ({'works' if kind == 'ok' else 'fails'})",
                             OK_COLOUR if kind == "ok" else FAILED_COLOUR))
            for n, (words, colour) in enumerate(tags[:3]):
                p.setPen(QColor(colour))
                p.drawText(QPointF(x + 8, y - 10 - n * 16), words)

    @staticmethod
    def _tag(p, centre, text, colour):
        """A small white label on an arrow."""
        p.setFont(QFont(FONT, 8, QFont.Weight.DemiBold))
        width = QFontMetrics(p.font()).horizontalAdvance(text) + 16
        rect = QRectF(centre.x() - width / 2, centre.y() - 11, width, 22)
        p.setPen(QPen(QColor(colour), 1))
        p.setBrush(QColor("#ffffff"))
        p.drawRoundedRect(rect, 11, 11)
        p.setPen(QColor(colour))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    @staticmethod
    def _pill(p, rect, text, top, bottom):
        gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
        gradient.setColorAt(0, QColor(top))
        gradient.setColorAt(1, QColor(bottom))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 18))
        p.drawRoundedRect(rect.adjusted(0, 3, 0, 3), rect.height() / 2, rect.height() / 2)
        p.setBrush(QBrush(gradient))
        p.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        p.setPen(QColor("#ffffff"))
        p.setFont(QFont(FONT, 9, QFont.Weight.DemiBold))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _curve(self, p, curve, colour, dashed=False):
        (sx, sy), (ax, ay), (bx, by), (ex, ey) = curve
        dx, dy = ex - bx, ey - by                          # the direction it arrives in
        length = max((dx * dx + dy * dy) ** 0.5, 0.001)
        tip = QPointF(ex, ey)
        stop = QPointF(ex - dx / length * 8, ey - dy / length * 8)
        path = QPainterPath(QPointF(sx, sy))
        path.cubicTo(QPointF(ax, ay), QPointF(bx, by), stop)
        pen = QPen(QColor(colour), 2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        if dashed:
            pen.setStyle(Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        self._head(p, tip, QPointF(ex - dx / length * 12, ey - dy / length * 12), colour)

    @staticmethod
    def _head(p, tip, back, colour):
        dx, dy = tip.x() - back.x(), tip.y() - back.y()
        length = max((dx * dx + dy * dy) ** 0.5, 0.001)
        ux, uy = dx / length, dy / length
        left = QPointF(tip.x() - ux * 9 - uy * 5, tip.y() - uy * 9 + ux * 5)
        right = QPointF(tip.x() - ux * 9 + uy * 5, tip.y() - uy * 9 - ux * 5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(colour))
        p.drawPolygon(QPolygonF([tip, left, right]))


class FlowView(QGraphicsView):
    """The canvas: dotted background, Ctrl+wheel zoom, wheel scrolls along, drag to pan."""
    MIN_ZOOM, MAX_ZOOM = 0.35, 1.8

    def __init__(self, window, scene):
        super().__init__(scene)
        self.window = window
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing
                            | QPainter.RenderHint.SmoothPixmapTransform)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)        # a short routine sits in the middle
        self.setStyleSheet("QGraphicsView { background: transparent; border: none; }")
        self.zoom_bar = self._zoom_bar()

    def zoom(self):
        return self.transform().m11()

    def set_zoom(self, value, anchor_mouse=False):
        value = max(self.MIN_ZOOM, min(self.MAX_ZOOM, value))
        if not anchor_mouse:
            self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        factor = value / max(self.zoom(), 0.001)
        self.scale(factor, factor)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.zoom_label.setText(f"{round(self.zoom() * 100)}%")

    def fit(self):
        rect = self.window.content_rect().adjusted(-40, -40, 40, 40)
        if rect.width() <= 0:
            return
        area = self.viewport().rect()
        value = min(area.width() / rect.width(), area.height() / rect.height(), 1.0)
        self.resetTransform()
        self.set_zoom(max(value, self.MIN_ZOOM))
        self.centerOn(rect.center())

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            step = 1.12 if event.angleDelta().y() > 0 else 1 / 1.12
            self.set_zoom(self.zoom() * step, anchor_mouse=True)
            event.accept()
            return
        sideways = event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        bar = self.horizontalScrollBar() if sideways else self.verticalScrollBar()
        bar.setValue(bar.value() - event.angleDelta().y() - event.angleDelta().x())
        event.accept()

    def drawBackground(self, painter, rect):
        painter.fillRect(rect, QColor("#f6f7fc"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#d5dbe8"))
        step = 24
        x0 = int(rect.left()) - int(rect.left()) % step
        y0 = int(rect.top()) - int(rect.top()) % step
        y = y0
        while y < rect.bottom():
            x = x0
            while x < rect.right():
                painter.drawEllipse(QPointF(x, y), 1.1, 1.1)
                x += step
            y += step

    def _zoom_bar(self):
        bar = QWidget(self)
        bar.setObjectName("zoombar")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row = QHBoxLayout(bar)
        row.setContentsMargins(4, 3, 4, 3)
        row.setSpacing(0)
        self.zoom_label = QLabel("100%")
        self.zoom_label.setObjectName("hint")
        self.zoom_label.setFixedWidth(46)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        for text, tip, action in (("−", "Zoom out (Ctrl + wheel)", lambda: self.set_zoom(self.zoom() / 1.2)),
                                  (None, None, None),
                                  ("+", "Zoom in (Ctrl + wheel)", lambda: self.set_zoom(self.zoom() * 1.2)),
                                  ("⤢ Fit", "Fit the whole routine", self.fit),
                                  ("100%", "Actual size", lambda: self.set_zoom(1.0)),
                                  ("⟲ Tidy", "Put the cards back in neat rows", lambda: later(self.window.tidy))):
            if text is None:
                row.addWidget(self.zoom_label)
                continue
            button = QPushButton(text)
            button.setObjectName("zoom")
            button.setToolTip(tip)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(action)
            row.addWidget(button)
        bar.adjustSize()
        return bar

    def resizeEvent(self, event):
        super().resizeEvent(event)
        hint = self.zoom_bar.sizeHint()
        self.zoom_bar.setGeometry(self.width() - hint.width() - 16, self.height() - hint.height() - 18,
                                  hint.width(), hint.height())


# ------------------------------------------------------------------ the window
class RoutineWindow(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setObjectName("routines")
        self.setWindowTitle("Jarvis · Routines")
        self.setStyleSheet(STYLE)
        self.resize(1180, 720)
        self.name = ""            # the routine being edited, as saved ("" = a new one)
        self.steps = []
        self.cards, self.proxies, self.extras = [], [], []
        self.dirty = False
        self.running = False
        self.moving = None        # (card, mouse where it started, card where it started) while moving a card
        self.editor = None
        self._old = []            # cards being replaced: deleted after the click that replaced them

        # -- left: your routines
        heading = QLabel("Routines")
        heading.setObjectName("heading")
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._picked_row)
        new = QPushButton("＋  New routine")
        new.setObjectName("primary")
        new.setCursor(Qt.CursorShape.PointingHandCursor)
        new.clicked.connect(lambda: self.new_routine())
        importer = QPushButton("⇩   From Daily Launcher")
        importer.setObjectName("ghost")
        importer.setToolTip("Bring your Daily Launcher modes in as routines")
        importer.clicked.connect(self._import)
        self.delete = QPushButton("🗑   Delete routine")
        self.delete.setObjectName("danger")
        self.delete.clicked.connect(self._delete)
        tip = QLabel("Say a routine's name to run it,\nlike “morning”.")
        tip.setObjectName("hint")
        side = QVBoxLayout()
        side.setContentsMargins(14, 16, 14, 14)
        side.setSpacing(8)
        side.addWidget(heading)
        side.addWidget(self.list, 1)
        side.addWidget(new)
        side.addWidget(importer)
        side.addWidget(self.delete)
        side.addSpacing(4)
        side.addWidget(tip)
        left = QWidget()
        left.setObjectName("side")
        left.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        left.setLayout(side)
        left.setFixedWidth(250)

        # -- right: the routine
        self.title = QLineEdit()
        self.title.setObjectName("title")
        self.title.setPlaceholderText("Name this routine, e.g. Morning")
        self.title.textEdited.connect(lambda _: self.changed())
        self.status = QLabel("")
        self.status.setObjectName("status")
        self.add = QPushButton("＋  Add step")
        self.add.setToolTip("Add a step at the end")
        self.add.clicked.connect(lambda: self.insert_step(len(self.steps)))
        self.save_button = QPushButton("Save")
        self.save_button.clicked.connect(self.save)
        self.run_button = QPushButton("▶   Run")
        self.run_button.setObjectName("primary")
        self.run_button.setToolTip("Save and run this routine now")
        self.run_button.clicked.connect(self.run)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(self.title)
        names.addWidget(self.status)
        bar = QHBoxLayout()
        bar.addLayout(names, 1)
        for button in (self.add, self.save_button, self.run_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            bar.addWidget(button)

        self.scene = QGraphicsScene(self)
        self.flow = FlowItem(self)
        self.scene.addItem(self.flow)
        self.view = FlowView(self, self.scene)
        canvas = QFrame()
        canvas.setObjectName("canvas")
        canvas.setStyleSheet("QFrame#canvas { background: #f6f7fc; border: 1px solid #e3e7ee; border-radius: 18px; }")
        holder = QVBoxLayout(canvas)
        holder.setContentsMargins(2, 2, 2, 2)
        holder.addWidget(self.view)

        main = QVBoxLayout()
        main.setContentsMargins(4, 2, 0, 0)
        main.addLayout(bar)
        main.addSpacing(8)
        main.addWidget(canvas, 1)
        right = QWidget()
        right.setLayout(main)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(16)
        layout.addWidget(left)
        layout.addWidget(right, 1)
        for keys, action in (("Ctrl+=", lambda: self.view.set_zoom(self.view.zoom() * 1.2)),
                             ("Ctrl++", lambda: self.view.set_zoom(self.view.zoom() * 1.2)),
                             ("Ctrl+-", lambda: self.view.set_zoom(self.view.zoom() / 1.2)),
                             ("Ctrl+0", self.view.fit), ("Ctrl+S", self.save)):
            QShortcut(QKeySequence(keys), self, activated=action)
        self.refresh_list()

    # -- where a point on a card is on the screen (for menus and the popup)
    def to_global(self, card, point):
        proxy = self.proxies[card.index] if card.index < len(self.proxies) else None
        if proxy is None:
            return card.mapToGlobal(point)
        scene_point = proxy.mapToScene(QPointF(point))
        return self.view.viewport().mapToGlobal(self.view.mapFromScene(scene_point))

    # -- the list of routines
    def refresh_list(self, select=None):
        table = self.app.brain.routines()
        names = sorted(table)
        self._names = names
        self.list.blockSignals(True)
        self.list.clear()
        for name in names:
            steps = R.steps_of(table[name])
            item = QListWidgetItem()
            row = QWidget()
            column = QVBoxLayout(row)
            column.setContentsMargins(12, 8, 12, 8)
            column.setSpacing(1)
            title = QLabel(name)
            title.setObjectName("itemname")
            icons = "".join(ICONS.get(self.app.brain.step_kind(s["do"]), "✨") for s in steps[:6])
            sub = QLabel(f"{len(steps)} step{'s' if len(steps) != 1 else ''}   {icons}")
            sub.setObjectName("itemsub")
            column.addWidget(title)
            column.addWidget(sub)
            item.setSizeHint(row.sizeHint())
            self.list.addItem(item)
            self.list.setItemWidget(item, row)
        if select in names:
            self.list.setCurrentRow(names.index(select))
        self.list.blockSignals(False)
        self.delete.setEnabled(bool(self.name))

    def _picked_row(self, row):
        names = getattr(self, "_names", [])
        if 0 <= row < len(names) and names[row] != self.name:
            name = names[row]
            later(lambda: self.load(name))           # load() rebuilds this list: not inside its own signal

    def load(self, name):
        table = self.app.brain.routines()
        self.name = name if name in table else ""
        self.steps = R.steps_of(table.get(name) or [])
        self.title.setText(self.name or name or "")
        self.dirty = False
        self.save_button.setText("Saved ✓" if self.name else "Save")
        self.rebuild()
        QTimer.singleShot(0, self.view.fit)
        count = len(self.steps)
        self.set_status(f"{count} step{'s' if count != 1 else ''} · click a step to edit · drag ⠿ to move · "
                        "Ctrl + wheel to zoom" if self.name else "A new routine: name it and add steps.")
        self.refresh_list(select=self.name)

    def new_routine(self, name=""):
        self.name = ""
        self.steps = R.insert_step([], 0)
        self.title.setText(name)
        self.dirty = bool(name)
        self.save_button.setText("Save")
        self.list.blockSignals(True)
        self.list.setCurrentRow(-1)      # so clicking the routine you were on loads it again
        self.list.blockSignals(False)
        self.rebuild()
        self.view.resetTransform()
        self.view.set_zoom(1.0)
        self.title.setFocus()
        self.set_status("A new routine: name it, then click the step to say what Jarvis should do.")
        self.delete.setEnabled(False)

    def _import(self):
        self.app.brain.send_text("import my daily launcher")      # he shows what he found and asks first
        self.set_status("Looking for Daily Launcher… answer his question in the chat.")

    def _delete(self):
        if self.name:
            self.app.brain.delete_routine(self.name)
            self.set_status(f"Deleted {self.name}.")
            self.name, self.steps = "", []
            self.title.setText("")
            self.rebuild()
            self.refresh_list()

    # -- the cards on the canvas
    @property
    def columns(self):
        """Cards per row for cards you haven't placed: as many as fit in the window at 100%."""
        return R.columns_for(max(self.view.viewport().width(), 700))

    def content_rect(self):
        """The cards, Start and End: what Fit shows."""
        rects = [self.flow.card_rect(i) for i in range(len(self.steps))]
        if not rects:
            return QRectF(0, 0, R.LEFT + R.CARD_W + 200, R.TOP + R.CARD_H + 100)
        left = min(x for x, _, _, _ in rects) - 150
        top = min(y for _, y, _, _ in rects) - 60
        right = max(x + w for x, _, w, _ in rects) + 160
        bottom = max(y + h for _, y, _, h in rects) + 40
        return QRectF(left, top, right - left, bottom - top)

    def _grow_canvas(self):
        """Room to move cards anywhere: the cards plus a screenful around them."""
        content = self.content_rect()
        area = self.view.viewport().rect()
        margin_x, margin_y = max(area.width(), 900), max(area.height(), 700)
        self.scene.setSceneRect(QRectF(min(0, content.left()) - margin_x / 2, min(0, content.top()) - margin_y / 2,
                                       max(content.right(), area.width()) + margin_x,
                                       max(content.bottom(), area.height()) + margin_y))
        self.flow.refresh()

    def rebuild(self):
        old = self.proxies + self.extras
        for proxy in old:
            proxy.hide()                             # gone from view now...
        self._old.extend(old)                        # ...and deleted once the current click is over
        later(self._bury)
        self.cards = [StepCard(self, i) for i in range(len(self.steps))]
        self.proxies, self.extras = [], []
        for i, (card, (x, y)) in enumerate(zip(self.cards, R.positions(self.steps, self.columns))):
            proxy = self.scene.addWidget(card)
            proxy.setPos(x, y)
            proxy.setZValue(1)
            self.proxies.append(proxy)
        for i in range(len(self.steps)):          # (+) on the arrow after each card: insert a step there
            plus = QPushButton("+")
            plus.setObjectName("plus")
            plus.setStyleSheet(STYLE)
            plus.setFixedSize(28, 28)
            plus.setToolTip(f"Add a step after step {i + 1}")
            plus.setCursor(Qt.CursorShape.PointingHandCursor)
            plus.clicked.connect(lambda _=False, n=i + 1: later(lambda: self.insert_step(n)))
            proxy = self.scene.addWidget(plus)
            proxy.setZValue(2)
            self.extras.append(proxy)
        if not self.steps:                         # nothing yet: one big friendly button
            first = QPushButton("＋   Add the first step")
            first.setObjectName("first")
            first.setStyleSheet(STYLE)
            first.setCursor(Qt.CursorShape.PointingHandCursor)
            first.clicked.connect(lambda: later(lambda: self.insert_step(0)))
            proxy = self.scene.addWidget(first)
            proxy.setPos(R.LEFT, R.TOP + 50)
            self.extras.append(proxy)
        self.place_extras()
        self._grow_canvas()

    def place_extras(self):
        """Each (+) sits in the middle of the arrow leaving its card, wherever the cards are."""
        if not self.steps:
            return
        rects = [self.flow.card_rect(i) for i in range(len(self.steps))]
        for i, plus in enumerate(self.extras[:len(self.steps)]):
            x, y, w, h = rects[i]
            if i + 1 < len(self.steps):
                mx, my = R.bezier_point(R.connect(rects[i], rects[i + 1], 0.42), 0.5)
            else:
                mx, my = x + w + 35, y + h * 0.42
            plus.setPos(mx - 14, my - 14)

    def _bury(self):
        old, self._old = self._old, []
        for proxy in old:
            proxy.deleteLater()                      # deletes its card or button too

    def tidy(self):
        """Back to neat rows that fit the window."""
        for step in self.steps:
            step.pop("pos", None)
        self.changed()
        self.rebuild()
        later(self.view.fit)
        self.set_status("Tidied into rows. Drag any card to place it yourself.")

    def changed(self):
        self.dirty = True
        self.save_button.setText("Save •")

    def edit_step(self, card):
        if self.moving is not None:
            return
        self.editor = StepEditor(self, card)
        self.editor.show_at(self.to_global(card, QPoint(0, 36)))

    def _edit(self, steps, focus=None):
        self.steps = steps
        self.changed()
        self.rebuild()
        if focus is not None and 0 <= focus < len(self.proxies):
            self.view.ensureVisible(self.proxies[focus], 60, 40)

    def insert_step(self, index):
        if len(self.steps) >= R.MAX_STEPS:
            self.set_status(f"A routine can have up to {R.MAX_STEPS} steps.")
            return
        steps = R.insert_step(self.steps, index)
        if any(step.get("pos") for step in self.steps):            # you've placed cards: put it beside the one before
            if index > 0:
                x, y, w, _ = self.flow.card_rect(index - 1)
                steps[index]["pos"] = [round(x + w + R.GAP), round(y)]
            else:
                x, y, _, h = self.flow.card_rect(0)
                steps[index]["pos"] = [round(x), round(y - h - R.ROW_GAP / 2)]
        self._edit(steps, focus=index)
        QTimer.singleShot(60, lambda: index < len(self.cards) and self.edit_step(self.cards[index]))

    def duplicate(self, index):
        if len(self.steps) >= R.MAX_STEPS:
            self.set_status(f"A routine can have up to {R.MAX_STEPS} steps.")
            return
        self._edit(R.duplicate_step(self.steps, index), focus=index + 1)
        self.set_status(f"Copied step {index + 1}. Click the copy (step {index + 2}) to change it.")

    def remove_step(self, index):
        self._edit(R.remove_step(self.steps, index))

    def move_step(self, index, delta):
        self._edit(R.move_step(self.steps, index, delta), focus=index + delta)
        self.set_status(f"It's step {index + delta + 1} now. Jumps still point at the same steps.")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, "_reflow"):
            self._reflow = QTimer(self, singleShot=True, interval=250, timeout=self._reflow_rows)
        self._reflow.start()

    def _reflow_rows(self):
        """Maximised or resized: cards you haven't placed re-flow into rows that fit."""
        if self.steps and self.moving is None and not any(step.get("pos") for step in self.steps) \
                and self.columns != getattr(self, "_laid_out_for", None):
            self.rebuild()
            self.view.fit()
        self._laid_out_for = self.columns

    # -- moving a card anywhere: nothing is rebuilt, the card just moves and the arrows follow
    def start_move(self, card, mouse):
        if self.running or card.index >= len(self.proxies):
            return
        proxy = self.proxies[card.index]
        self.moving = (card, QPointF(mouse), proxy.pos())
        proxy.setZValue(10)
        self.flow.refresh()

    def move_card(self, mouse):
        if self.moving is None:
            return
        card, start_mouse, start_pos = self.moving
        zoom = max(self.view.zoom(), 0.01)
        x = start_pos.x() + (mouse.x() - start_mouse.x()) / zoom
        y = start_pos.y() + (mouse.y() - start_mouse.y()) / zoom
        self.proxies[card.index].setPos(x, y)
        self.place_extras()
        self.flow.refresh()
        self._auto_scroll(mouse)

    def _auto_scroll(self, mouse):
        """Near an edge of the canvas while moving a card: scroll that way."""
        try:
            area = self.view.viewport()
            corner = area.mapToGlobal(QPoint(0, 0))
            for bar, value, low, size in ((self.view.horizontalScrollBar(), mouse.x(), corner.x(), area.width()),
                                          (self.view.verticalScrollBar(), mouse.y(), corner.y(), area.height())):
                if value < low + 40:
                    bar.setValue(bar.value() - 20)
                elif value > low + size - 40:
                    bar.setValue(bar.value() + 20)
        except Exception:
            pass

    def end_move(self):
        if self.moving is None:
            return
        card, _, start_pos = self.moving
        self.moving = None
        proxy = self.proxies[card.index]
        proxy.setZValue(1)
        pos = proxy.pos()
        if abs(pos.x() - start_pos.x()) + abs(pos.y() - start_pos.y()) > 3:   # really moved, not a click
            self.steps[card.index]["pos"] = [round(pos.x()), round(pos.y())]
            self.changed()
            self.set_status("Moved. Save to keep it there, or ⟲ Tidy to put the cards back in rows.")
        self._grow_canvas()

    # -- save and run
    def save(self):
        label, result = self.app.brain.save_routine(self.title.text(), self.steps, old_name=self.name or None)
        if not label:
            self.set_status(result)
            return False
        self.name, self.steps, self.dirty = label, R.steps_of(result), False
        self.title.setText(label)
        self.save_button.setText("Saved ✓")
        self.rebuild()
        self.refresh_list(select=label)
        self.set_status(f"Saved. Say “{label.lower()}” or press Run.")
        return True

    def run(self):
        if (self.dirty or not self.name) and not self.save():
            return
        for card in self.cards:
            card.set_status("")
        self.app.brain.run_routine(self.name)
        self.set_status(f"Running {self.name}…")

    def set_status(self, text):
        self.status.setText(text)

    # -- events from the brain, while a routine runs or after a voice command
    def on_routine(self, data):
        event, name = data.get("event"), data.get("name", "")
        if event == "open":
            self.open_on(name)
        elif event == "saved":
            self.refresh_list(select=self.name)
            if name and name == self.name and not self.dirty:
                self.load(name)
        elif event == "start":
            if name != self.name and self.dirty:       # don't throw away what you're editing
                self.set_status(f"Running {name}… (save your changes here to follow it)")
                return
            if name != self.name or not self.dirty:
                self.load(name)
            for card in self.cards:
                card.set_status("")
            self.running = True
            self.set_status(f"Running {name}…")
            self.show_quietly()
        elif event == "step" and name == self.name:
            index = data.get("index", -1)
            if 0 <= index < len(self.cards):
                self.cards[index].set_status(data.get("status", ""), data.get("text", ""))
                if data.get("status") == "running":
                    self.view.ensureVisible(self.proxies[index], 80, 40)
        elif event == "end" and name == self.name:
            self.running = False
            self.set_status(f"{name} stopped." if data.get("stopped") else f"{name} finished ✓")

    def open_on(self, name=""):
        table = self.app.brain.routines()
        if name and name in table:
            self.load(name)
        elif name:
            self.new_routine(name)
        elif table and not self.name:
            self.load(sorted(table)[0])
        elif not table:
            self.new_routine()
        self.show()
        self.raise_()
        self.activateWindow()

    def show_quietly(self):
        """While a routine runs, show progress without taking the keyboard from what it opened."""
        if not self.isVisible():
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            self.show()
