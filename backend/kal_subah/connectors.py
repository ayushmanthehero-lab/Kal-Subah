"""Bounded discovery for explicitly registered public school-notice sources.

These adapters discover *publications*, not school instructions. They never
approve a document, infer attendance, or retire an older approved instruction.
MAMS pagination is checked in full before applying the recent-publication
window. Delhi's public index is a rolling public index, not its complete archive
or the authenticated circular system. Its coverage description says so.

Every request still goes through acquisition.download: exact registered HTTPS
hosts, public-address DNS checks, TLS verification, redirect validation and byte
limits. HTML is parsed as data; JavaScript, forms and private logins are not run.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from typing import Callable
from urllib.parse import parse_qs, urljoin, urlsplit
from zoneinfo import ZoneInfo

from .acquisition import Download, FetchError, canonical_url, download
from .settings import Settings


Fetch = Callable[[str, dict, Settings], Download]
_HTML_TYPES = {"text/html", "application/xhtml+xml"}
_DATE = r"(?:\d{1,2}[-/]\d{1,2}[-/]\d{4}|\d{4}-\d{2}-\d{2})"
MAX_DISCOVERY_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True)
class ListingResult:
    document_urls: list[str]
    listing_sha256: str
    checked_pages: list[str]
    coverage_note: str
    discovered_count: int
    excluded_count: int
    window_start: str | None
    oldest_listing_date: str | None
    selected_count: int
    listing_scope: str
    recent_count: int | None = None
    alternate_rows: dict[str, list[str]] = field(default_factory=dict)

    def source_metadata(self) -> dict:
        """Safe operational metadata; document content is collected separately."""
        result = asdict(self)
        result.pop("document_urls")
        result.pop("alternate_rows", None)
        return result


@dataclass
class _Row:
    cells: list[str] = field(default_factory=list)
    parts: list[str] = field(default_factory=list)


@dataclass
class _Link:
    href: str
    text: str
    row: _Row | None = None
    title: str = ""


class _Page(HTMLParser):
    """Collect inert anchors, document embeds and table cells, including nesting."""

    def __init__(self, content: bytes):
        super().__init__(convert_charrefs=True)
        self.links: list[_Link] = []
        self.embeds: list[str] = []
        self.parts: list[str] = []
        self.base: str | None = None
        self._rows: list[_Row] = []
        self._cells: list[tuple[_Row, list[str]]] = []
        self._anchor: _Link | None = None
        self._anchor_parts: list[str] = []
        self._skip = 0
        self.feed(content.decode("utf-8", errors="replace"))
        self.close()

    @property
    def text(self) -> str:
        return " ".join(self.parts)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs = dict(attrs)
        if tag in {"script", "style", "noscript", "template"}:
            self._skip += 1
        if self._skip:
            return
        if tag == "base" and attrs.get("href"):
            if self.base is not None and self.base != attrs["href"]:
                raise FetchError("Listing has ambiguous base URLs")
            self.base = attrs["href"]
        elif tag == "tr":
            if len(self._rows) >= 32:
                raise FetchError("Listing table nesting exceeds the parser limit")
            self._rows.append(_Row())
        elif tag in {"td", "th"} and self._rows:
            if len(self._cells) >= 32:
                raise FetchError("Listing cell nesting exceeds the parser limit")
            self._cells.append((self._rows[-1], []))
        elif tag == "a" and attrs.get("href"):
            self._anchor = _Link(attrs["href"], "", self._rows[-1] if self._rows else None,
                                 attrs.get("title") or "")
            self._anchor_parts = []
        elif tag in {"iframe", "embed", "object"}:
            target = attrs.get("data" if tag == "object" else "src")
            if target:
                self.embeds.append(target)

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "template"} and self._skip:
            self._skip -= 1
            return
        if self._skip:
            return
        if tag == "a" and self._anchor is not None:
            if len(self.links) >= 10_000:
                raise FetchError("Listing link count exceeds the parser limit")
            self._anchor.text = " ".join(self._anchor_parts)
            self.links.append(self._anchor)
            self._anchor = None
        elif tag in {"td", "th"} and self._cells:
            row, parts = self._cells.pop()
            row.cells.append(" ".join(parts))
        elif tag == "tr" and self._rows:
            self._rows.pop()

    def handle_data(self, data: str) -> None:
        if self._skip or not data.strip():
            return
        data = " ".join(data.split())
        self.parts.append(data)
        for row in self._rows:
            row.parts.append(data)
        for _, parts in self._cells:
            parts.append(data)
        if self._anchor is not None:
            self._anchor_parts.append(data)


@dataclass(frozen=True)
class _Entry:
    url: str
    published: date | None
    title: str
    position: int | None = None


def _integer(source: dict, key: str, default: int, low: int, high: int) -> int:
    value = source.get(key, default)
    if type(value) is not int or not low <= value <= high:
        raise FetchError(f"{key} must be an integer from {low} to {high}")
    return value


def _keywords(source: dict) -> list[str]:
    value = source.get("link_pattern", ".pdf")
    if not isinstance(value, str):
        raise FetchError("Configure literal document-link keywords separated by |")
    parts = [part.strip().casefold() for part in value.split("|")]
    if not 1 <= len(parts) <= 30 or any(not part or len(part) > 80 for part in parts):
        raise FetchError("Configure 1–30 literal link keywords, each at most 80 characters")
    return parts


def _matches(link: _Link, keywords: list[str]) -> bool:
    haystack = (link.href + " " + link.text + " " + link.title).casefold()
    return any(keyword in haystack for keyword in keywords)


def _date(value: str) -> date:
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return date.fromisoformat(value)
        return datetime.strptime(value.replace("/", "-"), "%d-%m-%Y").date()
    except ValueError as exc:
        raise FetchError("An official listing has an invalid publication date; review its layout") from exc


def _pdf_path(url: str) -> bool:
    return urlsplit(url).path.casefold().endswith(".pdf")


def _base(page: _Page, result: Download, source: dict) -> str:
    return canonical_url(urljoin(result.url, page.base), source["allowed_hosts"]) if page.base else result.url


class _Session:
    def __init__(self, source: dict, config: Settings, fetch: Fetch, seconds: float):
        self.source, self.config, self.fetch = source, config, fetch
        self.deadline = time.monotonic() + seconds
        self.results: dict[str, Download] = {}
        self.total_bytes = 0

    def get(self, url: str, *, refresh: bool = False) -> Download:
        url = canonical_url(url, self.source.get("allowed_hosts", []))
        if not refresh and url in self.results:
            return self.results[url]
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise FetchError("Public source discovery exceeded its time budget; no complete check was recorded")
        config = replace(self.config, max_fetch_seconds=min(self.config.max_fetch_seconds, remaining))
        result = self.fetch(url, self.source, config)
        self.total_bytes += result.size()
        if self.total_bytes > MAX_DISCOVERY_BYTES:
            raise FetchError("Public source discovery exceeded its aggregate byte budget; no complete check was recorded")
        # Also validate injectable fetchers' final URLs. Production download
        # independently checks every redirect and pins public DNS addresses.
        canonical_url(result.url, self.source.get("allowed_hosts", []))
        if time.monotonic() > self.deadline:
            raise FetchError("Public source discovery exceeded its time budget; no complete check was recorded")
        self.results[url] = result
        return result


def _html(result: Download) -> _Page:
    if result.content_type not in _HTML_TYPES:
        raise FetchError("Configure an HTML notice-listing page, not a single PDF or a login response")
    return _Page(result.content)


def _resolve_document_url(url: str, session: _Session, visited: frozenset[str] = frozenset()) -> str:
    url = canonical_url(url, session.source["allowed_hosts"])
    if _pdf_path(url):
        return url  # The service downloads and validates the actual document.
    if url in visited or len(visited) >= 3:
        raise FetchError("Circular wrapper loop or depth limit reached; inspect the official document")
    result = session.get(url)
    if result.content_type == "application/pdf":
        return result.url
    page = _html(result)
    base = _base(page, result, session.source)
    candidates = list(page.embeds)
    candidates.extend(link.href for link in page.links if _pdf_path(urljoin(base, link.href)))
    # Do not ignore a non-registered embed then guess that another link is the
    # original. A reviewer must correct the registered source or wrapper.
    targets = list(dict.fromkeys(canonical_url(urljoin(base, href), session.source["allowed_hosts"])
                                 for href in candidates))
    if len(targets) != 1:
        raise FetchError("Circular wrapper must identify exactly one registered PDF; JavaScript/private viewers need manual review")
    return _resolve_document_url(targets[0], session, visited | {url})


def resolve_document_url(url: str, source: dict, settings: Settings, fetch: Fetch = download) -> str:
    """Resolve a public wrapper without executing scripts or trusting its URLs."""
    return _resolve_document_url(url, _Session(source, settings, fetch, 90))


def _mams_page(result: Download, source: dict) -> tuple[list[_Entry], dict[int, str], tuple[int, int, int]]:
    page = _html(result)
    base = _base(page, result, source)
    match = re.search(r"Total\s+Records\s*:\s*(\d+)\s*\|?\s*Page\s+(\d+)\s+of\s+(\d+)", page.text, re.I)
    if not match:
        raise FetchError("MAMS pagination total is missing; the source layout needs review")
    total, current, pages = map(int, match.groups())
    if not 1 <= current <= pages or total > 10_000:
        raise FetchError("MAMS pagination metadata is inconsistent")
    entries: list[_Entry] = []
    seen_rows: set[int] = set()
    pagination: dict[int, str] = {}
    listing_path = urlsplit(source["url"]).path
    for link in page.links:
        absolute = urljoin(base, link.href)
        parts = urlsplit(absolute)
        query = parse_qs(parts.query)
        if parts.path == listing_path and "page" in query:
            values = query["page"]
            if len(values) != 1 or not values[0].isdigit():
                raise FetchError("MAMS pagination URL is malformed")
            number = int(values[0])
            # The actual public page renders a Previous link to ?page=0 on
            # page 1. Boundary controls are not extra archive pages. Do not
            # request them, and still require every advertised page 1..N.
            label = link.text.strip().casefold()
            if (number == 0 and current == 1 and label == "previous") or (
                    number == pages + 1 and current == pages and label == "next"):
                continue
            if not 1 <= number <= pages:
                raise FetchError("MAMS pagination link exceeds its advertised last page")
            pagination[number] = canonical_url(absolute, source["allowed_hosts"])
        if not (re.search(r"/(?:admin/)?uploads?/circulars/", parts.path, re.I) and _pdf_path(absolute)):
            continue
        url = canonical_url(absolute, source["allowed_hosts"])
        row = link.row
        if row is None or len(row.cells) < 3:
            raise FetchError("MAMS circular is missing its dated table row")
        dates = [cell for cell in row.cells if re.fullmatch(_DATE, cell)]
        if len(dates) != 1 or not row.cells[0].isdigit():
            raise FetchError("MAMS circular has an ambiguous publication date or row number")
        position = int(row.cells[0])
        if position in seen_rows:
            raise FetchError("MAMS row has more than one circular; source layout needs review")
        seen_rows.add(position)
        entries.append(_Entry(url, _date(dates[0]), row.cells[1], position))
    if total and not entries:
        raise FetchError("No MAMS circular rows found; an empty parse cannot establish source coverage")
    return entries, pagination, (total, current, pages)


def _mams(session: _Session, max_pages: int) -> tuple[list[_Entry], list[Download], str]:
    first = session.get(session.source["url"])
    entries, links, metadata = _mams_page(first, session.source)
    total, page_number, page_count = metadata
    if page_number != 1:
        raise FetchError("MAMS monitoring must start at page 1 so new notices cannot be skipped")
    if page_count > max_pages:
        raise FetchError("MAMS archive exceeds the configured page limit; increase the reviewed bound before monitoring")
    first_signature = (metadata, entries)
    checked = {1: first}
    all_entries = list(entries)
    pending = dict(links)
    while len(checked) < page_count:
        available = sorted(number for number in pending if number not in checked)
        if not available:
            raise FetchError("MAMS pagination omits an advertised page; no complete check was recorded")
        number = available[0]
        result = session.get(pending.pop(number))
        current_entries, more_links, current_metadata = _mams_page(result, session.source)
        if current_metadata != (total, number, page_count):
            raise FetchError("MAMS pagination changed or returned the wrong page during collection; retry the whole check")
        checked[number] = result
        all_entries.extend(current_entries)
        for n, url in more_links.items():
            pending.setdefault(n, url)
    positions = [entry.position for entry in all_entries]
    if sorted(positions) != list(range(1, total + 1)):
        raise FetchError("MAMS circular rows are missing or repeated across pages; no complete check was recorded")
    if page_count > 1:
        # A newly inserted first row can shift every subsequent page. Compare
        # document identities, dates and pagination after traversal, ignoring
        # irrelevant rotating HTML widgets or request tokens.
        after = session.get(session.source["url"], refresh=True)
        after_entries, _, after_metadata = _mams_page(after, session.source)
        if (after_metadata, after_entries) != first_signature:
            raise FetchError("MAMS listing changed during pagination; retry the whole check")
    return all_entries, [checked[n] for n in sorted(checked)], "public_archive"


def _delhi(session: _Session, max_pages: int) -> tuple[list[_Entry], list[Download], str]:
    """Read the current public index only; never imply authenticated coverage."""
    result = session.get(session.source["url"])
    page = _html(result)
    base = _base(page, result, session.source)
    entries: list[_Entry] = []
    for link in page.links:
        absolute = urljoin(base, link.href)
        path = urlsplit(absolute).path.casefold()
        if not (path.endswith("/frmcircular_pdf_file.aspx") or _pdf_path(absolute)):
            continue
        # Labels contain dates in both the subject and the Upload Date field.
        # Only the explicit publication metadata may select a discovery window.
        label = " ".join((link.text + " " + link.title).split())
        published_match = re.search(r"Upload\s+Date\s*[-:–—]\s*(" + _DATE + r")", label, re.I)
        if not published_match:
            raise FetchError("Delhi circular is missing its upload date; source layout needs review")
        entries.append(_Entry(canonical_url(absolute, session.source["allowed_hosts"]),
                              _date(published_match.group(1)), label))
    if not entries:
        raise FetchError("No dated Delhi public circulars found; source layout or access needs review")
    # This adapter deliberately monitors one identified rolling index. If the
    # publisher introduces a visible paginator, fail until it is supported.
    for link in page.links:
        absolute = urljoin(base, link.href)
        if urlsplit(absolute).path == urlsplit(result.url).path and parse_qs(urlsplit(absolute).query).get("page"):
            raise FetchError("Delhi public index now advertises pagination; update the connector before claiming complete coverage")
        if link.href.casefold().startswith("javascript:") and re.fullmatch(r"next|last|\d+", link.text.strip(), re.I):
            raise FetchError("Delhi public index uses unsupported interactive pagination")
    return entries, [result], "public_index"


def collect_listing(source: dict, settings: Settings, fetch: Fetch = download, *,
                    today: date | None = None, max_seconds: float = 180, pipeline: bool = False, observer=None) -> ListingResult:
    """Discover a complete configured public listing or raise, never truncate.

    The recent window selects publication dates only. It must not be used to
    expire a previously reviewed notice. First-time operation still requires
    reviewing the school calendar and older instructions that remain in force.
    """
    connector = source.get("connector_type", "generic")
    if connector not in {"generic", "mams", "delhi_doe"}:
        raise FetchError("Unknown source connector")
    max_pages = _integer(source, "max_listing_pages", 10, 1, 20)
    max_documents = _integer(source, "max_discovered_documents", 100, 1, 200)
    lookback = _integer(source, "lookback_days", 90, 1, 366)
    keywords = _keywords(source)
    session = _Session(source, settings, fetch, max_seconds)
    day = today or datetime.now(ZoneInfo("Asia/Kolkata")).date()
    cutoff = day - timedelta(days=lookback - 1)
    if connector == "mams":
        entries, pages, scope = _mams(session, max_pages)
        selected = [entry for entry in entries if entry.published >= cutoff]
        note = (f"Checked all {len(pages)} advertised public circular pages. New-document discovery includes "
                f"publication dates from {cutoff.isoformat()}. Older still-effective instructions require baseline "
                "review and are not withdrawn by this filter. Private parent messages are outside this source.")
    elif connector == "delhi_doe":
        entries, pages, scope = _delhi(session, max_pages)
        selected = [entry for entry in entries if entry.published >= cutoff
                    and any(key in (entry.title + " " + entry.url).casefold() for key in keywords)]
        note = (f"Checked the currently visible Delhi public circular index; selected titles match configured "
                f"keywords and upload dates from {cutoff.isoformat()}. This is not the full {lookback}-day archive. "
                "Authenticated and older unlisted circulars are not covered; baseline review remains necessary.")
    else:
        listing = session.get(source["url"])
        page = _html(listing)
        base = _base(page, listing, source)
        entries = [_Entry(canonical_url(urljoin(base, link.href), source["allowed_hosts"]), None, link.text)
                   for link in page.links if _matches(link, keywords)]
        if not entries:
            raise FetchError("No matching notice links found; source layout or coverage needs review")
        selected, pages, scope = list(entries), [listing], "configured_listing"
        note = ("Checked one explicitly configured public listing and its matching links. No archive, "
                "date-window or private-message completeness is implied; the reviewer must establish the baseline.")
    # Duplicate links may share one original, but duplicate URLs carrying
    # conflicting publication dates must not decide eligibility arbitrarily.
    by_url: dict[str, _Entry] = {}
    for entry in entries:
        old = by_url.get(entry.url)
        if old is not None and old.published != entry.published:
            raise FetchError("A listing assigns different publication dates to the same document URL")
        by_url.setdefault(entry.url, entry)
    selected = list({entry.url: entry for entry in selected}.values())
    recent_count = len(selected)
    if pipeline:
        # Index older public entries too. Recent notices go first.
        eligible = [entry for entry in by_url.values() if connector != "delhi_doe"
                    or any(key in (entry.title + " " + entry.url).casefold() for key in keywords)]
        recent = {entry.url for entry in selected}
        selected.extend(entry for entry in eligible if entry.url not in recent)
        cutoff = min((entry.published for entry in selected if entry.published), default=cutoff)
        note = ("Indexed all matching entries currently visible on the registered public listing, "
                "including older publications. Private and unlisted notices are outside this check.")
    if not pipeline and len(selected) > max_documents:
        raise FetchError("Selected public notices exceed max_discovered_documents; narrow the reviewed window or raise its bound")
    documents = [_resolve_document_url(entry.url, session) if connector == "delhi_doe" and not pipeline else entry.url
                 for entry in selected]
    documents = list(dict.fromkeys(documents))
    dated = [entry.published for entry in entries if entry.published is not None]
    oldest = min(dated).isoformat() if dated else None
    if connector == "delhi_doe" and oldest:
        note += f" Oldest listed upload observed: {oldest}."
    digest = hashlib.sha256(json.dumps([[page.url, page.sha256] for page in pages],
                                      ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    # Same number and date can indicate a replacement. Keep both originals.
    alternates = {}
    if connector == "mams" and pipeline:
        groups = {}
        for row in selected:
            number = re.fullmatch(r"circular\s*(?:no\.?\s*)?(\d+)", row.title.strip(), re.I)
            if number and row.published:
                groups.setdefault((row.published,number[1]),set()).add(row.url)
        for pair in groups.values():
            if len(pair) == 2 and all(len(u)<1024 for u in pair):
                left,right = sorted(pair)
                alternates[left] = [right]
                alternates[right] = [left]
                if len(alternates)>=40:
                    break
    if observer is not None:
        observer.listing(source["id"],selected)
    return ListingResult(document_urls=documents, alternate_rows=alternates, listing_sha256=digest,
                         checked_pages=[page.url for page in pages], coverage_note=note,
                         discovered_count=len(by_url), excluded_count=len(by_url) - len(selected),
                         window_start=cutoff.isoformat() if connector != "generic" else None,
                         oldest_listing_date=oldest, selected_count=len(documents), listing_scope=scope,
                         recent_count=recent_count if pipeline else None)
