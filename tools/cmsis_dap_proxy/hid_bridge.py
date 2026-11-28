"""Windows virtual HID bridge: the byte pipe between the CMSIS-DAP driver and the proxy."""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes
from typing import Optional

if os.name == "nt":
    _KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _CreateFileW = _KERNEL32.CreateFileW
    _ReadFile = _KERNEL32.ReadFile
    _WriteFile = _KERNEL32.WriteFile
    _CloseHandle = _KERNEL32.CloseHandle

    _CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    _CreateFileW.restype = wintypes.HANDLE
    _ReadFile.argtypes = [
        wintypes.HANDLE,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        wintypes.LPVOID,
    ]
    _ReadFile.restype = wintypes.BOOL
    _WriteFile.argtypes = [
        wintypes.HANDLE,
        wintypes.LPCVOID,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        wintypes.LPVOID,
    ]
    _WriteFile.restype = wintypes.BOOL
    _CloseHandle.argtypes = [wintypes.HANDLE]
    _CloseHandle.restype = wintypes.BOOL
else:
    _KERNEL32 = None
    _CreateFileW = None
    _ReadFile = None
    _WriteFile = None
    _CloseHandle = None

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 0x00000003
FILE_ATTRIBUTE_NORMAL = 0x00000080
INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value


def _raise_last_error(message: str) -> None:
    err = ctypes.get_last_error()
    raise OSError(err, f"{message} (WinError {err})")


class HidBridge:
    def __init__(self, path: str, packet_size: int) -> None:
        self._path = path
        self._packet_size = packet_size
        self._handle: Optional[int] = None

    def open(self) -> None:
        if os.name != "nt":
            raise RuntimeError("Bridge mode is only supported on Windows")
        if self._handle is not None:
            return
        handle = _CreateFileW(
            self._path,
            GENERIC_READ | GENERIC_WRITE,
            FILE_SHARE_READ | FILE_SHARE_WRITE,
            None,
            OPEN_EXISTING,
            FILE_ATTRIBUTE_NORMAL,
            None,
        )
        if handle == INVALID_HANDLE_VALUE:
            _raise_last_error(f"CreateFile failed for {self._path}")
        self._handle = handle

    def close(self) -> None:
        if self._handle is None:
            return
        _CloseHandle(self._handle)
        self._handle = None

    def read_packet(self) -> bytes:
        if self._handle is None:
            raise RuntimeError("Bridge not open")
        buffer = (ctypes.c_ubyte * self._packet_size)()
        bytes_read = wintypes.DWORD(0)
        ok = _ReadFile(
            self._handle,
            buffer,
            self._packet_size,
            ctypes.byref(bytes_read),
            None,
        )
        if not ok:
            _raise_last_error("ReadFile failed")
        if bytes_read.value == 0:
            return b""
        return bytes(buffer[: bytes_read.value])

    def write_packet(self, payload: bytes) -> None:
        if self._handle is None:
            raise RuntimeError("Bridge not open")
        if len(payload) != self._packet_size:
            payload = payload[: self._packet_size].ljust(self._packet_size, b"\x00")
        bytes_written = wintypes.DWORD(0)
        ok = _WriteFile(
            self._handle,
            payload,
            self._packet_size,
            ctypes.byref(bytes_written),
            None,
        )
        if not ok:
            _raise_last_error("WriteFile failed")
        if bytes_written.value != self._packet_size:
            raise RuntimeError("Short write to bridge")
