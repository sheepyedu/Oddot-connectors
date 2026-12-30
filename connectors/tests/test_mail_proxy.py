"""Local CONNECT and TLS peers; no real account or system proxy is used."""

import contextlib
import socket
import socketserver
import ssl
from threading import Thread
from unittest.mock import Mock

import pytest
import trustme

from oddot_connectors import mail
from oddot_connectors.gmail import GmailImap


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(mail.urllib.request, "getproxies", dict)
    monkeypatch.setattr(mail.urllib.request, "proxy_bypass", lambda _: False)


@pytest.mark.parametrize("key", ["http", "https", "all"])
@pytest.mark.parametrize(
    "route,expected",
    [
        ("http://127.0.0.1:8901", ("127.0.0.1", 8901)),
        ("http://[::1]:8990", ("::1", 8990)),
        ("proxy.example.test:8080", ("proxy.example.test", 8080)),
        ("http://user:pass@proxy.test:8080", None),
        ("http://proxy.test:9090/?key=token", None),
        ("http://proxy.test:0/", None),
        ("http://proxy.test:65536", None),
        ("http://proxy.test\r\nInjected:1", None),
        ("https://proxy.test:8443", None),
        ("socks5://proxy.test:1080", None),
    ],
)
def test_proxy_endpoint(monkeypatch, key, route, expected):
    monkeypatch.setattr(mail.urllib.request, "getproxies", lambda: {key: route})
    assert mail._system_proxy("imap.example.test", 993) == expected


@pytest.mark.parametrize("exception", ["imap.example.test", "imap.example.test:993"])
def test_bypass(monkeypatch, exception):
    monkeypatch.setattr(
        mail.urllib.request, "getproxies", lambda: {"http": "127.0.0.1:8080"}
    )
    monkeypatch.setattr(
        mail.urllib.request, "proxy_bypass", lambda name: name == exception
    )
    for host in (
        "127.0.0.1",
        "::1",
        "192.168.0.4",
        "mac.local",
        "localhost",
        "imap.example.test",
    ):
        assert mail._system_proxy(host, 993) is None


@contextlib.contextmanager
def tunnel(monkeypatch, *, identity="imap.gmail.com", refuse=False, reject_login=False):
    """The only plaintext allowed on the loopback proxy is the CONNECT request."""
    traffic = []
    ca = trustme.CA()
    server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ca.issue_cert(identity).configure_cert(server_ctx)
    client = ssl.create_default_context()
    ca.configure_trust(client)

    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            self.request.settimeout(4)
            with self.request.makefile("rb") as headers:
                traffic.append(headers.readline())
                for line in headers:
                    if line == b"\r\n":
                        break
                    traffic.append(line)
            if refuse:
                self.request.sendall(b"HTTP/1.1 407 proxy-private-detail\r\n\r\n")
                return
            self.request.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            try:
                secure = server_ctx.wrap_socket(self.request, server_side=True)
            except ssl.SSLError:
                return
            with secure, secure.makefile("rb") as commands:
                secure.sendall(b"* OK Oddot test\r\n")
                for data in commands:
                    tag, command = data.rstrip().split(b" ", 1)
                    verb = command.split()[0]
                    traffic.append(verb)
                    if verb == b"CAPABILITY":
                        secure.sendall(b"* CAPABILITY IMAP4rev1\r\n")
                    elif verb == b"LOGIN":
                        if (
                            reject_login
                            or command
                            != b'LOGIN fixture@example.test "example-password"'
                        ):
                            secure.sendall(tag + b" NO denied\r\n")
                            continue
                    elif command == b'EXAMINE "INBOX"':
                        secure.sendall(b"* 0 EXISTS\r\n* OK [UIDVALIDITY 1] epoch\r\n")
                    elif command == b"UID SEARCH ALL":
                        secure.sendall(b"* SEARCH\r\n")
                    elif verb == b"LOGOUT":
                        secure.sendall(b"* BYE bye\r\n")
                        return
                    secure.sendall(tag + b" OK done\r\n")

    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler) as server:
        url = f"http://127.0.0.1:{server.server_address[1]}"
        monkeypatch.setattr(
            mail.urllib.request,
            "getproxies",
            lambda: {
                "http": url,
                "https": url.replace("http:", "https:"),
                "socks": url.replace("http:", "socks:"),
            },
        )
        thread = Thread(target=server.serve_forever, args=(0.03,), daemon=True)
        thread.start()
        try:
            provider = GmailImap("fixture@example.test", "example-password")
            provider.context = client
            yield provider, traffic
        finally:
            server.shutdown()
            thread.join()


@pytest.mark.parametrize(
    "error", [ssl.SSLEOFError, ConnectionResetError, TimeoutError, socket.gaierror]
)
def test_imap_connect_uses_verified_tunnel_only_after_failed_transport(
    monkeypatch, error
):
    direct = Mock(side_effect=error())
    monkeypatch.setattr(mail._VerifiedIMAP, "_direct_socket", direct)
    with tunnel(monkeypatch) as (provider, traffic):
        assert list(provider.items(1, {})) == []
    direct.assert_called_once()
    assert traffic[0].startswith(b"CONNECT imap.gmail.com:993 HTTP/")
    assert all(
        b"example-password" not in row and b"fixture@" not in row for row in traffic
    )
    assert traffic[-5:] == [b"CAPABILITY", b"LOGIN", b"EXAMINE", b"UID", b"LOGOUT"]


def test_proxy_peer_wrong_hostname_never_receives_login(monkeypatch):
    monkeypatch.setattr(
        mail._VerifiedIMAP, "_direct_socket", Mock(side_effect=ssl.SSLEOFError())
    )
    with tunnel(monkeypatch, identity="wrong.example.test") as (provider, traffic):
        with pytest.raises(ssl.SSLCertVerificationError):
            list(provider.items(1, {}))
        assert b"LOGIN" not in traffic


def test_proxy_error_is_sanitized(monkeypatch):
    monkeypatch.setattr(
        mail._VerifiedIMAP, "_direct_socket", Mock(side_effect=TimeoutError())
    )
    with tunnel(monkeypatch, refuse=True) as (provider, traffic):
        with pytest.raises(ConnectionError, match="^imap_proxy_failed$"):
            list(provider.items(1, {}))
        assert b"LOGIN" not in traffic


def test_failed_login_is_not_retried(monkeypatch):
    monkeypatch.setattr(
        mail._VerifiedIMAP, "_direct_socket", Mock(side_effect=TimeoutError())
    )
    with tunnel(monkeypatch, reject_login=True) as (provider, traffic):
        with pytest.raises(RuntimeError, match="^imap_login_rejected$"):
            list(provider.items(1, {}))
        assert traffic.count(b"LOGIN") == 1


@pytest.mark.parametrize("error", [ssl.SSLCertVerificationError, ssl.SSLError])
def test_direct_verification_error_is_terminal(monkeypatch, error):
    monkeypatch.setattr(mail._VerifiedIMAP, "_direct_socket", Mock(side_effect=error()))
    with tunnel(monkeypatch) as (provider, traffic):
        with pytest.raises(error):
            list(provider.items(1, {}))
        assert not traffic


def test_direct_success_does_not_open_tunnel(monkeypatch):
    direct = Mock()
    monkeypatch.setattr(mail._VerifiedIMAP, "_direct_socket", direct)
    with tunnel(monkeypatch) as (provider, traffic):
        obj = object.__new__(mail._VerifiedIMAP)
        obj.host, obj.port, obj.ssl_context = (
            provider.host,
            provider.port,
            provider.context,
        )
        assert obj._create_socket(25) is direct.return_value
    assert not traffic


def test_transport_failure_without_eligible_proxy_keeps_original_error(monkeypatch):
    monkeypatch.setattr(
        mail._VerifiedIMAP, "_direct_socket", Mock(side_effect=ssl.SSLEOFError())
    )
    with tunnel(monkeypatch) as (provider, traffic):
        monkeypatch.setattr(mail.urllib.request, "proxy_bypass", lambda host: True)
        with pytest.raises(ssl.SSLEOFError):
            list(provider.items(1, {}))
    assert not traffic


def test_proxy_rejects_insecure_client_context(monkeypatch):
    monkeypatch.setattr(
        mail._VerifiedIMAP, "_direct_socket", Mock(side_effect=TimeoutError())
    )
    with tunnel(monkeypatch) as (provider, traffic):
        provider.context.check_hostname = False
        with pytest.raises(ssl.SSLError, match="imap_tls_verification_required"):
            list(provider.items(1, {}))
    assert not traffic
