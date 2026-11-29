"""TCP debug server for external debuggers.

Can optionally launch the GUI for the same board instance.
"""

from __future__ import annotations

import argparse
import importlib
import json
import socketserver
import threading
from pathlib import Path

from simulator.core.board import (
    create_board,
    list_available_boards,
    verify_boards_registered,
)
from simulator.debug.defaults import (
    DEFAULT_HOST,
    DEFAULT_PORT,
    MAX_REQUEST_BYTES,
    warn_if_exposed,
)
from simulator.debug.session import DebugSession
from simulator.debug.uart_console import echo_uart_output

_ERROR = "error"


def _error(message: str) -> dict:
    return {"ok": False, _ERROR: message}


def _decode_request(line: bytes) -> tuple[dict | None, str | None]:
    """Parse one request line: (request, None) or (None, error message)."""
    try:
        request = json.loads(line.decode("utf-8"))
    except UnicodeDecodeError:
        return None, "Request is not valid UTF-8"
    except json.JSONDecodeError as exc:
        return None, f"Invalid JSON: {exc}"
    if not isinstance(request, dict):
        return None, "Request must be a JSON object"
    return request, None


class _DebugHandler(socketserver.StreamRequestHandler):
    def _reply(self, response: dict) -> None:
        self.wfile.write((json.dumps(response) + "\n").encode("utf-8"))

    def handle(self) -> None:
        session: DebugSession = self.server.session  # type: ignore[attr-defined]
        while True:
            line = self.rfile.readline(MAX_REQUEST_BYTES + 1)
            if not line:
                break
            if len(line) > MAX_REQUEST_BYTES:
                # No end of line in sight: refuse and drop the client rather
                # than buffering an unbounded stream.
                self._reply(_error("Request too large"))
                break
            request, error = _decode_request(line)
            if request is None:
                self._reply(_error(str(error)))
                continue
            self._reply(session.handle_request(request))


class DebugServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, host: str, port: int, session: DebugSession):
        warn_if_exposed(host)
        super().__init__((host, port), _DebugHandler)
        self.session = session


def _load_firmware(board, firmware_path: str | None) -> None:
    if not firmware_path:
        return
    data = Path(firmware_path).read_bytes()
    board.address_space.flash.load_image(data)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Virtual hardware board debug server")
    parser.add_argument("--board", required=True, help="Board name to simulate")
    parser.add_argument("--firmware", help="Firmware .bin to load into flash")
    parser.add_argument(
        "--host", default=DEFAULT_HOST, help=f"Bind host (default: {DEFAULT_HOST})"
    )
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help=f"Bind port (default: {DEFAULT_PORT})",
    )
    parser.add_argument(
        "--no-gui",
        action="store_true",
        help="Run headless (do not launch GUI)",
    )
    return parser.parse_args()


def _run_with_gui(
    board,
    board_key: str,
    session: DebugSession,
    lock: threading.RLock,
    args: argparse.Namespace,
) -> int:
    try:
        run_gui = importlib.import_module("simulator_gui.app").run_gui
    except ImportError as exc:  # the GUI (PySide6) is an optional dependency
        print(f"GUI unavailable: {exc}")
        server = DebugServer(args.host, args.port, session)
        print(f"Debug server listening on {args.host}:{args.port} (board={board_key})")
        server.serve_forever()
        return 0

    server = DebugServer(args.host, args.port, session)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print(f"Debug server listening on {args.host}:{args.port} (board={board_key})")
    try:
        return run_gui(
            ["--board", board_key],
            board=board,
            board_key=board_key,
            lock=lock,
            external_clock=True,
        )
    finally:
        server.shutdown()
        server.server_close()


def main() -> int:
    verify_boards_registered()

    args = _parse_args()
    if args.board not in list_available_boards():
        raise SystemExit(
            f"Unknown board '{args.board}'. Available: {list_available_boards()}"
        )

    board = create_board(args.board)
    echo_uart_output(board)
    if args.firmware:
        _load_firmware(board, args.firmware)
        board.reset()
    # Without --firmware the debugger downloads the program; the session
    # resets the board on the first run/step after flash is programmed.

    lock = threading.RLock()
    session = DebugSession(board, lock=lock)

    if not args.no_gui:
        return _run_with_gui(board, args.board, session, lock, args)

    server = DebugServer(args.host, args.port, session)
    print(f"Debug server listening on {args.host}:{args.port} (board={args.board})")
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
