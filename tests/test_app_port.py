"""The app must never die because its port is already taken.

Kate shares this folder, and a second double-click while an earlier copy is still
open has to land on a free port with a printed address, not a traceback.
"""

from __future__ import annotations

import socket

from tailor.__main__ import _free_port


def _hold_a_free_port() -> socket.socket:
    """A listening socket on a port the system says is free."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(1)
    return sock


def test_a_taken_port_moves_to_the_next_free_one():
    busy = _hold_a_free_port()
    try:
        taken = int(busy.getsockname()[1])
        chosen = _free_port(taken)
    finally:
        busy.close()

    assert chosen != taken
    # The chosen port is bindable right away, so uvicorn can take it.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", chosen))


def test_a_free_port_is_used_as_is():
    busy = _hold_a_free_port()
    free = int(busy.getsockname()[1])
    busy.close()

    assert _free_port(free) == free
