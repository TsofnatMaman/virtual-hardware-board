"""A terminal inside the simulator window: what the firmware sends over a UART, and a
box to type bytes back to it."""

from __future__ import annotations

from collections import deque
from typing import Mapping, Protocol

from PySide6 import QtCore, QtGui, QtWidgets

BYTE_ENCODING = "latin-1"  # one byte is one character, whatever the firmware sends
REFRESH_MS = 40  # received bytes are shown in batches: firmware can send very fast
MAX_LINES = 2000  # older lines scroll away
LINE_ENDINGS = {"Enter sends: LF": "\n", "CR+LF": "\r\n", "CR": "\r", "no ending": ""}
FONT_POINT_SIZE = 10
MARGIN = 4
STYLE = """
#uartScreen { background: #0d1117; color: #c9d1d9; border: 1px solid #30363d;
              selection-background-color: #1f6feb; }
#uartInput { background: #161b22; color: #c9d1d9; border: 1px solid #30363d; padding: 3px; }
"""


class UartPort(Protocol):
    """What the console needs from a UART."""

    def subscribe_tx(self, listener) -> None: ...

    def feed(self, data: bytes) -> None: ...


def printable(data: bytes) -> str:
    """Text for the screen: CR+LF and lone CR are line breaks, other bytes as characters."""
    text = data.decode(BYTE_ENCODING).replace("\r\n", "\n").replace("\r", "\n")
    return text


class UartConsole(QtWidgets.QWidget):
    """One screen per UART, a selector, a send box and a clear button."""

    def __init__(
        self, ports: Mapping[str, UartPort], parent: QtWidgets.QWidget | None = None
    ):
        super().__init__(parent)
        self._names = list(ports)
        self._ports = dict(ports)
        self._pending: dict[str, deque[int]] = {n: deque() for n in self._names}
        self._used: set[str] = set()

        self._selector = QtWidgets.QComboBox()
        self._selector.addItems(self._names)
        self._selector.setVisible(len(self._names) > 1)
        self._clear_button = QtWidgets.QPushButton("Clear")
        self._ending = QtWidgets.QComboBox()
        self._ending.addItems(list(LINE_ENDINGS))
        self._screens = QtWidgets.QStackedWidget()
        self._edits = {name: self._new_screen() for name in self._names}
        for edit in self._edits.values():
            self._screens.addWidget(edit)
        self._input = QtWidgets.QLineEdit()
        self._input.setObjectName("uartInput")
        self._input.setFont(self._font())

        header = QtWidgets.QHBoxLayout()
        header.addWidget(QtWidgets.QLabel("UART"))
        header.addWidget(self._selector)
        header.addStretch(1)
        header.addWidget(self._clear_button)
        footer = QtWidgets.QHBoxLayout()
        footer.addWidget(self._input, 1)
        footer.addWidget(self._ending)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(MARGIN, MARGIN, MARGIN, MARGIN)
        layout.addLayout(header)
        layout.addWidget(self._screens, 1)
        layout.addLayout(footer)
        self.setStyleSheet(STYLE)

        for name, port in self._ports.items():
            port.subscribe_tx(self._pending[name].append)  # may run on another thread
        self._selector.currentIndexChanged.connect(self._screens.setCurrentIndex)
        self._selector.currentIndexChanged.connect(self._update_prompt)
        self._clear_button.clicked.connect(self.clear)
        self._input.returnPressed.connect(self.send)
        self._timer = QtCore.QTimer(self)
        self._timer.timeout.connect(self.flush)
        self._timer.start(REFRESH_MS)
        self._update_prompt()

    @staticmethod
    def _font() -> QtGui.QFont:
        font = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont)
        font.setPointSize(FONT_POINT_SIZE)
        return font

    def _new_screen(self) -> QtWidgets.QPlainTextEdit:
        screen = QtWidgets.QPlainTextEdit()
        screen.setObjectName("uartScreen")
        screen.setReadOnly(True)
        screen.setFont(self._font())
        screen.setMaximumBlockCount(MAX_LINES)
        return screen

    @property
    def current(self) -> str:
        return self._names[self._screens.currentIndex()]

    def screen_text(self, name: str) -> str:
        return self._edits[name].toPlainText()

    def flush(self) -> None:
        """Show the bytes received since the last call."""
        for name, queue in self._pending.items():
            if not queue:
                continue
            data = bytes(queue.popleft() for _ in range(len(queue)))
            self._show(name, printable(data))

    def _show(self, name: str, text: str) -> None:
        if not self._used and name != self.current:
            self._selector.setCurrentIndex(self._names.index(name))  # follow the output
        self._used.add(name)
        screen = self._edits[name]
        screen.moveCursor(QtGui.QTextCursor.MoveOperation.End)
        screen.insertPlainText(text)
        screen.verticalScrollBar().setValue(screen.verticalScrollBar().maximum())

    def send(self) -> None:
        """Send the typed text, plus the chosen line ending, to the selected UART."""
        text = self._input.text() + LINE_ENDINGS[self._ending.currentText()]
        self._ports[self.current].feed(text.encode(BYTE_ENCODING, errors="replace"))
        self._input.clear()

    def clear(self) -> None:
        self._edits[self.current].clear()

    def _update_prompt(self) -> None:
        self._input.setPlaceholderText(f"type here, Enter sends to {self.current}")
