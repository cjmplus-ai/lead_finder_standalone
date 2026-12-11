"""Safe HTTP HTML fetcher and corporate email extractor."""

from __future__ import annotations

import html
import ipaddress
import logging
import re
import socket
from dataclasses import dataclass
from urllib.parse import unquote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

MAX_RESPONSE_BYTES = 2 * 1024 * 1024  # 2 MB safety cap
MAX_REDIRECTS = 3
MAX_SUBPAGES = 5

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

EMAIL_REGEX = re.compile(
    r"\b[a-zA-Z0-9][a-zA-Z0-9._%+-]{0,63}@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,24}\b"
)

BLOCKED_FILE_EXTENSIONS: tuple[str, ...] = (
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".svg",
    ".ico",
    ".css",
    ".js",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".pdf",
    ".zip",
    ".mp4",
    ".mp3",
)

IGNORED_EMAIL_DOMAINS: set[str] = {
    "example.com",
    "example.org",
    "example.net",
    "sentry.io",
    "sentry-next.wixpress.com",
    "wixpress.com",
    "wix.com",
    "squarespace.com",
    "godaddy.com",
    "yourdomain.com",
    "domain.com",
    "email.com",
    "test.com",
    "schema.org",
    "w3.org",
    "noreply.github.com",
    "misitio.com",
    "empresa.com",
    "tusitio.com",
    "tudominio.com",
    "suempresa.com",
    "sudominio.com",
    "ejemplo.com",
    "ejemplo.es",
    "correo.com",
    "email.co",
    "yandex.com",
    "yandex.ru",
}

IGNORED_PLACEHOLDER_LOCALS: set[str] = {
    "nombre",
    "nombre.apellido",
    "ejemplo",
    "tucorreo",
    "tuemail",
    "usuario",
    "user",
    "test",
    "example",
    "demo",
    "email",
}

CONTACT_PATHS: tuple[str, ...] = (
    "/contacto",
    "/contact",
    "/contactenos",
    "/nosotros",
    "/quienes-somos",
    "/acerca",
)

LINK_HINT_RE = re.compile(
    r"(contact|contacto|nosotros|quienes|acerca|about|escribenos)", re.IGNORECASE
)


@dataclass(frozen=True)
class ScrapeOutcome:
    """Result of scraping a corporate site and its contact pages for emails."""

    emails: list[str]
    pages_checked: int
    reachable: bool
    error: str = ""


def _is_public_ip(ip_str: str) -> bool:
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return not (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def is_safe_public_url(url: str) -> bool:
    """Validate HTTP(S) scheme, non-credential authority, and public DNS resolution (anti-SSRF)."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False
    if parsed.username or parsed.password:
        return False

    hostname = parsed.hostname.lower()
    if hostname == "localhost" or hostname.endswith((".local", ".internal", ".localhost")):
        return False

    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror:
        return False

    if not infos:
        return False

    return all(_is_public_ip(info[4][0]) for info in infos if info[4])


def _safe_fetch_html(
    session: requests.Session, url: str, timeout: int = 10
) -> tuple[str, str]:
    """Fetch HTML safely with manual redirect validation and byte size cap."""
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        if not is_safe_public_url(current):
            raise ValueError(f"URL bloqueada por política de seguridad: {current}")

        resp = session.get(
            current,
            timeout=timeout,
            allow_redirects=False,
            stream=True,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "es-CO,es;q=0.9,en;q=0.8",
            },
        )
        if 300 <= resp.status_code < 400 and resp.headers.get("Location"):
            next_url = urljoin(current, resp.headers["Location"])
            resp.close()
            current = next_url
            continue

        try:
            resp.raise_for_status()
            ctype = resp.headers.get("Content-Type", "").lower()
            if ctype and not any(
                t in ctype for t in ("text/html", "application/xhtml", "text/plain")
            ):
                return current, ""

            chunks: list[bytes] = []
            total = 0
            for chunk in resp.iter_content(chunk_size=16384):
                if not chunk:
                    continue
                total += len(chunk)
                if total > MAX_RESPONSE_BYTES:
                    chunks.append(chunk[: MAX_RESPONSE_BYTES - (total - len(chunk))])
                    break
                chunks.append(chunk)

            raw = b"".join(chunks)
            encoding = resp.encoding or resp.apparent_encoding or "utf-8"
            return current, raw.decode(encoding, errors="replace")
        finally:
            resp.close()

    raise ValueError(f"Demasiadas redirecciones al consultar {url}")


def _is_valid_candidate_email(email: str) -> bool:
    clean = email.strip().lower()
    if not clean or ".." in clean or clean.startswith(".") or clean.endswith("."):
        return False
    if any(clean.endswith(ext) for ext in BLOCKED_FILE_EXTENSIONS):
        return False
    local, _, domain = clean.partition("@")
    if not local or not domain or "." not in domain:
        return False
    if local in IGNORED_PLACEHOLDER_LOCALS:
        return False
    if domain in IGNORED_EMAIL_DOMAINS:
        return False
    if any(domain.endswith(f".{bad}") for bad in IGNORED_EMAIL_DOMAINS):
        return False
    return True


def extract_emails_from_html(raw_html: str, site_host: str = "") -> list[str]:
    """Extract and rank emails from mailto links and HTML text."""
    if not raw_html:
        return []

    found: list[str] = []
    seen: set[str] = set()

    soup = BeautifulSoup(raw_html, "html.parser")
    for tag in soup.find_all("a", href=True):
        href = str(tag["href"]).strip()
        if href.lower().startswith("mailto:"):
            addr = unquote(href[7:].split("?", 1)[0]).strip().lower()
            if _is_valid_candidate_email(addr) and addr not in seen:
                seen.add(addr)
                found.append(addr)

    decoded_html = html.unescape(raw_html)
    for match in EMAIL_REGEX.findall(decoded_html):
        addr = match.strip().lower()
        if _is_valid_candidate_email(addr) and addr not in seen:
            seen.add(addr)
            found.append(addr)

    root_host = site_host.lower().removeprefix("www.")
    if root_host:
        found.sort(
            key=lambda e: (
                0 if e.endswith(f"@{root_host}") or f".{root_host}" in e else 1,
                0 if e.startswith(("contacto@", "ventas@", "comercial@", "gerencia@", "info@")) else 1,
            )
        )
    return found


def _discover_contact_urls(base_url: str, raw_html: str) -> list[str]:
    parsed_base = urlparse(base_url)
    origin = f"{parsed_base.scheme}://{parsed_base.netloc}"
    base_host = (parsed_base.hostname or "").lower().removeprefix("www.")

    candidates: list[str] = []
    seen: set[str] = {base_url.rstrip("/")}

    if raw_html:
        soup = BeautifulSoup(raw_html, "html.parser")
        for tag in soup.find_all("a", href=True):
            href = str(tag["href"]).strip()
            text = tag.get_text(" ", strip=True)
            if href.startswith(("mailto:", "tel:", "javascript:", "#")):
                continue
            if LINK_HINT_RE.search(href) or LINK_HINT_RE.search(text):
                full = urljoin(base_url, href).split("#", 1)[0].rstrip("/")
                host = (urlparse(full).hostname or "").lower().removeprefix("www.")
                if host == base_host and full not in seen:
                    seen.add(full)
                    candidates.append(full)

    if origin.rstrip("/") not in seen:
        seen.add(origin.rstrip("/"))
        candidates.append(origin)

    for path in CONTACT_PATHS:
        full = urljoin(origin, path).rstrip("/")
        if full not in seen:
            seen.add(full)
            candidates.append(full)

    return candidates[:MAX_SUBPAGES]


def scrape_emails(url: str, timeout: int = 10) -> ScrapeOutcome:
    """Fetch landing URL and contact/about subpages to extract valid emails."""
    pages_checked = 0
    session = requests.Session()
    try:
        final_url, landing_html = _safe_fetch_html(session, url, timeout=timeout)
        pages_checked += 1
    except Exception as exc:
        logger.debug("Error fetching %s: %s", url, exc)
        session.close()
        return ScrapeOutcome(emails=[], pages_checked=0, reachable=False, error=str(exc))

    host = urlparse(final_url).hostname or ""
    emails = extract_emails_from_html(landing_html, site_host=host)
    if emails:
        session.close()
        return ScrapeOutcome(emails=emails, pages_checked=pages_checked, reachable=True)

    for sub_url in _discover_contact_urls(final_url, landing_html):
        try:
            sub_final, sub_html = _safe_fetch_html(session, sub_url, timeout=timeout)
            pages_checked += 1
            sub_emails = extract_emails_from_html(
                sub_html, site_host=urlparse(sub_final).hostname or host
            )
            if sub_emails:
                session.close()
                return ScrapeOutcome(
                    emails=sub_emails, pages_checked=pages_checked, reachable=True
                )
        except Exception:
            continue

    session.close()
    return ScrapeOutcome(emails=[], pages_checked=pages_checked, reachable=True)
