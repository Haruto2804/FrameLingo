"""Keep legacy integration tests out of the operator's live workspace."""

from pathlib import Path
import ipaddress
import socket
import sys
import threading

ROOT = Path(__file__).resolve().parent
ISOLATED = (ROOT / ".isolated-test-root").is_file()
OFFLINE_TESTS = {
    "test_queue_durability.py", "test_queue_publishing.py", "test_haru_delivery_reliability.py",
    "test_runtime_update.py", "test_runtime_ops.py", "test_upload_reliability.py", "test_tiktok_confirmation.py",
    "test_batch_recovery.py", "test_media_storage.py", "test_queue_ui.py",
}

if not ISOLATED:
    collect_ignore = [file.name for file in ROOT.glob("test_*.py") if file.name not in OFFLINE_TESTS]


def pytest_configure(config):
    if not ISOLATED:
        return
    # Windows asyncio uses a local socket pair internally. Allow only this special case.
    pair = socket.socketpair
    connect = socket.socket.connect
    local = threading.local()

    def test_socketpair(*args, **kwargs):
        local.creating_pair = True
        try:
            return pair(*args, **kwargs)
        finally:
            local.creating_pair = False

    def offline_connect(sock, address):
        if getattr(local, "creating_pair", False):
            return connect(sock, address)
        raise OSError("Network disabled in isolated tests")

    socket.socketpair = test_socketpair
    socket.socket.connect = offline_connect
    socket.socket.connect_ex = lambda *_: 10061
    getaddrinfo = socket.getaddrinfo

    def offline_getaddrinfo(host, *args, **kwargs):
        if host not in (None, "localhost"):
            try:
                ipaddress.ip_address(host)
            except ValueError as error:
                raise socket.gaierror("DNS disabled in isolated tests") from error
        return getaddrinfo(host, *args, **kwargs)

    socket.getaddrinfo = offline_getaddrinfo
    if sys.platform == "win32":
        from asyncio.windows_events import ProactorEventLoop

        async def offline_proactor_connect(*_):
            raise ConnectionRefusedError("Network disabled in isolated tests")

        ProactorEventLoop.sock_connect = offline_proactor_connect


def pytest_report_header(config):
    if not ISOLATED:
        return "Only offline unit tests selected. Run python tools/test_isolated.py for the full suite."
