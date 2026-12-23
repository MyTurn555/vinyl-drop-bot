"""Moduł parsujący kanał RSS/Atom z r/VinylReleases (stdlib ElementTree)."""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlparse

import requests

from models import SourceResult, VinylItem

ATOM_NS = "{http://www.w3.org/2005/Atom}"
LINK_RE = re.compile(r'<a\s+[^>]*href="([^"]+)"', flags=re.IGNORECASE)
REDDIT_HOSTS = ("reddit.com", "www.reddit.com", "old.reddit.com", "new.reddit.com", "i.redd.it", "v.redd.it")


def _parse_timestamp(raw: str | None) -> datetime | None:
    """Parsuje znacznik czasu ISO 8601 (Atom) lub RFC 2822 (RSS 2.0) do UTC."""
    if not raw:
        return None
    text = raw.strip()
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(text)
        return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _strip_html(raw_html: str) -> str:
    """Usuwa znaczniki HTML z treści wpisu RSS."""
    cleaned = re.sub(r"<[^>]+>", " ", raw_html or "")
    cleaned = html.unescape(cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _extract_external_url(content_html: str, fallback_url: str) -> str:
    """Wyciąga bezpośredni link do sklepu z treści posta Reddit."""
    for match in LINK_RE.finditer(content_html or ""):
        href = html.unescape(match.group(1)).strip()
        if not href.startswith(("http://", "https://")):
            continue
        host = (urlparse(href).hostname or "").lower()
        if any(host == rh or host.endswith("." + rh) for rh in REDDIT_HOSTS):
            continue
        return href
    return fallback_url


def _is_sold_out(title: str, markers: list[str]) -> bool:
    """Sprawdza, czy tytuł wpisu ma oznaczenie wyprzedanego wydania."""
    low = title.lower()
    return any(marker.lower() in low for marker in markers if marker.strip())


def parse_reddit_feed(
    xml_bytes: bytes,
    reddit_cfg: dict[str, Any],
    now_utc: datetime | None = None,
) -> list[VinylItem]:
    """Parsuje XML Atom lub RSS 2.0 z r/VinylReleases i filtruje stare/wyprzedane wpisy."""
    now = now_utc or datetime.now(timezone.utc)
    max_age_minutes = int(reddit_cfg.get("max_age_minutes", 60))
    cutoff = now - timedelta(minutes=max_age_minutes)
    source_name = str(reddit_cfg.get("name") or "r/VinylReleases")
    mode = str(reddit_cfg.get("mode") or "filtered")
    sold_out_markers = list(
        reddit_cfg.get("sold_out_markers") or ["[sold out]", "sold out", "oos", "out of stock"]
    )

    root = ET.fromstring(xml_bytes)
    items: list[VinylItem] = []

    # Format Atom (domyślny dla kanałów .rss Reddita)
    atom_entries = root.findall(f"{ATOM_NS}entry")
    if atom_entries:
        for entry in atom_entries:
            title = html.unescape(entry.findtext(f"{ATOM_NS}title") or "").strip()
            entry_id = (entry.findtext(f"{ATOM_NS}id") or "").strip()
            raw_time = (
                entry.findtext(f"{ATOM_NS}published")
                or entry.findtext(f"{ATOM_NS}updated")
                or ""
            )
            pub_dt = _parse_timestamp(raw_time)
            if not title or (pub_dt is not None and pub_dt < cutoff):
                continue
            if _is_sold_out(title, sold_out_markers):
                continue

            link_el = entry.find(f"{ATOM_NS}link")
            discussion_url = (link_el.attrib.get("href", "") if link_el is not None else "").strip()
            content_html = entry.findtext(f"{ATOM_NS}content") or ""
            target_url = _extract_external_url(content_html, discussion_url)
            stable_id = entry_id or discussion_url or title

            items.append(
                VinylItem(
                    item_id=f"reddit:{stable_id}",
                    source_id="reddit-vinylreleases",
                    source_name=source_name,
                    source_kind="reddit",
                    mode=mode,
                    title=title,
                    vendor="",
                    product_type="Vinyl",
                    tags=[],
                    variant_titles=[],
                    body_text=_strip_html(content_html),
                    url=target_url,
                    available=True,
                    price=None,
                    discussion_url=discussion_url or None,
                    published_at=pub_dt.isoformat() if pub_dt else None,
                )
            )
        return items

    # Zapasowy parser dla klasycznego RSS 2.0
    for rss_item in root.findall("./channel/item"):
        title = html.unescape(rss_item.findtext("title") or "").strip()
        discussion_url = (rss_item.findtext("link") or "").strip()
        guid = (rss_item.findtext("guid") or "").strip()
        pub_dt = _parse_timestamp(rss_item.findtext("pubDate"))
        if not title or (pub_dt is not None and pub_dt < cutoff):
            continue
        if _is_sold_out(title, sold_out_markers):
            continue

        desc_html = rss_item.findtext("description") or ""
        target_url = _extract_external_url(desc_html, discussion_url)
        stable_id = guid or discussion_url or title

        items.append(
            VinylItem(
                item_id=f"reddit:{stable_id}",
                source_id="reddit-vinylreleases",
                source_name=source_name,
                source_kind="reddit",
                mode=mode,
                title=title,
                vendor="",
                product_type="Vinyl",
                tags=[],
                variant_titles=[],
                body_text=_strip_html(desc_html),
                url=target_url,
                available=True,
                price=None,
                discussion_url=discussion_url or None,
                published_at=pub_dt.isoformat() if pub_dt else None,
            )
        )

    return items


def fetch_reddit_releases(
    config: dict[str, Any],
) -> tuple[list[VinylItem], SourceResult | None]:
    """Pobiera i parsuje świeże dropy z r/VinylReleases, jeśli źródło jest włączone."""
    reddit_cfg = config.get("reddit") or {}
    if not reddit_cfg.get("enabled", False):
        return [], None

    rss_url = str(reddit_cfg.get("rss_url") or "https://www.reddit.com/r/VinylReleases/new/.rss")
    source_name = str(reddit_cfg.get("name") or "r/VinylReleases")
    user_agent = str(
        reddit_cfg.get("user_agent") or "VinylDropMonitor/1.0 (personal collector bot)"
    )
    timeout = int((config.get("settings") or {}).get("request_timeout_seconds", 15))

    try:
        response = requests.get(
            rss_url,
            headers={
                "User-Agent": user_agent,
                "Accept": "application/atom+xml, application/rss+xml, application/xml, text/xml",
            },
            timeout=timeout,
        )
        if response.status_code != 200:
            return [], SourceResult(
                source_id="reddit-vinylreleases",
                source_name=source_name,
                ok=False,
                status_code=response.status_code,
                error=f"HTTP {response.status_code} {response.reason}",
            )

        items = parse_reddit_feed(response.content, reddit_cfg)
        return items, SourceResult(
            source_id="reddit-vinylreleases",
            source_name=source_name,
            ok=True,
            status_code=response.status_code,
            item_count=len(items),
        )
    except (requests.RequestException, ET.ParseError) as exc:
        return [], SourceResult(
            source_id="reddit-vinylreleases",
            source_name=source_name,
            ok=False,
            error=str(exc),
        )
