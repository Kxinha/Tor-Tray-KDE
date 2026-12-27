# Copyright (C) 2026 Kxinha. This credit must be kept, see the end of LICENSE.
# SPDX-License-Identifier: GPL-3.0-or-later

"""
Read-only view of the Tor service.

Everything in this module is unprivileged: the service state comes from
``systemctl``, the SOCKS port is probed with a plain TCP connect, and the
current settings are parsed straight out of the world-readable torrc. Nothing
here needs root — only the writes in the helper do.
"""

from __future__ import annotations

import bisect
import ipaddress
import re
import socket
import subprocess
from dataclasses import dataclass, field

SERVICE = "tor"
TORRC = "/etc/tor/torrc"
GEOIP = "/usr/share/tor/geoip"
DEFAULT_SOCKS = ("127.0.0.1", 9050)

# The directives the tray manages. Order is the order written back.
MANAGED_KEYS = (
    "ExitNodes",
    "EntryNodes",
    "ExcludeExitNodes",
    "ExcludeNodes",
    "StrictNodes",
    "MaxCircuitDirtiness",
    "CircuitStreamTimeout",
    "ClientUseIPv6",
)


@dataclass
class Status:
    active: bool = False        # systemctl is-active tor
    socks_up: bool = False      # something is listening on the SOCKS port
    connected: bool = False     # a request actually made it through Tor
    checking: bool = False      # a connectivity probe is in flight
    exit_ip: str = ""
    exit_country: str = ""
    boot_enabled: bool = False  # systemctl is-enabled tor
    config: dict = field(default_factory=dict)

    @property
    def state(self) -> str:
        """One of: off, connecting, connected, error."""
        if not self.active:
            return "off"
        if self.connected:
            return "connected"
        if self.socks_up and self._failures >= 3:
            return "error"
        return "connecting"

    # bookkeeping the poller updates
    _failures: int = 0


def _run(args, timeout=5):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except Exception:
        return None


def is_active() -> bool:
    r = _run(["systemctl", "is-active", SERVICE], timeout=4)
    return bool(r and r.stdout.strip() == "active")


def is_boot_enabled() -> bool:
    r = _run(["systemctl", "is-enabled", SERVICE], timeout=4)
    return bool(r and r.stdout.strip().startswith("enabled"))


def socks_addr() -> tuple[str, int]:
    host, port = DEFAULT_SOCKS
    try:
        with open(TORRC) as fh:
            for line in fh:
                m = re.match(r"\s*SocksPort\s+(\S+)", line)
                if not m:
                    continue
                v = m.group(1)
                if v.isdigit():
                    port = int(v)
                elif ":" in v:
                    h, p = v.rsplit(":", 1)
                    host, port = h, int(p)
                break
    except OSError:
        pass
    return host, port


def socks_listening() -> bool:
    host, port = socks_addr()
    try:
        with socket.create_connection((host, port), timeout=0.4):
            return True
    except OSError:
        return False


def read_config() -> dict:
    """Current value of each managed directive, '' when unset."""
    cfg = {k: "" for k in MANAGED_KEYS}
    try:
        with open(TORRC) as fh:
            for line in fh:
                s = line.strip()
                if not s or s.startswith("#"):
                    continue
                for k in MANAGED_KEYS:
                    m = re.match(rf"{k}\s+(.*)$", s)
                    if m:
                        cfg[k] = m.group(1).strip()
    except OSError:
        pass
    return cfg


# ── geoip (same database Tor itself uses) ───────────────────

_geo: list[tuple[int, int, str]] | None = None
_geo_starts: list[int] = []


def _load_geo() -> None:
    global _geo, _geo_starts
    if _geo is not None:
        return
    rows: list[tuple[int, int, str]] = []
    try:
        with open(GEOIP) as fh:
            for line in fh:
                if line.startswith("#"):
                    continue
                a, b, c = line.strip().split(",")
                rows.append((int(a), int(b), c))
    except OSError:
        rows = []
    rows.sort()
    _geo = rows
    _geo_starts = [r[0] for r in rows]


def country_of(ip: str) -> str:
    _load_geo()
    if not _geo:
        return ""
    try:
        t = int(ipaddress.IPv4Address(ip))
    except ipaddress.AddressValueError:
        return ""
    i = bisect.bisect_right(_geo_starts, t) - 1
    if 0 <= i < len(_geo) and _geo[i][0] <= t <= _geo[i][1]:
        return _geo[i][2]
    return ""


def curl_exit_argv() -> list[str]:
    """A curl through the SOCKS proxy that also confirms the path is Tor.

    check.torproject.org answers with ``{"IsTor":true,"IP":"1.2.3.4"}``; that
    single request tells us both that traffic reaches the internet through Tor
    and what the exit IP is.
    """
    host, port = socks_addr()
    return [
        "curl", "-s", "--max-time", "15",
        "--socks5-hostname", f"{host}:{port}",
        "https://check.torproject.org/api/ip",
    ]


def parse_exit_ip(output: str) -> str:
    """Pull the IPv4 out of check.torproject.org's JSON (or a bare IP)."""
    import re
    m = re.search(r'"IP"\s*:\s*"([0-9.]+)"', output)
    if m:
        return m.group(1)
    s = output.strip()
    if s.count(".") == 3 and s.replace(".", "").isdigit():
        return s
    return ""
