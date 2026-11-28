"""Client of the simulator JSON debug server (newline-delimited requests)."""

from __future__ import annotations

import json
import socket
from typing import IO, Optional, cast


class DebugClient:
    def __init__(self, host: str, port: int, timeout: float = 2.0) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self._sock: Optional[socket.socket] = None
        self._file: Optional[IO[bytes]] = None
        self._next_id = 1

    def _connect(self) -> IO[bytes]:
        stream = self._file
        if stream is None or self._sock is None:
            sock = socket.create_connection(
                (self.host, self.port), timeout=self.timeout
            )
            sock.settimeout(self.timeout)
            stream = cast(IO[bytes], sock.makefile("rwb"))
            self._sock, self._file = sock, stream
        return stream

    def close(self) -> None:
        if self._file:
            self._file.close()
        if self._sock:
            self._sock.close()
        self._file = None
        self._sock = None

    def request(self, cmd: str, **kwargs: object) -> dict:
        stream = self._connect()
        req_id = self._next_id
        self._next_id += 1
        payload = {"id": req_id, "cmd": cmd}
        payload.update(kwargs)
        stream.write((json.dumps(payload) + "\n").encode("utf-8"))
        stream.flush()
        line = stream.readline()
        if not line:
            self.close()
            raise RuntimeError("Debug server disconnected")
        response = json.loads(line.decode("utf-8"))
        if not response.get("ok", False):
            raise RuntimeError(response.get("error", "Unknown debug error"))
        return response.get("result", {})

    def read_mem(self, address: int, size: int) -> bytes:
        result = self.request("read_mem", address=address, size=size)
        return bytes.fromhex(result.get("data", ""))

    def write_mem(self, address: int, data: bytes) -> None:
        self.request("write_mem", address=address, data=data.hex())

    def read_reg(self, index: int) -> int:
        result = self.request("read_reg", index=index)
        return int(result.get("value", 0))

    def write_reg(self, index: int, value: int) -> None:
        self.request("write_reg", index=index, value=value)

    def reset(self) -> None:
        self.request("reset")

    def step(self) -> dict:
        return self.request("step")

    def halt(self) -> None:
        self.request("halt")

    def set_breakpoint(self, address: int) -> None:
        self.request("set_bp", address=address)

    def clear_breakpoint(self, address: int) -> None:
        self.request("clear_bp", address=address)
