from __future__ import annotations

import socket
import struct
import threading
import time
from collections.abc import Callable, Iterator

import pytest

from vektorix.adapters.news import clock

pytestmark = pytest.mark.unit


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[float, bool], None]]:
    """A time server on this machine whose clock is ``ahead`` seconds ahead."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    real = socket.socket.connect
    monkeypatch.setattr(socket.socket, "connect", lambda self, address: real(self, (address[0], port)))

    def start(ahead: float, honest: bool) -> None:
        def answer() -> None:
            question, client = sock.recvfrom(512)
            now = time.time() + ahead + 2_208_988_800
            stamp = struct.pack("!II", int(now), int(now % 1 * 2**32))
            sock.sendto(b"\x24\x02" + bytes(22) + (question[40:48] if honest else bytes(8)) + stamp + stamp, client)

        threading.Thread(target=answer, daemon=True).start()

    yield start
    sock.close()


@pytest.mark.parametrize("ahead", [0.0, 3.5, -120.0])
def test_offset(server: Callable[[float, bool], None], ahead: float) -> None:
    server(ahead, True)
    assert clock.utc_minus_local(("127.0.0.1",)) == pytest.approx(ahead, abs=0.1)


def test_a_forged_or_missing_answer_is_no_measurement(server: Callable[[float, bool], None]) -> None:
    server(5.0, False)
    assert clock.utc_minus_local(("127.0.0.1",), timeout=0.5) is None
    assert clock.utc_minus_local(("127.0.0.1",), timeout=0.2) is None
