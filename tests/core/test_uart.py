"""The UART peripheral, with the register layouts of the three supported chip families."""

import io

import pytest

from simulator.core.board import create_board
from simulator.core.uart import Uart
from simulator.debug.uart_console import echo_uart_output
from simulator.utils.config_loader import load_config

BASE = 0x1000
LAYOUT_BOARDS = {"tm4c123": "tm4c", "stm32f4": "stm32", "stm32c031": "stm32c031"}


def make_uart(config_key: str) -> Uart:
    cfg = load_config(config_key).uart
    return Uart(cfg.layout, base_addr=BASE, name="U", size=cfg.port_size)


@pytest.fixture(name="uart", params=sorted(set(LAYOUT_BOARDS.values())))
def fixture_uart(request):
    return make_uart(request.param)


def test_transmitted_bytes_are_collected_and_announced(uart):
    heard = []
    uart.subscribe_tx(heard.append)
    layout = uart._layout  # the register layout under test
    uart.write(layout.tx_data, 4, ord("H"))
    uart.write(layout.tx_data, 1, ord("i"))
    assert bytes(uart.transmitted) == b"Hi"
    assert heard == [ord("H"), ord("i")]


def test_only_the_low_byte_of_a_wide_write_is_sent(uart):
    uart.write(uart._layout.tx_data, 4, 0x12345641)
    assert bytes(uart.transmitted) == b"A"


def test_transmitter_is_always_ready_and_receiver_flags_follow_the_fifo(uart):
    layout = uart._layout
    idle = uart.read(layout.status, 4)
    assert idle & layout.status_tx_idle == layout.status_tx_idle
    assert idle & layout.status_rx_empty == layout.status_rx_empty
    uart.feed(b"xy")
    busy = uart.read(layout.status, 4)
    assert busy & layout.status_rx_data == layout.status_rx_data
    assert busy & layout.status_rx_empty == 0


def test_received_bytes_come_out_in_order_then_zero(uart):
    uart.feed(b"ab")
    layout = uart._layout
    assert [uart.read(layout.rx_data, 4) for _ in range(3)] == [ord("a"), ord("b"), 0]


def test_other_registers_keep_what_the_firmware_wrote(uart):
    offset = 0x40
    uart.write(offset, 4, 0xDEADBEEF)
    assert uart.read(offset, 4) == 0xDEADBEEF
    assert uart.read(offset, 1) == 0xEF  # byte access reads one lane
    assert uart.read(offset + 3, 1) == 0xDE


def test_writing_the_status_register_changes_nothing(uart):
    layout = uart._layout
    before = uart.read(layout.status, 4)
    uart.write(layout.status, 4, 0)
    assert uart.read(layout.status, 4) == before


def test_reset_forgets_everything(uart):
    layout = uart._layout
    uart.write(layout.tx_data, 1, 1)
    uart.feed(b"z")
    uart.write(0x40, 4, 5)
    uart.reset()
    assert bytes(uart.transmitted) == b"" and uart.read(0x40, 4) == 0
    assert uart.read(layout.rx_data, 4) == 0


@pytest.mark.parametrize("key", LAYOUT_BOARDS)
def test_every_board_has_uarts_reachable_through_its_address_space(key):
    board = create_board(key)
    cfg = board.config.uart
    assert cfg.ports and set(cfg.ports) <= set(board.peripherals)
    name, base = next(iter(cfg.ports.items()))
    board.write(base + cfg.layout.tx_data, 1, ord("!"))
    assert bytes(board.peripherals[name].transmitted) == b"!"
    assert board.read(base + cfg.layout.status, 4) & cfg.layout.status_tx_idle


def test_a_board_reset_clears_the_output():
    board = create_board("tm4c123")
    base = board.config.uart.ports["UART0"]
    board.write(base, 1, ord("a"))
    board.address_space.reset()
    assert bytes(board.peripherals["UART0"].transmitted) == b""


def test_the_terminal_echo_shows_what_every_uart_sends():
    board = create_board("stm32f4")
    out = io.StringIO()
    hooked = echo_uart_output(board, out)
    assert hooked == sorted(board.config.uart.ports)
    layout = board.config.uart.layout
    board.write(board.config.uart.ports["USART2"] + layout.tx_data, 1, ord("o"))
    board.write(board.config.uart.ports["USART1"] + layout.tx_data, 1, ord("k"))
    assert out.getvalue() == "ok"


def test_a_board_without_uarts_is_simply_not_hooked_up():
    class NoUart:
        peripherals: dict = {}

    assert echo_uart_output(NoUart(), io.StringIO()) == []
