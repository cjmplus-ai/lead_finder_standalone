"""Web search and URL classification (corporate vs directory vs social/noise)."""

from __future__ import annotations

import logging
import os
import re
import time
import unicodedata
from dataclasses import dataclass
from urllib.parse import urlparse

from ddgs import DDGS
from ddgs.exceptions import DDGSException, TimeoutException

logger = logging.getLogger(__name__)

DIRECTORY_DOMAINS: tuple[str, ...] = (
    "yelp.",
    "tripadvisor.",
    "paginasamarillas.",
    "amarillasinternet.",
    "laspaginasamarillas.",
    "foursquare.",
    "guiaempresas.",
    "directorioempresas.",
    "informacion-empresas.",
    "einforma.",
    "empresite.",
    "datocapital.",
    "axesor.",
    "kompass.",
    "europages.",
    "cylex.",
    "hotfrog.",
    "infobel.",
    "tuugo.",
    "yalwa.",
    "manta.",
    "yellowpages.",
    "bbb.org",
    "dnb.com",
    "zoominfo.com",
    "crunchbase.com",
    "opencorporates.com",
    "rues.org.co",
    "empresario.com.co",
    "colombiaempresas.co",
    "directorio-colombia.",
    "civico.com",
    "tupalo.com",
    "locanto.",
    "elempaque.com",
    "directorioempresarial.",
    "directorio-empresarial.",
    "manufactura-latam.com",
    "quiminet.com",
    "paginas-amarillas.",
    "informacolombia.com",
    "findinindustry.com",
    "findglocal.com",
    "todosnegocios.com",
    "laestamperia.com.co",
    "edirectorio.net",
    "colfirma.com",
)

STOPWORD_TOKENS: set[str] = {
    "de",
    "del",
    "la",
    "las",
    "los",
    "el",
    "y",
    "e",
    "en",
    "para",
    "por",
    "con",
    "sas",
    "sa",
    "ltda",
    "eu",
    "cia",
    "inc",
    "llc",
    "corp",
    "colombia",
    "co",
}

IGNORED_DOMAINS: tuple[str, ...] = (
    "facebook.com",
    "fb.com",
    "instagram.com",
    "linkedin.com",
    "twitter.com",
    "x.com",
    "tiktok.com",
    "youtube.com",
    "youtu.be",
    "pinterest.",
    "wa.me",
    "whatsapp.com",
    "t.me",
    "maps.google.",
    "google.com",
    "goo.gl",
    "maps.app.goo.gl",
    "bing.com",
    "yahoo.com",
    "wikipedia.org",
    "wikimedia.org",
    "wikidata.org",
    "play.google.com",
    "apps.apple.com",
    "apple.com",
    "mercadolibre.",
    "amazon.",
    "olx.",
    "tiendeo.",
    "linktr.ee",
    "linktree.",
    "issuu.com",
    "scribd.com",
    "slideshare.net",
    "calameo.com",
    "vimeo.com",
    "reddit.com",
    "quora.com",
    "yandex.",
)


@dataclass(frozen=True)
class SearchOutcome:
    """Result of searching for a company's official website."""

    url: str
    kind: str  # "corporate" | "directory" | "sin_web"
    source: str
    error: str = ""
    corporate_candidates: tuple[str, ...] = ()
    directory_candidates: tuple[str, ...] = ()


def _host_matches(hostname: str, patterns: tuple[str, ...]) -> bool:
    host = hostname.lower().removeprefix("www.")
    for pattern in patterns:
        clean = pattern.lower()
        if clean.endswith("."):
            if host.startswith(clean) or f".{clean}" in host:
                return True
        elif host == clean or host.endswith(f".{clean}"):
            return True
    return False


def classify_url(url: str) -> str:
    """Classify URL as 'corporate', 'directory', 'ignored', or 'invalid'."""
    if not url or not isinstance(url, str):
        return "invalid"
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return "invalid"

    host = parsed.hostname.lower()
    if _host_matches(host, DIRECTORY_DOMAINS):
        return "directory"
    if _host_matches(host, IGNORED_DOMAINS):
        return "ignored"
    return "corporate"


def build_search_query(company_name: str, location: str = "") -> str:
    """Build a clean web search query from arbitrary company & location text."""
    clean_name = re.sub(r"[^\w\sáéíóúÁÉÍÓÚñÑüÜ.&-]", " ", str(company_name))
    clean_name = re.sub(r"\s+", " ", clean_name).strip()
    clean_loc = re.sub(r"\s+", " ", str(location or "")).strip()

    parts = [clean_name]
    if clean_loc:
        parts.append(clean_loc)
    parts.append("sitio web oficial")
    return " ".join(parts).strip()


def _ascii_lower(text: str) -> str:
    norm = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(ch for ch in norm if not unicodedata.combining(ch)).lower()


def extract_brand_tokens(company_name: str) -> list[str]:
    """Extract normalized significant brand tokens from a company name."""
    cleaned = _ascii_lower(company_name)
    cleaned = re.sub(r"\bs\.a\.s\.?\b|\bs\.a\.?\b|\be\.u\.?\b", " ", cleaned)
    raw_tokens = re.findall(r"[a-z0-9]+", cleaned)
    return [t for t in raw_tokens if len(t) >= 2 and t not in STOPWORD_TOKENS]


def is_relevant_result(
    company_name: str, url: str, title: str = "", body: str = ""
) -> bool:
    """Verify candidate URL/snippet shares sufficient brand identity with the company."""
    tokens = extract_brand_tokens(company_name)
    if not tokens:
        return True

    host = (urlparse(url).hostname or "").lower().removeprefix("www.")
    host_compact = re.sub(r"[^a-z0-9]", "", _ascii_lower(host))
    haystack_compact = re.sub(
        r"[^a-z0-9]", "", _ascii_lower(f"{url} {title} {body}")
    )

    if len(tokens) == 1:
        return tokens[0] in haystack_compact

    matches = sum(1 for tok in tokens if tok in haystack_compact)
    if matches >= 2:
        return True

    return any(len(tok) >= 8 and tok in host_compact for tok in tokens)


def _search_ddgs(query: str, max_results: int = 15) -> list[dict[str, str]]:
    attempts = (
        ("wt-wt", "startpage,yahoo,mojeek,duckduckgo"),
        ("es-es", "yahoo,startpage,mojeek,duckduckgo"),
        ("us-en", "google,bing,yahoo,startpage,mojeek"),
    )
    for region, backend in attempts:
        try:
            results = DDGS(timeout=15).text(
                query,
                region=region,
                max_results=max_results,
                backend=backend,
            )
            cleaned = [
                {
                    "href": str(r.get("href", "")).strip(),
                    "title": str(r.get("title", "")).strip(),
                    "body": str(r.get("body", "")).strip(),
                }
                for r in results
                if r.get("href")
            ]
            if cleaned:
                return cleaned
        except (DDGSException, TimeoutException) as exc:
            logger.debug(
                "ddgs region=%s backend=%s failed for %r: %s", region, backend, query, exc
            )
        except Exception as exc:
            logger.warning("Unexpected ddgs error (%s/%s): %s", region, backend, exc)
    return []


def _search_gemini_optional(company_name: str, location: str) -> list[dict[str, str]]:
    """Optional fallback using modern google-genai SDK only when GEMINI_API_KEY is set."""
    if not os.environ.get("GEMINI_API_KEY"):
        return []

    try:
        from google import genai
    except ImportError:
        return []

    prompt = (
        f"Encuentra exclusivamente la URL del sitio web oficial de la empresa "
        f"'{company_name}'"
        + (f" en '{location}'" if location else "")
        + ". Responde solo con la URL completa (https://...) o 'NONE' si no existe."
    )
    try:
        client = genai.Client()
        interaction = client.interactions.create(
            model="gemini-4-hydrogen",
            input=prompt,
            tools=[{"type": "google_search"}],
            store=False,
        )
        text = getattr(interaction, "output_text", "") or ""
        return [
            {"href": u, "title": company_name, "body": ""}
            for u in re.findall(r"https?://[^\s<>\"')]+", text)
        ]
    except Exception as exc:
        logger.debug("Optional Gemini search failed: %s", exc)
        return []


def find_company_website(
    company_name: str,
    location: str = "",
    delay_seconds: float = 0.8,
) -> SearchOutcome:
    """Search for an official corporate website, flagging directory-only results."""
    query = build_search_query(company_name, location)
    candidates = _search_ddgs(query)
    source = "ddgs"

    if not candidates and os.environ.get("GEMINI_API_KEY"):
        candidates = _search_gemini_optional(company_name, location)
        source = "gemini"

    if delay_seconds > 0:
        time.sleep(delay_seconds)

    if not candidates:
        return SearchOutcome(url="", kind="sin_web", source=source)

    corporate_list: list[str] = []
    seen_hosts: set[str] = set()
    directory_list: list[str] = []
    seen_dirs: set[str] = set()

    for item in candidates:
        url = item.get("href", "")
        kind = classify_url(url)
        if kind in {"invalid", "ignored"}:
            continue
        if not is_relevant_result(
            company_name, url, item.get("title", ""), item.get("body", "")
        ):
            continue
        if kind == "corporate":
            host = (urlparse(url).hostname or "").lower().removeprefix("www.")
            if host and host not in seen_hosts:
                seen_hosts.add(host)
                corporate_list.append(url)
        elif kind == "directory" and url not in seen_dirs:
            seen_dirs.add(url)
            directory_list.append(url)

    if corporate_list:
        return SearchOutcome(
            url=corporate_list[0],
            kind="corporate",
            source=source,
            corporate_candidates=tuple(corporate_list[:5]),
            directory_candidates=tuple(directory_list[:3]),
        )

    if directory_list:
        return SearchOutcome(
            url=directory_list[0],
            kind="directory",
            source=source,
            directory_candidates=tuple(directory_list[:3]),
        )

    return SearchOutcome(url="", kind="sin_web", source=source)
