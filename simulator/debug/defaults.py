"""Where debug servers listen unless told otherwise (VS Code's launch.json expects this).

The servers have no authentication: anyone who can reach the port can read and
write target memory and registers. They therefore listen on loopback by
default and warn loudly when told to listen anywhere else.
"""

from __future__ import annotations

import ipaddress
import socket
import sys
from typing import TextIO

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 3333

# Upper bound on one incoming request (a GDB packet or a JSON line). GDB is told
# PacketSize=4000 (hex, 16 KiB); hex-encoded memory writes double the size, so
# allow a generous margin and still refuse an endless stream.
MAX_REQUEST_BYTES = 64 * 1024

_LOOPBACK_NAMES = {"localhost", "localhost.localdomain", "ip6-localhost"}


def is_loopback_host(host: str) -> bool:
    """True if ``host`` only accepts connections from this machine."""
    if host.lower() in _LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        pass
    try:
        entries = socket.getaddrinfo(host, None)
        addresses = {str(sockaddr[0]) for *_, sockaddr in entries}
    except OSError:
        return False
    return bool(addresses) and all(
        ipaddress.ip_address(a.split("%")[0]).is_loopback for a in addresses
    )


def warn_if_exposed(host: str, stream: TextIO | None = None) -> bool:
    """Print a warning when a debug server would be reachable from the network.

    Returns True if a warning was printed.
    """
    if is_loopback_host(host):
        return False
    print(
        f"WARNING: debug server bound to '{host}' is reachable from other machines. "
        "It has no authentication: anyone on the network can read and write the "
        f"simulated target. Use --host {DEFAULT_HOST} unless you need remote access.",
        file=stream or sys.stderr,
    )
    return True
