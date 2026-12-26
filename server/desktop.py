"""Loopback server owned by the macOS app. Closing its input pipe ends the session."""

import errno
import fcntl
import os
import select
import signal
import socket
import sys

HOST = "127.0.0.1"
PORTS = range(8765, 8775)


class StartupError(Exception):
    """Only fixed, non-sensitive messages may be reported to the app."""


def _bind():
    for port in PORTS:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((HOST, port))
            sock.listen()
            return sock
        except OSError as exc:
            sock.close()
            if exc.errno != errno.EADDRINUSE:
                raise
    raise StartupError("No local port available.")


def _parent_closed():
    # stdin is a pipe. EOF persists even when the owner quits before Python starts.
    return bool(select.select([0], [], [], 0)[0]) and not os.read(0, 4096)


def _serve(sock, ready_fd, stopping):
    import uvicorn

    class DesktopServer(uvicorn.Server):
        async def main_loop(self):
            # Uvicorn has finished ASGI startup and adopted our bound socket.
            if stopping():
                return
            try:
                os.write(ready_fd, f"READY {port}\n".encode("ascii"))
            except BrokenPipeError:
                return
            await super().main_loop()

        async def on_tick(self, counter):
            return stopping() or await super().on_tick(counter)

    port = sock.getsockname()[1]
    config = uvicorn.Config(
        "server.main:app",
        host=HOST,
        port=port,
        access_log=False,
        log_config=None,
        timeout_graceful_shutdown=10,
    )
    DesktopServer(config).run(sockets=[sock])


def _run(ready_fd):
    interrupted = False

    def interrupt(*_):
        nonlocal interrupted
        interrupted = True

    def stopping():
        return interrupted or _parent_closed()

    # Cover imports and Uvicorn's replay of handled signals after graceful shutdown.
    signal.signal(signal.SIGINT, interrupt)
    signal.signal(signal.SIGTERM, interrupt)
    if stopping():
        return
    from .core import DATA

    flags = os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW
    fd = os.open(DATA / ".desktop.lock", flags, 0o600)
    # Keep the inode in place so two launchers cannot lock different files.
    with os.fdopen(fd, "r+b") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise StartupError("Speakday is already running.") from None
        if not stopping():
            with _bind() as sock:
                _serve(sock, ready_fd, stopping)


def main():
    os.umask(0o077)
    # Reserve the protocol pipes for our own messages. Native libraries can write
    # directly to fd 1 or 2, bypassing Python's stdout and logging configuration.
    ready_fd, error_fd = os.dup(1), os.dup(2)
    with open(os.devnull, "wb") as sink:
        os.dup2(sink.fileno(), 1)
        os.dup2(sink.fileno(), 2)
    try:
        _run(ready_fd)
        return 0
    except (KeyboardInterrupt, BrokenPipeError):
        return 0
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - Never forward tracebacks to the GUI.
        message = str(exc) if isinstance(exc, StartupError) else "Local server failed."
        try:
            os.write(error_fd, (message + "\n").encode("ascii"))
        except BrokenPipeError:
            pass
        return 1
    finally:
        os.close(ready_fd)
        os.close(error_fd)


if __name__ == "__main__":
    sys.exit(main())
