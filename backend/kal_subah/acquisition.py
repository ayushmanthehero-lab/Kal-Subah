"""Bounded HTTPS fetching from a registered source, with DNS pinning.

Redirects are revalidated. Connections go to a validated public IP while TLS
still validates the registered hostname. Parent-supplied arbitrary URLs are
never fetched. Fetched content is inert data and never executable instructions.
"""
from __future__ import annotations

import hashlib
import http.client
import io
import tempfile
import ipaddress
import re
import socket
import ssl
import time
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urlunsplit

from .settings import Settings


class FetchError(ValueError):
    pass


def canonical_url(url: str, allowed_hosts: list[str]) -> str:
    if not isinstance(url, str) or len(url) > 2048 or re.search(r"[\x00-\x20\x7f\\]", url):
        raise FetchError("URL contains invalid characters or is too long")
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").encode("idna").decode("ascii").lower().rstrip(".")
        hosts = [h.encode("idna").decode("ascii").lower().rstrip(".") for h in allowed_hosts]
        if parsed.scheme != "https" or parsed.username or parsed.password or parsed.port not in (None, 443):
            raise FetchError("Only HTTPS on port 443 without embedded credentials is supported")
        if not host or host not in hosts:
            raise FetchError("URL hostname is not registered for this source")
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            raise FetchError("IP-address URLs are not allowed")
        return urlunsplit(("https", host, parsed.path or "/", parsed.query, ""))
    except (UnicodeError, ValueError) as exc:
        if isinstance(exc, FetchError):
            raise
        raise FetchError("Invalid source URL") from exc


def public_addresses(host: str) -> list[str]:
    try:
        records = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise FetchError("Source hostname could not be resolved") from exc
    addresses = sorted({item[4][0] for item in records})
    if not addresses or any(not (address := ipaddress.ip_address(ip)).is_global
                            or address.is_multicast or address.is_reserved or address.is_unspecified
                            for ip in addresses):
        raise FetchError("Source resolves to a non-public or reserved address")
    return addresses


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, hostname: str, ip: str, timeout: float):
        super().__init__(hostname, 443, timeout=timeout, context=ssl.create_default_context())
        self._pinned_ip = ip

    def connect(self) -> None:
        raw = socket.create_connection((self._pinned_ip, 443), self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except Exception:
            raw.close()
            raise


@dataclass
class Download:
    url: str
    content: bytes | tempfile.SpooledTemporaryFile
    content_type: str
    sha256: str
    etag: str | None = None

    def size(self):
        if isinstance(self.content, bytes):
            return len(self.content)
        size = self.content.seek(0, 2)
        self.content.seek(0)
        return size

    def fingerprint(self):
        if isinstance(self.content, bytes):
            return hashlib.sha256(self.content).hexdigest()
        self.content.seek(0)
        digest = hashlib.file_digest(self.content, "sha256").hexdigest()
        self.content.seek(0)
        return digest


def download(url: str, source: dict, settings: Settings) -> Download:
    allowed = source.get("allowed_hosts", [])
    current = canonical_url(url, allowed)
    deadline = time.monotonic() + settings.max_fetch_seconds
    for _ in range(4):
        parsed = urlsplit(current)
        if source.get("public_media"):
            from .public_sites import public_path
            if not public_path(current):
                raise FetchError("Private or non-document route")
        hostname = parsed.hostname or ""
        ips = public_addresses(hostname)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise FetchError("Source download timed out")
        conn = _PinnedHTTPS(hostname, ips[0], max(0.1, remaining))
        path = urlunsplit(("", "", parsed.path or "/", parsed.query, ""))
        try:
            conn.request("GET", path, headers={"Host": hostname, "User-Agent": "KalSubah/1.0 (+school-notice-verification; bounded pilot)", "Accept": "application/pdf,text/html,text/plain"+(",image/png,image/jpeg" if source.get("public_media") else ""), "Accept-Encoding": "identity"})
            response = conn.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                if not location:
                    raise FetchError("Source redirect has no destination")
                current = canonical_url(urljoin(current, location), allowed)
                continue
            if response.status != 200:
                raise FetchError(f"Source returned HTTP {response.status}")
            if response.getheader("Content-Encoding", "identity").lower() not in ("", "identity"):
                raise FetchError("Compressed source responses are not accepted by this bounded fetcher")
            length = response.getheader("Content-Length")
            if length and int(length) > settings.max_download_bytes:
                raise FetchError("Document exceeds the configured download safety budget")
            spool = tempfile.SpooledTemporaryFile(max_size=1_048_576, mode="w+b")
            digest = hashlib.sha256()
            count = 0
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise FetchError("Source download timed out")
                if conn.sock:
                    conn.sock.settimeout(max(0.1, remaining))
                chunk = response.read(min(65536, settings.max_download_bytes - count + 1))
                if not chunk:
                    break
                count += len(chunk)
                if count > settings.max_download_bytes:
                    raise FetchError("Document exceeds the configured download safety budget")
                spool.write(chunk)
                digest.update(chunk)
            spool.seek(0)
            if not count:
                raise FetchError("Source returned an empty document")
            content_type = response.getheader("Content-Type", "").split(";")[0].lower()
            if spool.read(5) == b"%PDF-":
                content_type = "application/pdf"
            spool.seek(0)
            header=spool.read(8)
            if source.get("public_media") and header.startswith((b"\x89PNG\r\n\x1a\n",b"\xff\xd8\xff")):
                content_type="image/png" if header.startswith(b"\x89PNG") else "image/jpeg"
            elif content_type not in ("application/pdf", "text/html", "text/plain", "application/xhtml+xml"):
                raise FetchError("Only PDF, HTML, and plain-text source documents are supported")
            spool.seek(0)
            if count > 1_048_576 and content_type == "application/pdf":
                content = spool
                spool = None
            else:
                content = spool.read()
            return Download(current, content, content_type, digest.hexdigest(), response.getheader("ETag"))
        except (OSError, http.client.HTTPException) as exc:
            raise FetchError("Source could not be downloaded securely; no status was inferred") from exc
        finally:
            if "spool" in locals() and spool is not None:
                spool.close()
            conn.close()
    raise FetchError("Too many redirects")


class _ReadableHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.parts: list[str] = []
        self.links: list[tuple[str, str]] = []
        self.current_link: str | None = None
        self.link_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style", "noscript"):
            self.skip += 1
        if not self.skip and tag == "a":
            self.current_link = dict(attrs).get("href")
            self.link_parts = []

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "noscript") and self.skip:
            self.skip -= 1
        if tag == "a" and self.current_link:
            self.links.append((self.current_link, " ".join(self.link_parts)))
            self.current_link = None

    def handle_data(self, data: str) -> None:
        if not self.skip and data.strip():
            self.parts.append(data.strip())
            if self.current_link:
                self.link_parts.append(data.strip())


def extract_text(result: Download, settings: Settings) -> tuple[str, int]:
    if result.content_type == "application/pdf":
        from pypdf import PdfReader
        try:
            reader = PdfReader(io.BytesIO(result.content) if isinstance(result.content, bytes) else result.content)
            if reader.is_encrypted:
                raise FetchError("Encrypted PDFs require an accessible public original")
            if not 1 <= len(reader.pages) <= settings.max_pdf_pages:
                raise FetchError(f"PDF has {len(reader.pages)} pages. Expected 1 to {settings.max_pdf_pages} pages")
            pages = []
            chars = 0
            for start in range(0, len(reader.pages), 20):
                batch = []
                for index in range(start, min(start + 20, len(reader.pages))):
                    value = reader.pages[index].extract_text() or ""
                    chars += len(value)
                    if chars > settings.max_document_chars:
                        raise FetchError("PDF text exceeds the extraction safety budget")
                    batch.append(f"[Page {index+1}]\n{value}")
                pages.append("\n\n".join(batch))
            text = "\n\n".join(pages)
            if len(text) > settings.max_document_chars:
                raise FetchError("Document contains too much text; split it into independently reviewed notices")
            meaningful = re.sub(r"\[Page \d+\]|\s+", "", text)
            return (text if len(meaningful) >= 30 else ""), len(reader.pages)
        except FetchError:
            raise
        except Exception as exc:
            raise FetchError("PDF text could not be read; it may be scanned or damaged") from exc
    text = result.content.decode("utf-8", errors="replace")
    if result.content_type in ("text/html", "application/xhtml+xml"):
        parser = _ReadableHTML()
        parser.feed(text)
        text = "\n".join(parser.parts)
    if len(text) > settings.max_document_chars:
        raise FetchError("Source text exceeds the configured document limit")
    return text.strip(), 1


def discover_links(result: Download, source: dict, settings: Settings) -> list[str]:
    if result.content_type == "application/pdf":
        return [result.url]
    parser = _ReadableHTML()
    parser.feed(result.content.decode("utf-8", errors="replace"))
    pattern_text = source.get("link_pattern", "")
    # The configured pattern is a bounded literal keyword list, never arbitrary
    # user regex. This avoids catastrophic regex backtracking on untrusted pages.
    keywords = [x.strip().casefold() for x in pattern_text.split("|") if x.strip()]
    if not keywords or any(len(k) > 80 for k in keywords) or len(keywords) > 30:
        raise FetchError("Configure 1–30 literal link keywords separated by |")
    links: list[str] = []
    for href, label in parser.links:
        if any(k in (href + " " + label).casefold() for k in keywords):
            try:
                link = canonical_url(urljoin(result.url, href), source.get("allowed_hosts", []))
            except FetchError:
                continue
            if link not in links:
                links.append(link)
    if len(links) > settings.max_links_per_check:
        raise FetchError("Too many matching links for one bounded check. Narrow the source keywords or listing page; coverage was not marked healthy")
    if not links:
        raise FetchError("No matching notice links found. Source layout or coverage requires reviewer confirmation")
    return links
