"""CMSIS-DAP v1 proxy (WIP).

Bridges a virtual HID CMSIS-DAP device to the simulator debug TCP server.
This is the user-mode side of the USB pipeline.
"""

from __future__ import annotations

import argparse
import logging
import socket
import threading
import time
from typing import Optional

from .dap_constants import (
    BYTE_MASK,
    CAPABILITY_SWD,
    CMD_DAP_CONNECT,
    CMD_DAP_DELAY,
    CMD_DAP_DISCONNECT,
    CMD_DAP_INFO,
    CMD_DAP_JTAG_CONFIGURE,
    CMD_DAP_RESET_TARGET,
    CMD_DAP_SWD_CONFIGURE,
    CMD_DAP_SWJ_SEQUENCE,
    CMD_DAP_SWO_TRANSPORT,
    CMD_DAP_TRANSFER,
    CMD_DAP_TRANSFER_BLOCK,
    CMD_DAP_TRANSFER_CONFIGURE,
    CMD_DAP_WRITE_ABORT,
    DAP_ERROR,
    DAP_OK,
    DAP_PACKET_SIZE,
    DAP_TRANSFER_ERROR,
    DAP_TRANSFER_FAULT,
    DAP_TRANSFER_OK,
    DHCSR_ADDR,
    INFO_CAPABILITIES,
    INFO_PACKET_COUNT,
    INFO_PACKET_SIZE,
    INFO_PRODUCT_FIRMWARE_VERSION,
    INFO_PRODUCT_NAME,
    INFO_PROTOCOL_VERSION,
    INFO_SERIAL_NUMBER,
    INFO_TARGET_BOARD_NAME,
    INFO_TARGET_BOARD_VENDOR,
    INFO_TARGET_DEVICE_NAME,
    INFO_TARGET_DEVICE_VENDOR,
    INFO_VENDOR_NAME,
    REQ_A2,
    REQ_A3,
    REQ_TIME_STAMP,
    REQ_APnDP,
    REQ_RnW,
)
from .debug_client import DebugClient
from .hid_bridge import HidBridge
from .register_file import DebugRegisterFile, TransferConfig


def _pad_packet(payload: bytes, packet_size: int) -> bytes:
    if len(payload) > packet_size:
        raise ValueError("DAP payload exceeds packet size")
    return payload + bytes(packet_size - len(payload))


def _recv_exact(sock: socket.socket, size: int) -> bytes:
    chunks: list[bytes] = []
    remaining = size
    while remaining > 0:
        chunk = sock.recv(remaining)
        if not chunk:
            return b""
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


class CmsisDapEmulator:
    def __init__(
        self,
        board_name: str,
        debug_client: Optional[DebugClient],
        packet_size: int = DAP_PACKET_SIZE,
    ) -> None:
        self.board_name = board_name
        self.debug_client = debug_client
        self.packet_size = packet_size
        self.packet_count = 1
        self.connected_port = 0
        self.transfer_config = TransferConfig()
        self._dp_select = 0
        self._dp_ctrl_stat = 0
        self._dp_rdbuff = 0
        self._ap_csw = 0x00000002  # 32-bit, no auto-inc by default
        self._ap_tar = 0
        self._ap_idr = 0x24770011  # Minimal MEM-AP IDR
        self._debug_regs = DebugRegisterFile(debug_client, board_name)
        self._run_thread: Optional[threading.Thread] = None
        self._run_active = False
        self._run_lock = threading.Lock()

        self.vendor_name = "VirtualBoard"
        self.product_name = "Virtual CMSIS-DAP"
        self.serial_number = "0001"
        self.protocol_version = "2.1.0"
        self.firmware_version = "0.1"

    def handle_packet(self, packet: bytes) -> bytes:
        if not packet:
            return _pad_packet(bytes([DAP_ERROR]), self.packet_size)

        cmd = packet[0]
        handlers = {
            CMD_DAP_INFO: self._cmd_info,
            CMD_DAP_CONNECT: self._cmd_connect,
            CMD_DAP_DISCONNECT: self._cmd_disconnect,
            CMD_DAP_RESET_TARGET: self._cmd_reset_target,
            CMD_DAP_TRANSFER_CONFIGURE: self._cmd_transfer_configure,
            CMD_DAP_TRANSFER: self._cmd_transfer,
            CMD_DAP_TRANSFER_BLOCK: self._cmd_transfer_block,
            CMD_DAP_WRITE_ABORT: self._cmd_write_abort,
            CMD_DAP_SWJ_SEQUENCE: self._cmd_swj_sequence,
            CMD_DAP_SWD_CONFIGURE: self._cmd_swd_configure,
            CMD_DAP_JTAG_CONFIGURE: self._cmd_jtag_configure,
            CMD_DAP_SWO_TRANSPORT: self._cmd_swo_transport,
            CMD_DAP_DELAY: self._cmd_delay,
        }

        handler = handlers.get(cmd, self._cmd_not_implemented)
        response = handler(packet)
        return _pad_packet(response, self.packet_size)

    def _cmd_not_implemented(self, _packet: bytes) -> bytes:
        return bytes([DAP_ERROR])

    def _cmd_info(self, packet: bytes) -> bytes:
        if len(packet) < 2:
            return bytes([CMD_DAP_INFO, 0])
        info_id = packet[1]
        info = self._info_payload(info_id)
        return bytes([CMD_DAP_INFO, len(info)]) + info

    def _info_payload(self, info_id: int) -> bytes:
        strings = {
            INFO_VENDOR_NAME: self.vendor_name,
            INFO_PRODUCT_NAME: self.product_name,
            INFO_SERIAL_NUMBER: self.serial_number,
            INFO_PROTOCOL_VERSION: self.protocol_version,
            INFO_TARGET_DEVICE_VENDOR: "Virtual",
            INFO_TARGET_DEVICE_NAME: self.board_name,
            INFO_TARGET_BOARD_VENDOR: "VirtualBoard",
            INFO_TARGET_BOARD_NAME: self.board_name,
            INFO_PRODUCT_FIRMWARE_VERSION: self.firmware_version,
        }
        if info_id in strings:
            return self._string(strings[info_id])
        numbers = {
            INFO_CAPABILITIES: bytes([CAPABILITY_SWD]),
            INFO_PACKET_COUNT: bytes([self.packet_count & BYTE_MASK]),
            INFO_PACKET_SIZE: self.packet_size.to_bytes(2, "little"),
        }
        return numbers.get(info_id, b"")

    def _string(self, value: str) -> bytes:
        return (value + "\x00").encode("utf-8")

    def _cmd_connect(self, packet: bytes) -> bytes:
        port = packet[1] if len(packet) > 1 else 0
        if port in (0, 1):
            self.connected_port = 1
            return bytes([CMD_DAP_CONNECT, 1])
        self.connected_port = 0
        return bytes([CMD_DAP_CONNECT, 0])

    def _cmd_disconnect(self, _packet: bytes) -> bytes:
        self.connected_port = 0
        self._stop_run_loop()
        return bytes([CMD_DAP_DISCONNECT, DAP_OK])

    def _cmd_transfer_configure(self, packet: bytes) -> bytes:
        if len(packet) >= 4:
            self.transfer_config.idle_cycles = packet[1]
            self.transfer_config.retry_count = packet[2]
            self.transfer_config.match_retry = packet[3]
        return bytes([CMD_DAP_TRANSFER_CONFIGURE, DAP_OK])

    def _cmd_write_abort(self, _packet: bytes) -> bytes:
        return bytes([CMD_DAP_WRITE_ABORT, DAP_OK])

    def _cmd_swj_sequence(self, _packet: bytes) -> bytes:
        return bytes([CMD_DAP_SWJ_SEQUENCE, DAP_OK])

    def _cmd_swd_configure(self, _packet: bytes) -> bytes:
        return bytes([CMD_DAP_SWD_CONFIGURE, DAP_OK])

    def _cmd_jtag_configure(self, _packet: bytes) -> bytes:
        # JTAG not supported (SWD only)
        return bytes([CMD_DAP_JTAG_CONFIGURE, DAP_ERROR])

    def _cmd_swo_transport(self, _packet: bytes) -> bytes:
        return bytes([CMD_DAP_SWO_TRANSPORT, DAP_ERROR])

    def _cmd_delay(self, _packet: bytes) -> bytes:
        return bytes([CMD_DAP_DELAY, DAP_OK])

    def _cmd_reset_target(self, _packet: bytes) -> bytes:
        if self.debug_client:
            try:
                self.debug_client.reset()
            except Exception as exc:  # pylint: disable=broad-exception-caught
                logging.warning("Reset failed: %s", exc)
                return bytes([CMD_DAP_RESET_TARGET, DAP_ERROR, 0])
        return bytes([CMD_DAP_RESET_TARGET, DAP_OK, 0])

    def _transfer_one(
        self, request: int, packet: bytes, offset: int
    ) -> tuple[int, int | None, int]:
        """Run one register access: (status, value read or None, next offset)."""
        if request & REQ_TIME_STAMP:
            return DAP_TRANSFER_ERROR, None, offset
        is_ap = bool(request & REQ_APnDP)
        reg_addr = (((request & REQ_A2) >> 2) | ((request & REQ_A3) >> 2)) * 4
        try:
            if request & REQ_RnW:
                return DAP_TRANSFER_OK, self._transfer_read(is_ap, reg_addr), offset
            if offset + 4 > len(packet):
                return DAP_TRANSFER_ERROR, None, offset
            value = int.from_bytes(packet[offset : offset + 4], "little")
            self._transfer_write(is_ap, reg_addr, value)
            return DAP_TRANSFER_OK, None, offset + 4
        except Exception as exc:  # pylint: disable=broad-exception-caught
            logging.warning("Transfer failed: %s", exc)
            return DAP_TRANSFER_FAULT, None, offset

    def _cmd_transfer(self, packet: bytes) -> bytes:
        if len(packet) < 3 or packet[0] != CMD_DAP_TRANSFER:
            return bytes([CMD_DAP_TRANSFER, 0, DAP_TRANSFER_ERROR])
        offset, executed, status = 3, 0, DAP_TRANSFER_OK
        responses: list[int] = []
        for _ in range(packet[2]):
            if offset >= len(packet):
                status = DAP_TRANSFER_ERROR
                break
            status, value, offset = self._transfer_one(
                packet[offset], packet, offset + 1
            )
            if status != DAP_TRANSFER_OK:
                break
            responses.extend([] if value is None else [value])
            executed += 1
        header = bytes([CMD_DAP_TRANSFER, executed & BYTE_MASK, status & BYTE_MASK])
        return header + b"".join(v.to_bytes(4, "little") for v in responses)

    def _cmd_transfer_block(self, packet: bytes) -> bytes:
        if len(packet) < 5 or packet[0] != CMD_DAP_TRANSFER_BLOCK:
            return bytes([CMD_DAP_TRANSFER_BLOCK, 0, 0, DAP_TRANSFER_ERROR])
        request, offset, executed = packet[4], 5, 0
        count = int.from_bytes(packet[2:4], "little")
        status = DAP_TRANSFER_OK
        if request & REQ_TIME_STAMP:
            status, count = DAP_TRANSFER_ERROR, 0
        responses: list[int] = []
        for _ in range(count):
            status, value, offset = self._transfer_one(request, packet, offset)
            if status != DAP_TRANSFER_OK:
                break
            responses.extend([] if value is None else [value])
            executed += 1
        header = bytes([CMD_DAP_TRANSFER_BLOCK]) + executed.to_bytes(2, "little")
        header += bytes([status & BYTE_MASK])
        return header + b"".join(v.to_bytes(4, "little") for v in responses)

    def _transfer_read(self, is_ap: bool, reg_addr: int) -> int:
        if is_ap:
            value = self._ap_read(reg_addr)
        else:
            value = self._dp_read(reg_addr)
        self._dp_rdbuff = value
        return value & 0xFFFFFFFF

    def _transfer_write(self, is_ap: bool, reg_addr: int, value: int) -> None:
        if is_ap:
            self._ap_write(reg_addr, value)
        else:
            self._dp_write(reg_addr, value)

    def _dp_read(self, reg_addr: int) -> int:
        dp_addr = self._dp_reg_addr(reg_addr)
        if dp_addr == 0x00:
            return 0x2BA01477  # IDCODE (generic)
        if dp_addr == 0x04:
            return self._dp_ctrl_stat
        if dp_addr == 0x08:
            return self._dp_select
        if dp_addr == 0x0C:
            return self._dp_rdbuff
        return 0

    def _dp_write(self, reg_addr: int, value: int) -> None:
        dp_addr = self._dp_reg_addr(reg_addr)
        if dp_addr == 0x04:
            self._dp_ctrl_stat = value & 0xFFFFFFFF
        elif dp_addr == 0x08:
            self._dp_select = value & 0xFFFFFFFF

    def _ap_read(self, reg_addr: int) -> int:
        ap_addr = self._ap_reg_addr(reg_addr)
        if ap_addr == 0x00:
            return self._ap_csw
        if ap_addr == 0x04:
            return self._ap_tar
        if ap_addr == 0x0C:
            return self._read_mem_ap()
        if ap_addr == 0xFC:
            return self._ap_idr
        return 0

    def _ap_write(self, reg_addr: int, value: int) -> None:
        ap_addr = self._ap_reg_addr(reg_addr)
        if ap_addr == 0x00:
            self._ap_csw = value & 0xFFFFFFFF
        elif ap_addr == 0x04:
            self._ap_tar = value & 0xFFFFFFFF
        elif ap_addr == 0x0C:
            self._write_mem_ap(value)

    def _dp_reg_addr(self, reg_addr: int) -> int:
        dp_bank = self._dp_select & 0xF
        return (dp_bank << 4) | (reg_addr & 0xC)

    def _ap_reg_addr(self, reg_addr: int) -> int:
        ap_bank = (self._dp_select >> 4) & 0xF
        return (ap_bank << 4) | (reg_addr & 0xC)

    def _csw_size(self) -> int:
        size = self._ap_csw & 0x7
        if size == 0:
            return 1
        if size == 1:
            return 2
        if size == 2:
            return 4
        return 4

    def _csw_autoinc(self) -> bool:
        inc = (self._ap_csw >> 4) & 0x3
        return inc in (1, 2)

    def _read_mem_ap(self) -> int:
        size = self._csw_size()
        address = self._ap_tar
        value = self._read_target_memory(address, size)
        if self._csw_autoinc():
            self._ap_tar = (self._ap_tar + size) & 0xFFFFFFFF
        return value

    def _write_mem_ap(self, value: int) -> None:
        size = self._csw_size()
        address = self._ap_tar
        self._write_target_memory(address, size, value)
        if self._csw_autoinc():
            self._ap_tar = (self._ap_tar + size) & 0xFFFFFFFF

    def _read_target_memory(self, address: int, size: int) -> int:
        if self._is_debug_addr(address):
            return self._debug_regs.read(address, size)
        if self.debug_client is None:
            return 0
        data = self.debug_client.read_mem(address, size)
        return int.from_bytes(data, "little") if data else 0

    def _write_target_memory(self, address: int, size: int, value: int) -> None:
        if self._is_debug_addr(address):
            self._debug_regs.write(address, size, value)
            if address == DHCSR_ADDR:
                self._sync_run_state()
            return
        if self.debug_client is None:
            return
        data = value.to_bytes(4, "little")[:size]
        self.debug_client.write_mem(address, data)

    def _is_debug_addr(self, address: int) -> bool:
        return 0xE0000000 <= address <= 0xE00FFFFF

    def _sync_run_state(self) -> None:
        # Keep run loop aligned with DHCSR state.
        if self._debug_regs.is_halted():
            self._stop_run_loop()
        else:
            self._start_run_loop()

    def _start_run_loop(self) -> None:
        if self.debug_client is None:
            return
        with self._run_lock:
            if self._run_active:
                return
            self._run_active = True
            self._run_thread = threading.Thread(target=self._run_loop, daemon=True)
            self._run_thread.start()

    def _stop_run_loop(self) -> None:
        with self._run_lock:
            self._run_active = False

    def _run_loop(self) -> None:
        while True:
            with self._run_lock:
                if not self._run_active:
                    break
            if self.debug_client is None:
                break
            try:
                result = self.debug_client.step()
            except Exception as exc:  # pylint: disable=broad-exception-caught
                logging.warning("Run loop stopped: %s", exc)
                self._debug_regs.set_halted(True)
                self._stop_run_loop()
                break
            reason = result.get("reason")
            if reason and reason != "step":
                self._debug_regs.set_halted(True)
                self._stop_run_loop()
                break
            time.sleep(0)


def _serve_bridge(args: argparse.Namespace, emulator: CmsisDapEmulator) -> int:
    """Serve the Windows virtual HID bridge until it closes."""
    bridge = HidBridge(args.bridge_path, args.packet_size)
    try:
        bridge.open()
        logging.info("Connected to bridge %s", args.bridge_path)
        for data in iter(bridge.read_packet, b""):
            bridge.write_packet(emulator.handle_packet(data))
    finally:
        bridge.close()
    return 0


def _serve_driver(conn: socket.socket, args: argparse.Namespace, emulator) -> None:
    """Answer DAP packets from one connected driver until it disconnects."""
    with conn:
        while data := _recv_exact(conn, args.packet_size):
            conn.sendall(emulator.handle_packet(data))


def _serve_tcp(args: argparse.Namespace, emulator: CmsisDapEmulator) -> int:
    with socket.create_server((args.listen_host, args.listen_port)) as server:
        logging.info(
            "Listening for driver on %s:%d", args.listen_host, args.listen_port
        )
        while True:
            conn, addr = server.accept()
            logging.info("Driver connected from %s:%d", addr[0], addr[1])
            _serve_driver(conn, args, emulator)
            logging.info("Driver disconnected")


def run_proxy(args: argparse.Namespace) -> int:
    debug_client = None
    if not args.no_debug_server:
        debug_client = DebugClient(args.debug_host, args.debug_port)
    emulator = CmsisDapEmulator(
        board_name=args.board,
        debug_client=debug_client,
        packet_size=args.packet_size,
    )
    if args.bridge:
        return _serve_bridge(args, emulator)
    return _serve_tcp(args, emulator)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="CMSIS-DAP v1 proxy (WIP)")
    parser.add_argument("--board", required=True, help="Board name (for DAP_Info)")
    parser.add_argument("--listen-host", default="127.0.0.1", help="Proxy listen host")
    parser.add_argument("--listen-port", type=int, default=7230)
    parser.add_argument("--packet-size", type=int, default=DAP_PACKET_SIZE)
    parser.add_argument(
        "--bridge",
        action="store_true",
        help="Use Windows bridge device instead of TCP",
    )
    parser.add_argument(
        "--bridge-path",
        default="\\\\.\\CmsisDapBridge",
        help="Bridge device path",
    )
    parser.add_argument(
        "--debug-host", default="127.0.0.1", help="Simulator debug server host"
    )
    parser.add_argument("--debug-port", type=int, default=3333)
    parser.add_argument(
        "--no-debug-server",
        action="store_true",
        help="Run without connecting to the simulator debug server",
    )
    return parser.parse_args()


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = parse_args()
    return run_proxy(args)


if __name__ == "__main__":
    raise SystemExit(main())
