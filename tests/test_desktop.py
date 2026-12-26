"""Desktop process tests never read the user's database or authorization."""

import errno
import fcntl
import http.client
import os
import select
import signal
import socket
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

from server import desktop


@contextmanager
def child(home):
    process = subprocess.Popen(
        [sys.executable, "-B", "-m", "server.desktop"],
        env={**os.environ, "TOEIC_HOME": str(home)},
        cwd=Path(__file__).resolve().parents[1],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    with process:
        try:
            yield process
        finally:
            process.stdin.close()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                raise


def test_closed_before_startup(tmp_path):
    with child(tmp_path) as process:
        process.stdin.close()
        assert process.wait(timeout=5) == 0
        assert process.stdout.read() == process.stderr.read() == b""
    assert not (tmp_path / "speakday.sqlite3").exists()


def test_duplicate_instance(tmp_path):
    with (tmp_path / ".desktop.lock").open("wb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with child(tmp_path) as process:
            assert process.wait(timeout=5) != 0
            assert process.stdout.read() == b""
            assert process.stderr.read() == b"Speakday is already running.\n"
    assert not (tmp_path / "speakday.sqlite3").exists()


def test_never_probes_or_replaces_occupied_ports(monkeypatch):
    attempted = []
    closed = []

    class Occupied:
        def __init__(self, family, kind):
            assert (family, kind) == (socket.AF_INET, socket.SOCK_STREAM)

        def setsockopt(self, *args):
            pass

        def bind(self, addr):
            attempted.append(addr)
            raise OSError(errno.EADDRINUSE, "occupied")

        def close(self):
            closed.append(self)

    monkeypatch.setattr(socket, "socket", Occupied)
    with pytest.raises(desktop.StartupError, match="No local port available"):
        desktop._bind()
    assert attempted == [("127.0.0.1", port) for port in range(8765, 8775)]
    assert len(closed) == 10


@pytest.mark.skipif(
    os.getenv("SPEAKDAY_CHECK_DESKTOP") != "1",
    reason="Set SPEAKDAY_CHECK_DESKTOP=1 to bind temporary loopback listeners.",
)
def test_real_desktop_lifecycle(tmp_path):
    # An unrelated service already owns the first available port.
    with desktop._bind() as other:
        for action in (None, signal.SIGINT, signal.SIGTERM):
            with child(tmp_path) as process:
                assert select.select([process.stdout], [], [], 15)[0]
                message = process.stdout.readline()
                port = int(message.split()[1])
                assert message == f"READY {port}\n".encode("ascii")
                assert port in desktop.PORTS and port != other.getsockname()[1]
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                try:
                    connection.request("GET", "/api/health")
                    response = connection.getresponse()
                    assert response.status == 200
                    assert response.read() == b'{"app":"speakday"}'
                finally:
                    connection.close()
                if action:
                    process.send_signal(action)
                else:
                    process.stdin.close()
                assert process.wait(timeout=10) == 0
                assert process.stdout.read() == process.stderr.read() == b""
        assert not select.select([other], [], [], 0)[0]
