"""A UART that sends bytes to the outside world and receives bytes from it.

One class serves every chip: the register layout (where the data and status registers
are, which status bits mean what) comes from the board's `uart` configuration.
Transmission is instantaneous, so firmware never waits; every other register (baud
rate, control, ...) simply stores what the firmware writes, as the real registers do.
"""

from __future__ import annotations

from collections import deque
from typing import Callable

from simulator.core.peripheral import BasePeripheral
from simulator.interfaces.board import Board
from simulator.utils.config_loader import UartLayout

BYTE_BITS = 8
BYTE_MASK = 0xFF
WORD_BYTES = 4

TxListener = Callable[[int], None]


class Uart(BasePeripheral):
    """Memory-mapped UART. `transmitted` collects what the firmware sent."""

    def __init__(self, layout: UartLayout, *, base_addr: int, name: str, size: int):
        super().__init__(name, size, base_addr)
        self._layout = layout
        self._registers: dict[int, int] = {}
        self._rx: deque[int] = deque()
        self._listeners: list[TxListener] = []
        self.transmitted = bytearray()

    def subscribe_tx(self, listener: TxListener) -> None:
        """Call `listener(byte)` for every byte the firmware transmits."""
        self._listeners.append(listener)

    def feed(self, data: bytes) -> None:
        """Make `data` available to the firmware as received bytes."""
        self._rx.extend(data)

    def reset(self) -> None:
        self._registers.clear()
        self._rx.clear()
        self.transmitted.clear()

    def write(self, offset: int, size: int, value: int) -> None:
        word, lane = offset - offset % WORD_BYTES, offset % WORD_BYTES
        value = (value & (2 ** (BYTE_BITS * size) - 1)) << (BYTE_BITS * lane)
        if word == self._layout.tx_data:
            self._transmit(value >> (BYTE_BITS * lane) & BYTE_MASK)
        elif word != self._layout.status:
            self._registers[word] = value

    def read(self, offset: int, size: int) -> int:
        word, lane = offset - offset % WORD_BYTES, offset % WORD_BYTES
        if word == self._layout.rx_data:
            value = self._rx.popleft() if self._rx else 0
        elif word == self._layout.status:
            value = self._status()
        else:
            value = self._registers.get(word, 0)
        return value >> (BYTE_BITS * lane) & (2 ** (BYTE_BITS * size) - 1)

    def _status(self) -> int:
        layout = self._layout
        flags = layout.status_rx_data if self._rx else layout.status_rx_empty
        return layout.status_tx_idle | flags

    def _transmit(self, byte: int) -> None:
        self.transmitted.append(byte)
        for listener in self._listeners:
            listener(byte)


def uarts_of(board: Board) -> dict[str, Uart]:
    """The UARTs of `board` by name (empty if the chip has none)."""
    return {n: p for n, p in board.peripherals.items() if isinstance(p, Uart)}
