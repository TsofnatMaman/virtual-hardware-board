from __future__ import annotations

import runpy
from dataclasses import dataclass

from simulator.debug import gdb_server
from simulator.debug.gdb_server import GdbRemoteServer, GdbTarget


class DummySnapshotRegister:
    def __init__(self, name: str, value: int):
        self.name = name
        self.value = value


class DummySnapshot:
    def __init__(self, xpsr: int):
        self.registers = [DummySnapshotRegister("XPSR", xpsr)]


class DummyCPU:
    def __init__(self):
        self.regs = {idx: 0 for idx in range(16)}
        self.regs[15] = 0x1001

    def get_register(self, index: int) -> int:
        return self.regs[index]

    def set_register(self, index: int, value: int) -> None:
        self.regs[index] = value

    def get_snapshot(self):
        return DummySnapshot(0x01000000)


class DummyFlash:
    def __init__(self):
        self.loaded = b""
        self.base = 0x00000000
        self.size = 0x00001000

    def load_image(self, image: bytes) -> None:
        self.loaded = image

    def contains(self, address: int) -> bool:
        return self.base <= address < self.base + self.size

    def program(self, address: int, data: bytes) -> None:
        self.programmed = (address, data)


class DummyAddressSpace:
    def __init__(self):
        self.flash = DummyFlash()


class DummyBoard:
    def __init__(self):
        self.cpu = DummyCPU()
        self.memory = {}
        self.steps = 0
        self.address_space = DummyAddressSpace()
        self.reset_calls = 0

    def read(self, address: int, size: int = 4) -> int:
        return self.memory.get(address, 0)

    def write(self, address: int, size: int, value: int) -> None:
        self.memory[address] = value & 0xFF

    def step(self, cycles: int = 1) -> None:
        self.steps += cycles
        self.cpu.set_register(15, (self.cpu.get_register(15) + 2) | 1)

    def reset(self) -> None:
        self.reset_calls += 1
        self.cpu.set_register(15, 0x1001)


class FakeConn:
    def __init__(self, incoming: bytes):
        self.incoming = bytearray(incoming)
        self.sent = bytearray()

    def recv(self, size: int) -> bytes:
        if not self.incoming:
            return b""
        out = bytes(self.incoming[:size])
        del self.incoming[:size]
        return out

    def sendall(self, data: bytes) -> None:
        self.sent.extend(data)


@dataclass
class _Args:
    board: str
    firmware: str
    host: str = "127.0.0.1"
    port: int = 4444
    max_continue_steps: int = 99


def test_register_roundtrip_and_breakpoint_continue():
    target = GdbTarget(board=DummyBoard(), max_continue_steps=10)
    server = GdbRemoteServer(target)

    g_response = server._handle_packet("g")
    assert len(bytes.fromhex(g_response)) == 17 * 4  # nosec B101

    new_payload = (b"\x11\x00\x00\x00" * 17).hex()
    assert server._handle_packet(f"G{new_payload}") == "OK"  # nosec B101
    assert target.board.cpu.get_register(0) == 0x11  # nosec B101

    assert server._handle_packet("Z0,1004,2") == "OK"  # nosec B101
    target.board.cpu.set_register(15, 0x1001)
    assert server._handle_packet("c") == "T05thread:1;"  # nosec B101


def test_memory_read_write_packets():
    target = GdbTarget(board=DummyBoard())
    server = GdbRemoteServer(target)

    assert server._handle_packet("M2000,4:01020304") == "OK"  # nosec B101
    assert server._handle_packet("m2000,4") == "01020304"  # nosec B101


def test_query_packets():
    target = GdbTarget(board=DummyBoard())
    server = GdbRemoteServer(target)

    assert "PacketSize" in server._handle_packet(
        "qSupported:multiprocess+"
    )  # nosec B101
    assert server._handle_packet("qfThreadInfo") == "m1"  # nosec B101
    assert server._handle_packet("qsThreadInfo") == "l"  # nosec B101


def test_packet_io_helpers_checksum_ack_and_nack():
    target = GdbTarget(board=DummyBoard())
    server = GdbRemoteServer(target)

    payload = "qC"
    checksum = server._checksum(payload)

    # Leading '+' should be ignored, then packet is parsed.
    conn_ok = FakeConn(f"+${payload}#{checksum}".encode("ascii"))
    assert server._read_packet(conn_ok) == payload  # nosec B101
    assert conn_ok.sent == b"+"  # nosec B101

    # Wrong checksum should send NACK and return None.
    conn_bad = FakeConn(b"$qC#00")
    assert server._read_packet(conn_bad) is None  # nosec B101
    assert conn_bad.sent == b"-"  # nosec B101


def test_send_packet_and_dispatch_fallbacks():
    target = GdbTarget(board=DummyBoard())
    server = GdbRemoteServer(target)
    conn = FakeConn(b"")

    server._send_packet(conn, "OK")
    assert conn.sent == b"$OK#9a"  # nosec B101

    assert server._handle_packet("vCont?") == "vCont;c;s"  # nosec B101
    assert server._handle_packet("vCont;s") == "S05"  # nosec B101
    assert server._handle_packet("Hc0") == "OK"  # nosec B101
    assert server._handle_packet("Hg0") == "OK"  # nosec B101
    assert server._handle_packet("D") == "OK"  # nosec B101
    assert server._handle_packet("!") == ""  # nosec B101
    assert server._handle_packet("unknown") == ""  # nosec B101


def test_parse_args_build_target_and_main(monkeypatch, tmp_path):
    firmware_path = tmp_path / "fw.bin"
    firmware_path.write_bytes(b"abc")

    monkeypatch.setattr(
        "sys.argv",
        [
            "prog",
            "--board",
            "tm4c123",
            "--firmware",
            str(firmware_path),
            "--host",
            "127.0.0.1",
            "--port",
            "5555",
            "--max-continue-steps",
            "123",
        ],
    )
    args = gdb_server.parse_args()
    assert args.board == "tm4c123"  # nosec B101
    assert args.port == 5555  # nosec B101
    assert args.max_continue_steps == 123  # nosec B101
    assert args.host == "127.0.0.1"  # nosec B101

    board = DummyBoard()
    monkeypatch.setattr(gdb_server, "create_board", lambda _name: board)
    target = gdb_server.build_target("tm4c123", str(firmware_path), 7)
    assert board.address_space.flash.loaded == b"abc"  # nosec B101
    assert board.reset_calls == 1  # nosec B101
    assert target.max_continue_steps == 7  # nosec B101

    board_no_fw = DummyBoard()
    monkeypatch.setattr(gdb_server, "create_board", lambda _name: board_no_fw)
    target_no_fw = gdb_server.build_target("tm4c123", None, 5)
    assert board_no_fw.address_space.flash.loaded == b""  # nosec B101
    assert board_no_fw.reset_calls == 0  # nosec B101
    assert target_no_fw.max_continue_steps == 5  # nosec B101

    calls: list[tuple[object | None, str, int]] = []

    class FakeServer:
        def __init__(self, target: GdbTarget, host: str, port: int):
            calls.append((target, host, port))

        def serve_forever(self) -> None:
            calls.append((None, "serve", 0))

    monkeypatch.setattr(
        gdb_server, "parse_args", lambda: _Args("tm4c123", str(firmware_path))
    )
    monkeypatch.setattr(gdb_server, "build_target", lambda *_args: target)
    monkeypatch.setattr(gdb_server, "GdbRemoteServer", FakeServer)
    gdb_server.main()

    assert calls[0][0] is target  # nosec B101
    assert calls[0][1] == "127.0.0.1"  # nosec B101
    assert calls[0][2] == 4444  # nosec B101
    assert calls[1] == (None, "serve", 0)  # nosec B101


def test_package_main_invokes_gdb_main(monkeypatch):
    invoked = {"count": 0}

    def _fake_main() -> None:
        invoked["count"] += 1

    monkeypatch.setattr("simulator.debug.gdb_server.main", _fake_main)
    runpy.run_module("simulator.debug.__main__", run_name="__main__")
    assert invoked["count"] == 1  # nosec B101


class FailingBoard(DummyBoard):
    def read(self, address: int, size: int = 4) -> int:
        raise ValueError("read fail")

    def write(self, address: int, size: int, value: int) -> None:
        raise ValueError("write fail")


def test_target_failure_paths_and_register_bounds():
    target = GdbTarget(board=DummyBoard(), max_continue_steps=1)

    short_payload = b"\x00" * 8
    assert target.write_registers(short_payload) is False  # nosec B101

    target.set_pc(0x2000)
    assert target.board.cpu.get_register(15) == 0x2001  # nosec B101

    target.breakpoints.clear()
    response = target.cont()
    assert response == "T05thread:1;"  # nosec B101


def test_target_memory_error_paths():
    target = GdbTarget(board=FailingBoard())
    assert target.read_memory(0x2000, 2) is None  # nosec B101
    assert target.write_memory(0x2000, b"\x01\x02") is False  # nosec B101


def test_flash_write_marks_reset_and_step_resets():
    target = GdbTarget(board=DummyBoard())

    assert target.write_memory(0x00000000, b"\x01\x02\x03\x04") is True  # nosec B101
    assert target._needs_reset is True  # nosec B101

    response = target.step()
    assert response == "S05"  # nosec B101
    assert target.board.reset_calls == 1  # nosec B101
    assert target._needs_reset is False  # nosec B101


def test_read_packet_stream_termination_cases():
    server = GdbRemoteServer(GdbTarget(board=DummyBoard()))

    # EOF before packet start
    conn_no_start = FakeConn(b"")
    assert server._read_packet(conn_no_start) is None  # nosec B101

    # EOF while reading payload
    conn_no_payload_end = FakeConn(b"$abc")
    assert server._read_packet(conn_no_payload_end) is None  # nosec B101


def test_packet_variants_cover_additional_handlers():
    target = GdbTarget(board=DummyBoard())
    server = GdbRemoteServer(target)

    assert server._handle_packet("X2000,2:AB") == "OK"  # nosec B101
    assert server._handle_packet("m2000,2") == "4142"  # nosec B101
    assert server._handle_packet("qTStatus") == ""  # nosec B101
    assert server._handle_packet("z0,1004,2") == "OK"  # nosec B101


def test_restart_packet_resets_target():
    target = GdbTarget(board=DummyBoard())
    server = GdbRemoteServer(target)

    assert server._handle_packet("R") == "S05"  # nosec B101
    assert target.board.reset_calls == 1  # nosec B101


def test_serve_forever_single_client_cycle(monkeypatch):
    target = GdbTarget(board=DummyBoard())
    server = GdbRemoteServer(target, host="127.0.0.1", port=3333)

    class _ClientConn(FakeConn):
        options: list = []

        def setsockopt(self, level, optname, value):
            self.options.append((level, optname, value))

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    class _FakeServerSocket:
        def __init__(self):
            self.accept_calls = 0
            self.options = []
            self.bound = None
            self.listen_backlog = None

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def setsockopt(self, level, optname, value):
            self.options.append((level, optname, value))

        def bind(self, addr):
            self.bound = addr

        def listen(self, backlog):
            self.listen_backlog = backlog

        def settimeout(self, timeout):
            self.timeout = timeout

        def accept(self):
            self.accept_calls += 1
            if self.accept_calls == 1:
                return _ClientConn(b"$k#6b"), ("127.0.0.1", 1111)
            raise StopIteration

    fake_socket = _FakeServerSocket()

    monkeypatch.setattr(
        gdb_server.socket, "socket", lambda *args, **kwargs: fake_socket
    )

    try:
        server.serve_forever()
    except StopIteration:
        pass

    assert fake_socket.bound == ("127.0.0.1", 3333)  # nosec B101
    assert fake_socket.listen_backlog == 1  # nosec B101
    keepalive = (gdb_server.socket.SOL_SOCKET, gdb_server.socket.SO_KEEPALIVE, 1)
    assert keepalive in _ClientConn.options  # nosec B101
    assert fake_socket.accept_calls == 2  # nosec B101


def test_serve_forever_stops_when_event_set(monkeypatch):
    target = GdbTarget(board=DummyBoard())
    server = GdbRemoteServer(target, host="127.0.0.1", port=3333)

    class _FakeServerSocket:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def setsockopt(self, level, optname, value):
            return None

        def bind(self, addr):
            self.bound = addr

        def listen(self, backlog):
            self.listen_backlog = backlog

        def settimeout(self, timeout):
            self.timeout = timeout

        def accept(self):
            raise AssertionError("accept should not be called when stop event set")

    fake_socket = _FakeServerSocket()
    stop_event = gdb_server.threading.Event()
    stop_event.set()

    monkeypatch.setattr(
        gdb_server.socket, "socket", lambda *args, **kwargs: fake_socket
    )

    server.serve_forever(stop_event=stop_event, poll_timeout_s=0.05)

    assert fake_socket.bound == ("127.0.0.1", 3333)  # nosec B101
    assert fake_socket.listen_backlog == 1  # nosec B101
    assert fake_socket.timeout == 0.05  # nosec B101


def test_x_packet_escaped_binary_write():
    target = GdbTarget(board=DummyBoard())
    server = GdbRemoteServer(target)

    # raw payload after escaping decodes to b"A}#"
    # '}' is escaped as '}]' and '#' as '}\x03' (0x23 ^ 0x20).
    encoded = "A}]" + chr(0x7D) + chr(0x03)
    assert server._handle_packet(f"X3000,3:{encoded}") == "OK"  # nosec B101
    assert server._handle_packet("m3000,3") == "417d23"  # nosec B101


def test_monitor_reset_halt_and_unknown_commands():
    board = DummyBoard()
    server = GdbRemoteServer(GdbTarget(board=board))
    assert server._handle_packet("qRcmd," + b"reset halt".hex()) == "OK"  # nosec B101
    assert board.reset_calls == 1  # nosec B101
    assert server._handle_packet("qRcmd," + b"halt".hex()) == "OK"  # nosec B101
    assert server._handle_packet("qRcmd," + b"bogus".hex()) == ""  # nosec B101
    assert server._handle_packet("qRcmd,zz") == "E01"  # nosec B101


def test_watch_packets_unsupported_cpu_and_malformed():
    server = GdbRemoteServer(GdbTarget(board=DummyBoard()))
    # DummyCPU has no watchpoint support: gdb falls back to single-stepping.
    assert server._handle_packet("Z2,2000,4") == ""  # nosec B101
    assert server._handle_packet("Z3,zz") == "E01"  # nosec B101
    assert server._handle_packet("z4,2000,4") == "OK"  # nosec B101
    assert server.target.halt() is None  # nosec B101


def test_bad_packet_returns_error_instead_of_raising():
    server = GdbRemoteServer(GdbTarget(board=FailingBoard()))
    assert server._safe_handle_packet("m2000,zz") == "E01"  # nosec B101


class _TrickleConn(FakeConn):
    """Delivers at most one byte per recv, like a slow TCP stream."""

    def recv(self, size: int) -> bytes:
        return super().recv(1)


def test_checksum_split_across_reads_is_accepted():
    server = GdbRemoteServer(GdbTarget(board=DummyBoard()))
    conn = _TrickleConn(f"$qC#{server._checksum('qC')}".encode("ascii"))
    assert server._read_packet(conn) == "qC"  # nosec B101


def test_oversized_packet_drops_the_client():
    from simulator.debug.defaults import MAX_REQUEST_BYTES

    server = GdbRemoteServer(GdbTarget(board=DummyBoard()))
    conn = FakeConn(b"$" + b"m" * (MAX_REQUEST_BYTES + 5) + b"#00")
    assert server._read_packet(conn) is None  # nosec B101
    assert conn.sent == b""  # nosec B101  (no ack for a refused packet)


def test_peer_closing_mid_checksum_is_a_nack():
    server = GdbRemoteServer(GdbTarget(board=DummyBoard()))
    conn = FakeConn(b"$qC#b")  # one checksum digit, then the stream ends
    assert server._read_packet(conn) is None  # nosec B101
    assert conn.sent == b"-"  # nosec B101
