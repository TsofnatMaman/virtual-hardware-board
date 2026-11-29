"""Socket helpers for the proxy, free of simulator imports so it runs on its own."""

from __future__ import annotations

import ipaddress
import logging
import socket


def is_loopback(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False  # a name we cannot vouch for: assume it is reachable


def warn_if_exposed(host: str) -> bool:
    """Log a warning if ``host`` is reachable from other machines.

    The proxy has no authentication, so a non-loopback listener hands control of
    the simulated target to anyone on the network.
    """
    if is_loopback(host):
        return False
    logging.warning(
        "Listening on %s: the proxy has no authentication and anyone who can "
        "reach this port controls the simulated target.",
        host,
    )
    return True


def recv_exact(sock: socket.socket, size: int) -> bytes:
    chunks: list[bytes] = []
    remaining = size
    while remaining > 0:
        chunk = sock.recv(remaining)
        if not chunk:
            return b""
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)
