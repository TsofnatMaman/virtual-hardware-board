"""Show what the firmware sends over its UARTs in the terminal that runs the simulator."""

from __future__ import annotations

import sys
from typing import TextIO

from simulator.core.uart import Uart
from simulator.interfaces.board import Board

BYTE_ENCODING = "latin-1"  # one byte is one character, whatever the firmware sends


def echo_uart_output(board: Board, stream: TextIO | None = None) -> list[str]:
    """Write every byte any UART of `board` transmits to `stream` (default: stdout).

    Returns the names of the UARTs that were hooked up (none if the chip has no UART).
    """
    out = stream if stream is not None else sys.stdout

    def show(byte: int) -> None:
        out.write(bytes([byte]).decode(BYTE_ENCODING))
        out.flush()

    uarts = {n: p for n, p in board.peripherals.items() if isinstance(p, Uart)}
    for uart in uarts.values():
        uart.subscribe_tx(show)
    return sorted(uarts)
