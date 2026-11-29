"""Loopback detection and the warning for debug servers exposed to the network."""

from __future__ import annotations

import io
import socket

import pytest

from simulator.debug import defaults


@pytest.mark.parametrize("host", ["127.0.0.1", "127.5.5.5", "::1", "localhost"])
def test_loopback_hosts_are_recognised(host):
    assert defaults.is_loopback_host(host)  # nosec B101


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "192.168.1.5", "10.0.0.1"])
def test_network_hosts_are_not_loopback(host):
    assert not defaults.is_loopback_host(host)  # nosec B101


def test_host_names_are_resolved(monkeypatch):
    def fake_getaddrinfo(host, _port):
        table = {"loop": ["127.0.0.1", "::1%lo"], "lan": ["127.0.0.1", "10.1.2.3"]}
        if host not in table:
            raise socket.gaierror("unknown host")
        return [(None, None, None, "", (a, 0)) for a in table[host]]

    monkeypatch.setattr(defaults.socket, "getaddrinfo", fake_getaddrinfo)
    assert defaults.is_loopback_host("loop")  # nosec B101
    assert not defaults.is_loopback_host("lan")  # nosec B101
    assert not defaults.is_loopback_host("nowhere")  # nosec B101


def test_warning_only_for_exposed_hosts():
    quiet, loud = io.StringIO(), io.StringIO()
    assert defaults.warn_if_exposed("127.0.0.1", quiet) is False  # nosec B101
    assert quiet.getvalue() == ""  # nosec B101
    assert defaults.warn_if_exposed("0.0.0.0", loud) is True  # nosec B101
    assert "no authentication" in loud.getvalue()  # nosec B101


def test_warning_defaults_to_stderr(capsys):
    defaults.warn_if_exposed("0.0.0.0")
    assert "WARNING" in capsys.readouterr().err  # nosec B101
