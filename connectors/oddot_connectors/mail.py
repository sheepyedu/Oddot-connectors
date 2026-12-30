import email.header
import email.policy
import hashlib
import http.client
import imaplib
import ipaddress
import re
import socket
import ssl
import time
import urllib.request
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from .core import Item, utc

# Raise imaplib's 1 MiB default line cap so large mailboxes never abort on UID SEARCH.
imaplib._MAXLINE = max(getattr(imaplib, "_MAXLINE", 0), 16 * 1024 * 1024)
imaplib.Commands.setdefault("ID", ("AUTH", "NONAUTH", "SELECTED"))

_NETEASE_SUFFIXES = (".163.com", ".126.com", ".yeah.net", ".188.com", ".netease.com")


def _decode_bytes(raw, declared=None):
    if not raw:
        return ""
    if isinstance(raw, str):
        return raw
    candidates = []
    if declared:
        candidates.append(declared)
    for enc in ("gb18030", "utf-8"):
        if enc not in [c.lower() for c in candidates]:
            candidates.append(enc)
    for enc in candidates:
        try:
            return raw.decode(enc)
        except (LookupError, UnicodeError):
            continue
    for enc in ("gb18030", "utf-8"):
        try:
            return raw.decode(enc, "replace")
        except LookupError:
            continue
    return raw.decode("utf-8", "replace")


def _safe_header(msg, name):
    try:
        value = msg.get(name, "")
        return "" if value is None else str(value)
    except (LookupError, UnicodeError, ValueError, TypeError, AttributeError, IndexError):
        raw_val = ""
        try:
            for k, v in msg.raw_items():
                if k.lower() == name.lower():
                    raw_val = v
                    break
        except Exception:
            return ""
        if not raw_val:
            return ""
        try:
            parts = []
            for chunk, charset in email.header.decode_header(raw_val):
                if isinstance(chunk, bytes):
                    parts.append(_decode_bytes(chunk, charset))
                else:
                    parts.append(str(chunk))
            return "".join(parts)
        except Exception:
            return str(raw_val)


def _safe_filename(part):
    try:
        return part.get_filename()
    except (LookupError, UnicodeError, ValueError, TypeError, AttributeError, IndexError):
        return None


def parse(raw, uid, login="", timestamp=None, *, require_headers=False, **meta):
    msg = BytesParser(policy=email.policy.default).parsebytes(raw)
    if require_headers and not msg.keys():
        raise RuntimeError("invalid_message")
    body = msg.get_body(preferencelist=("plain", "html"))
    text = ""
    if body:
        try:
            text = body.get_content(errors="strict")
        except (LookupError, UnicodeError, KeyError, TypeError):
            payload = body.get_payload(decode=True) or b""
            text = _decode_bytes(payload, body.get_content_charset())
        if body.get_content_type() == "text/html":
            soup = BeautifulSoup(text, "html.parser")
            for tag in soup(["script", "style", "head", "template"]):
                tag.decompose()
            text = soup.get_text(" ", strip=True)
    sender = _safe_header(msg, "From")
    addresses = [v.casefold() for _, v in getaddresses([sender])]
    if timestamp is None:
        try:
            date_hdr = _safe_header(msg, "Date")
            if date_hdr:
                date = parsedate_to_datetime(date_hdr)
                if date.tzinfo:
                    timestamp = date.timestamp()
        except (TypeError, ValueError, OverflowError):
            pass
    meta.update(
        to=_safe_header(msg, "To"),
        cc=_safe_header(msg, "Cc"),
        message_id=_safe_header(msg, "Message-ID"),
        in_reply_to=_safe_header(msg, "In-Reply-To"),
        from_matches_account=login.casefold() in addresses if login else None,
        attachments=[
            name
            for p in msg.iter_attachments()
            if (name := _safe_filename(p))
        ],
        partial=body is None,
    )
    return Item(
        uid,
        utc(timestamp) if timestamp is not None else "",
        _safe_header(msg, "Subject"),
        text.strip(),
        sender,
        meta=meta,
    )


class Eml:
    def __init__(self, path):
        self.path = Path(path).resolve()

    def identity(self):
        return str(self.path)

    def items(self, limit, previous):
        if self.path.is_file():
            files = [self.path]
        elif self.path.is_dir():
            candidates = []
            for p in self.path.iterdir():
                if p.suffix.lower() != ".eml":
                    continue
                if p.is_symlink() and not p.exists():
                    continue
                try:
                    st = p.stat()
                except OSError:
                    continue
                candidates.append((st.st_mtime, p))
            candidates.sort(key=lambda pair: pair[0], reverse=True)
            files = [p for _, p in candidates]
        else:
            files = []
        if not files:
            raise FileNotFoundError()
        for p in files[:limit]:
            if p.suffix.lower() != ".eml" or p.is_symlink():
                raise ValueError()
            raw = p.read_bytes()
            yield parse(raw, hashlib.sha256(raw).hexdigest(), require_headers=True)


def ok(response):
    status, values = response
    if status != "OK":
        raise RuntimeError("imap_failed")
    return values


def validate_imap(host, user, password, port, folder):
    """Reject URLs, injected commands and unsupported LOGIN literals before any I/O."""
    if not isinstance(host, str) or "%" in host:
        raise RuntimeError("imap_host")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if len(host) > 253 or any(
            not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", name)
            for name in host.split(".")
        ):
            raise RuntimeError("imap_host") from None
    if type(port) is not int or not 1 <= port <= 65535:
        raise RuntimeError("imap_port")
    if not re.fullmatch(r"[ -~]+", user) or user != user.strip():
        raise RuntimeError("imap_address")
    if not re.fullmatch(r"[ -~]+", password) or not password.strip():
        raise RuntimeError("imap_password")
    if not re.fullmatch(r"[ -~]+", folder) or not folder.strip():
        raise RuntimeError("imap_folder")


def quoted(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _addresses(host, port):
    """Keep the resolver's first choice, then try the other family before duplicates."""
    rows = list(dict.fromkeys(socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)))
    if not rows:
        raise socket.gaierror("no_addresses")
    for i, row in enumerate(rows):
        if row[0] != rows[0][0]:
            rows.insert(1, rows.pop(i))
            break
    return rows


def _system_proxy(host, port):
    """Use only a configured HTTP CONNECT proxy. Never forward proxy credentials."""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if "." not in host or host.lower().endswith((".localhost", ".local")):
            return None
    else:
        if not address.is_global:
            return None
    try:
        # The app clears inherited proxy variables. On macOS urllib then uses
        # SystemConfiguration, including its bypass list, via built-in _scproxy.
        proxies = urllib.request.getproxies()
        if (
            not proxies
            or urllib.request.proxy_bypass(host)
            or urllib.request.proxy_bypass(f"{host}:{port}")
        ):
            return None
        for scheme in ("https", "http", "all"):
            value = proxies.get(scheme)
            if not value or any(ord(c) <= 32 or ord(c) == 127 for c in value):
                continue
            proxy = urlsplit(value if "://" in value else "http://" + value)
            if (
                proxy.scheme == "http"
                and proxy.hostname
                and proxy.username is None
                and proxy.password is None
                and proxy.path in ("", "/")
                and not proxy.query
                and not proxy.fragment
                and proxy.port != 0
            ):
                return proxy.hostname, proxy.port or http.client.HTTP_PORT
    except (OSError, ValueError):
        pass
    return None


class _VerifiedIMAP(imaplib.IMAP4_SSL):
    """Select a route only after both TCP and verified TLS have succeeded."""

    def _create_socket(self, timeout):
        deadline = time.monotonic() + timeout
        proxy = _system_proxy(self.host, self.port)
        # Reserve part of the existing connect budget for a tunnel even if
        # every direct route silently drops packets.
        direct_end = deadline - min(timeout * 0.4, 10) if proxy else deadline
        try:
            return self._direct_socket(timeout, direct_end)
        except OSError as exc:
            if not proxy or (
                isinstance(exc, ssl.SSLError) and not isinstance(exc, ssl.SSLEOFError)
            ):
                raise
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("imap_connect_timeout")
        if (
            not self.ssl_context.check_hostname
            or self.ssl_context.verify_mode != ssl.CERT_REQUIRED
        ):
            raise ssl.SSLError("imap_tls_verification_required")
        # CONNECT carries only the server address. HTTPSConnection authenticates
        # the IMAP destination with its original hostname before imaplib can LOGIN.
        tunnel = http.client.HTTPSConnection(
            *proxy, timeout=remaining, context=self.ssl_context
        )
        try:
            tunnel.set_tunnel(self.host, self.port)
            tunnel.connect()
            secure = tunnel.sock
            secure.settimeout(timeout)
            tunnel.sock = None  # imaplib now owns the TLS socket.
            return secure
        except ssl.SSLError:
            raise
        except (OSError, http.client.HTTPException, ValueError):
            raise ConnectionError("imap_proxy_failed") from None
        finally:
            tunnel.close()

    def _direct_socket(self, timeout, deadline):
        addresses = _addresses(self.host, self.port)
        for index, (family, kind, proto, _, address) in enumerate(addresses):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("imap_connect_timeout")
            last = index == len(addresses) - 1
            # Reserve time for a second family if the first route silently drops packets.
            attempt_end = deadline if last else min(deadline, time.monotonic() + 10)
            try:
                with socket.socket(family, kind, proto) as raw:
                    raw.settimeout(max(0.001, attempt_end - time.monotonic()))
                    raw.connect(address)
                    raw.settimeout(max(0.001, attempt_end - time.monotonic()))
                    secure = self.ssl_context.wrap_socket(
                        raw, server_hostname=self.host
                    )
            except ssl.SSLEOFError:
                if last:
                    raise
                continue
            except ssl.SSLError:
                # In particular, never work around a failed certificate check.
                raise
            except OSError as exc:
                if last:
                    raise ConnectionError("imap_connection_failed") from exc
                continue
            secure.settimeout(timeout)
            return secure


class Imap:
    def __init__(self, host, user, password, port=993, folder="INBOX", context=None):
        validate_imap(host, user, password, port, folder)
        self.host, self.user, self.password, self.port, self.folder = (
            host,
            user,
            password,
            port,
            folder,
        )
        self.context = context or ssl.create_default_context()

    def identity(self):
        return f"{self.user}@{self.host}:{self.port}/{self.folder}"

    @property
    def login_name(self):
        # imaplib quotes the password, but passes the username through unchanged.
        return (
            self.user
            if re.fullmatch(r"[A-Za-z0-9_+.@-]+", self.user)
            else quoted(self.user)
        )

    def items(self, limit, previous):
        folder = quoted(self.folder)
        with _VerifiedIMAP(
            self.host, self.port, ssl_context=self.context, timeout=25
        ) as server:
            try:
                ok(server.login(self.login_name, self.password))
            except imaplib.IMAP4.abort:
                raise
            except imaplib.IMAP4.error:
                raise RuntimeError("imap_login_rejected") from None
            caps = getattr(server, "capabilities", None)
            has_id_cap = isinstance(caps, (tuple, list, set, frozenset)) and any(
                str(c).upper() == "ID" for c in caps
            )
            if has_id_cap or self.host.lower().endswith(_NETEASE_SUFFIXES):
                try:
                    server.xatom(
                        "ID", '("name" "Oddot" "version" "1.0" "vendor" "Oddot")'
                    )
                except Exception:
                    pass
            select_data = ok(server.select(folder, readonly=True))
            validity = server.response("UIDVALIDITY")[1][0]
            if not validity or not validity.isdigit():
                raise RuntimeError("imap_uidvalidity")
            exists = 0
            if select_data and select_data[0]:
                raw_exists = (
                    select_data[0].decode("ascii", "ignore")
                    if isinstance(select_data[0], (bytes, bytearray))
                    else str(select_data[0])
                ).strip()
                if raw_exists.isdigit():
                    exists = int(raw_exists)
            if exists > 5000:
                start_seq = max(1, exists - max(limit * 4, 200) + 1)
                try:
                    search_data = ok(server.uid("SEARCH", None, f"{start_seq}:*"))
                except (RuntimeError, imaplib.IMAP4.error):
                    search_data = ok(server.uid("SEARCH", None, "ALL"))
            else:
                search_data = ok(server.uid("SEARCH", None, "ALL"))
            uids = (search_data[0] or b"").split() if search_data else []
            for uid in reversed(uids[-limit:]):
                if not uid.isdigit():
                    raise RuntimeError("imap_uid")
                key = (validity + b":" + uid).decode()
                if key in previous:
                    yield previous[key]
                    continue
                part = ok(server.uid("FETCH", uid, "(UID BODY.PEEK[])"))
                raw = next(
                    (
                        x[1]
                        for x in part
                        if isinstance(x, tuple)
                        and re.search(rb"\bUID " + uid + rb"\b", x[0])
                    ),
                    None,
                )
                if not raw:
                    raise RuntimeError("imap_fetch")
                yield parse(raw, key, self.user, folder=self.folder)
