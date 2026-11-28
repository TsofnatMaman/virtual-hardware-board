"""GUI backend interfaces and adapters."""

from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass, field
from typing import ContextManager, Protocol

from simulator.interfaces.board import Board
from simulator.interfaces.cpu import CpuSnapshot


class SimulatorBackend(Protocol):
    """Minimal simulator backend required by the GUI."""

    @property
    def board_name(self) -> str: ...

    def step(self, cycles: int) -> None: ...

    def reset(self) -> None: ...

    def read(self, address: int, size: int) -> int: ...

    def write(self, address: int, size: int, value: int) -> None: ...

    def cpu_snapshot(self) -> CpuSnapshot: ...


@dataclass
class BoardBackend(SimulatorBackend):
    """Adapter that exposes a Board through the SimulatorBackend interface."""

    board: Board
    lock: ContextManager | None = None
    _guard: ContextManager = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._guard = self.lock if self.lock is not None else nullcontext()

    @property
    def board_name(self) -> str:
        return self.board.name

    def step(self, cycles: int) -> None:
        with self._guard:
            self.board.step(cycles)

    def reset(self) -> None:
        with self._guard:
            self.board.reset()

    def read(self, address: int, size: int) -> int:
        with self._guard:
            return self.board.read(address, size)

    def write(self, address: int, size: int, value: int) -> None:
        with self._guard:
            self.board.write(address, size, value)

    def cpu_snapshot(self) -> CpuSnapshot:
        with self._guard:
            return self.board.cpu.get_snapshot()
