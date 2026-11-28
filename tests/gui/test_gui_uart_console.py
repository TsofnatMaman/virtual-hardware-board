"""The UART terminal docked in the simulator window (offscreen Qt)."""

from __future__ import annotations

from pathlib import Path

import pytest

from simulator.core.uart import uarts_of
from simulator_gui.backend import BoardBackend
from simulator_gui.config import load_gui_config
from simulator_gui.controller import SimulationController
from simulator_gui.registry import default_registry
from simulator_gui.view.main_window import MainWindow
from simulator_gui.view.uart_console import (
    LINE_ENDINGS,
    MAX_LINES,
    UartConsole,
    printable,
)

GUI_BOARDS = Path(__file__).resolve().parents[2] / "simulator_gui" / "boards"


class FakePort:
    """Stands in for a UART: records what the console sends, lets a test transmit."""

    def __init__(self):
        self.listeners = []
        self.received = bytearray()

    def subscribe_tx(self, listener) -> None:
        self.listeners.append(listener)

    def feed(self, data: bytes) -> None:
        self.received.extend(data)

    def transmit(self, text: str) -> None:
        for byte in text.encode("latin-1"):
            for listener in self.listeners:
                listener(byte)


@pytest.fixture(name="ports")
def fixture_ports():
    return {"UART0": FakePort(), "UART1": FakePort()}


@pytest.fixture(name="console")
def fixture_console(qapp, ports):
    widget = UartConsole(ports)
    yield widget
    widget.deleteLater()


def test_transmitted_text_appears_after_a_refresh(console, ports):
    ports["UART0"].transmit("Hello\r\nworld")
    assert console.screen_text("UART0") == ""  # shown in batches, not per byte
    console.flush()
    assert console.screen_text("UART0") == "Hello\nworld"


def test_carriage_returns_are_line_breaks():
    assert printable(b"a\r\nb\rc\n") == "a\nb\nc\n"


def test_each_uart_has_its_own_screen_and_the_first_output_selects_it(console, ports):
    ports["UART1"].transmit("one")
    console.flush()
    assert console.current == "UART1"
    ports["UART0"].transmit("zero")
    console.flush()
    assert console.current == "UART1"  # no jumping once something is shown
    assert console.screen_text("UART0") == "zero"
    assert console.screen_text("UART1") == "one"


def test_typed_text_goes_to_the_selected_uart_with_the_chosen_ending(console, ports):
    console._input.setText("go")
    console.send()
    assert bytes(ports["UART0"].received) == b"go\n"
    assert console._input.text() == ""
    console._selector.setCurrentIndex(1)
    console._ending.setCurrentText("CR+LF")
    console._input.setText("x")
    console._input.returnPressed.emit()  # the Enter key
    assert bytes(ports["UART1"].received) == b"x" + LINE_ENDINGS["CR+LF"].encode()
    assert bytes(ports["UART0"].received) == b"go\n"  # nothing leaked to UART0


def test_no_ending_sends_the_text_alone(console, ports):
    console._ending.setCurrentText("no ending")
    console._input.setText("é€")  # characters beyond one byte are replaced, not fatal
    console.send()
    assert bytes(ports["UART0"].received) == b"\xe9?"


def test_clear_empties_the_selected_screen_only(console, ports):
    ports["UART0"].transmit("a")
    ports["UART1"].transmit("b")
    console.flush()
    console._clear_button.click()
    assert console.screen_text("UART0") == ""
    assert console.screen_text("UART1") == "b"


def test_prompt_names_the_selected_uart_and_selector_hides_for_one_uart(qapp):
    one = UartConsole({"USART1": FakePort()})
    assert "USART1" in one._input.placeholderText()
    assert one._selector.isHidden()
    many = UartConsole({"A": FakePort(), "B": FakePort()})
    many._selector.setCurrentIndex(1)
    assert "B" in many._input.placeholderText()


def test_old_lines_scroll_away(console, ports):
    ports["UART0"].transmit("line\n" * (MAX_LINES + 500))
    console.flush()
    assert console.screen_text("UART0").count("\n") <= MAX_LINES


def build_window(board):
    cfg = load_gui_config(GUI_BOARDS / "tm4c123.yaml")
    instances = [default_registry().create(c) for c in cfg.components]
    controller = SimulationController(
        BoardBackend(board), [i.controller for i in instances]
    )
    return MainWindow(controller, cfg, instances, tick_ms=1000)


def test_window_shows_the_firmware_output_in_a_dock(qapp, booted_board):
    board = booted_board()
    window = build_window(board)
    window.add_uart_console(uarts_of(board))
    assert window._uart_console is not None
    board.peripherals["UART0"].write(0, 1, ord("K"))  # the firmware sends a byte
    window._uart_console.flush()
    assert window._uart_console.screen_text("UART0") == "K"


def test_window_without_uarts_has_no_console(qapp, booted_board):
    assert build_window(booted_board())._uart_console is None
