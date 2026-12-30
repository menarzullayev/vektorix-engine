"""How far this computer's clock is from UTC, asked from public time servers (SNTP, RFC 4330). Nothing is changed."""

from __future__ import annotations

import socket
import struct
import time

SERVERS = ("time.cloudflare.com", "time.google.com", "pool.ntp.org")
_EPOCH = 2_208_988_800  # seconds from 1900 (NTP) to 1970


def _ask(server: str, timeout: float) -> tuple[float, float]:
    """(round trip, UTC minus this clock), both in seconds."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(timeout)
        s.connect((server, 123))
        cookie = struct.pack("!Q", time.time_ns() & 0xFFFFFFFFFFFFFFFF)
        sent = time.time()
        s.send(b"\x23" + bytes(39) + cookie)
        reply = s.recv(512)
        back = time.time()
    if len(reply) < 48 or reply[0] & 7 != 4 or not 1 <= reply[1] <= 15 or reply[24:32] != cookie:
        raise ValueError("not a valid time answer")
    got, left = (seconds - _EPOCH + part / 2**32 for seconds, part in struct.iter_unpack("!II", reply[32:48]))
    return (back - sent) - (left - got), ((got - sent) + (left - back)) / 2


def utc_minus_local(servers: tuple[str, ...] = SERVERS, timeout: float = 2.0) -> float | None:
    """The answer with the shortest round trip; None when no server answers."""
    found = []
    for server in servers:
        try:
            found.append(_ask(server, timeout))
        except (OSError, ValueError):
            continue
    return round(min(found)[1], 3) if found else None


if __name__ == "__main__":
    print(f"UTC minus this clock: {utc_minus_local()} s")
