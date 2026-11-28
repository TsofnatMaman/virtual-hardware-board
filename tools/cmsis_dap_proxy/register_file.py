"""Cortex-M debug registers (DHCSR, DCRSR, FPB, ...) behind the DAP memory access port."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .dap_constants import (
    CPUID_ADDR,
    CPUID_CORTEX_M0_PLUS,
    CPUID_CORTEX_M4,
    DBGKEY,
    DBGKEY_SHIFT,
    DCRDR_ADDR,
    DCRSR_ADDR,
    DCRSR_REGSEL_MASK,
    DCRSR_WRITE,
    DEMCR_ADDR,
    DHCSR_ADDR,
    DHCSR_CONTROL_MASK,
    FP_COMP_ADDR_MASK,
    FP_COMP_BASE,
    FP_COMP_STRIDE,
    FP_CTRL_ADDR,
    FP_REMAP_ADDR,
    FPB_COMPARATORS,
    FPB_NUM_CODE_MASK,
    FPB_NUM_CODE_SHIFT,
    LAST_CORE_REGISTER,
    MSP_SELECTOR,
    S_HALT,
    S_REGRDY,
    SP_REGISTER,
    WORD_MASK,
)
from .debug_client import DebugClient


@dataclass
class TransferConfig:
    idle_cycles: int = 0
    retry_count: int = 0
    match_retry: int = 0


class DebugRegisterFile:
    """Minimal emulation of Cortex-M debug registers for Keil."""

    def __init__(self, debug_client: Optional[DebugClient], board_name: str) -> None:
        self._client = debug_client
        self._board_name = board_name
        self._dhcsr = 0
        self._dcrsr = 0
        self._dcrdr = 0
        self._demcr = 0
        self._halted = False
        self._debug_enabled = False

        self._fpb_enabled = False
        self._fpb_num = FPB_COMPARATORS
        self._fpb_comp: list[int | None] = [None] * self._fpb_num
        self._fpb_comp_raw: list[int] = [0] * self._fpb_num
        self._fpb_remap = 0

    def read(self, address: int, size: int) -> int:
        readers = {
            CPUID_ADDR: self._cpuid,
            DHCSR_ADDR: self._read_dhcsr,
            DCRSR_ADDR: lambda: self._dcrsr,
            DCRDR_ADDR: lambda: self._dcrdr,
            DEMCR_ADDR: lambda: self._demcr,
            FP_CTRL_ADDR: self._read_fpb_ctrl,
            FP_REMAP_ADDR: lambda: self._fpb_remap,
        }
        if address in readers:
            return readers[address]()
        if FP_COMP_BASE <= address < FP_COMP_BASE + FP_COMP_STRIDE * self._fpb_num:
            return self._fpb_comp_raw[(address - FP_COMP_BASE) // FP_COMP_STRIDE]
        return 0  # other SCS addresses read as zero

    def write(self, address: int, size: int, value: int) -> None:
        if address == DHCSR_ADDR:
            self._write_dhcsr(value)
            return
        if address == DCRSR_ADDR:
            self._write_dcrsr(value)
            return
        if address == DCRDR_ADDR:
            self._dcrdr = value & WORD_MASK
            return
        if address == DEMCR_ADDR:
            self._demcr = value & WORD_MASK
            return
        if address == FP_CTRL_ADDR:
            self._fpb_enabled = bool(value & 1)
            return
        if address == FP_REMAP_ADDR:
            self._fpb_remap = value & WORD_MASK
            return
        if FP_COMP_BASE <= address < FP_COMP_BASE + FP_COMP_STRIDE * self._fpb_num:
            idx = (address - FP_COMP_BASE) // FP_COMP_STRIDE
            self._write_fpb_comp(idx, value)
            return
        # Ignore unknown debug regs

    def set_halted(self, halted: bool) -> None:
        self._halted = halted

    def is_halted(self) -> bool:
        return self._halted

    def _cpuid(self) -> int:
        # Default to Cortex-M4 if unknown; refine later per board.
        if self._board_name.lower().startswith("stm32c031"):
            # Cortex-M0+ (approximate)
            return CPUID_CORTEX_M0_PLUS
        return CPUID_CORTEX_M4

    def _read_dhcsr(self) -> int:
        value = 0
        if self._debug_enabled:
            value |= 1 << 0  # C_DEBUGEN
        if self._halted:
            value |= S_HALT
        value |= S_REGRDY  # always ready
        return value

    def _write_dhcsr(self, value: int) -> None:
        if (value >> DBGKEY_SHIFT) != DBGKEY:
            return
        control = value & DHCSR_CONTROL_MASK
        self._debug_enabled = bool(control & (1 << 0))
        halt = bool(control & (1 << 1))
        step = bool(control & (1 << 2))

        if self._client is None:
            self._halted = halt or step
            return

        if step:
            self._client.step()
            self._halted = True
            return

        if halt:
            self._client.halt()
            self._halted = True
            return

        # Run/resume
        self._halted = False

    def _write_dcrsr(self, value: int) -> None:
        self._dcrsr = value & WORD_MASK
        regsel = value & DCRSR_REGSEL_MASK
        reg_write = bool(value & DCRSR_WRITE)

        if self._client is None:
            return

        if reg_write:
            self._write_core_reg(regsel, self._dcrdr)
        else:
            self._dcrdr = self._read_core_reg(regsel)

    def _read_core_reg(self, regsel: int) -> int:
        if self._client is None:
            return 0
        if 0 <= regsel <= LAST_CORE_REGISTER:
            return self._client.read_reg(regsel)
        if regsel == MSP_SELECTOR:
            # MSP - approximate with SP
            return self._client.read_reg(SP_REGISTER)
        return 0

    def _write_core_reg(self, regsel: int, value: int) -> None:
        if self._client is None:
            return
        if 0 <= regsel <= LAST_CORE_REGISTER:
            self._client.write_reg(regsel, value)
            return
        # Ignore unsupported special registers for now.

    def _read_fpb_ctrl(self) -> int:
        num_code = (self._fpb_num & FPB_NUM_CODE_MASK) << FPB_NUM_CODE_SHIFT
        return num_code | (1 if self._fpb_enabled else 0)

    def _write_fpb_comp(self, idx: int, value: int) -> None:
        if idx >= self._fpb_num:
            return
        self._fpb_comp_raw[idx] = value & WORD_MASK
        enable = bool(value & 1)
        addr = value & FP_COMP_ADDR_MASK
        old_addr = self._fpb_comp[idx]
        if self._client is None:
            self._fpb_comp[idx] = addr if enable else None
            return
        if old_addr is not None and (not enable or old_addr != addr):
            self._client.clear_breakpoint(old_addr)
        if enable:
            self._client.set_breakpoint(addr)
            self._fpb_comp[idx] = addr
        else:
            self._fpb_comp[idx] = None
