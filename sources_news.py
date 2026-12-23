"""Moduł radaru globalnych newsów i zapowiedzi dropów winyli (kanały RSS / Atom)."""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import requests

from models import SourceResult, VinylItem

ATOM_NS = "{http://www.w3.org/2005/Atom}"
DEFAULT_NEWS_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


def _strip_html(raw_html: str) -> str:
    """Czyści znaczniki HTML z opisu artykułu RSS."""
    cleaned = re.sub(r"<[^>]+>", " ", raw_html or "")
    cleaned = html.unescape(cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _parse_timestamp(raw: str | None) -> str | None:
    """Konwertuje datę z RSS 2.0 lub Atom do formatu ISO 8601 UTC."""
    if not raw:
        return None
    text = raw.strip()
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return (dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat()
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(text)
        return (dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).isoformat()
    except (TypeError, ValueError):
        return None


def parse_news_feed(xml_bytes: bytes, feed_cfg: dict[str, Any]) -> list[VinylItem]:
    """Parsuje kanał RSS 2.0 lub Atom z zapowiedziami muzycznymi."""
    feed_id = str(feed_cfg["id"])
    feed_name = str(feed_cfg.get("name") or feed_id)
    root = ET.fromstring(xml_bytes)
    items: list[VinylItem] = []

    # Format RSS 2.0 (standard dla portali muzycznych)
    rss_items = root.findall("./channel/item")
    if rss_items:
        for entry in rss_items:
            title = html.unescape(entry.findtext("title") or "").strip()
            link = (entry.findtext("link") or "").strip()
            guid = (entry.findtext("guid") or "").strip()
            desc = entry.findtext("description") or ""
            pub_iso = _parse_timestamp(entry.findtext("pubDate"))
            if not title or not link:
                continue

            stable_id = guid or link or title
            items.append(
                VinylItem(
                    item_id=f"news:{feed_id}:{stable_id}",
                    source_id=feed_id,
                    source_name=feed_name,
                    source_kind="news",
                    mode="news_vinyl",
                    title=title,
                    vendor="",
                    product_type="News",
                    tags=[],
                    variant_titles=[],
                    body_text=_strip_html(desc)[:500],
                    url=link,
                    available=True,
                    price=None,
                    published_at=pub_iso,
                )
            )
        return items

    # Zapasowy parser Atom
    for entry in root.findall(f"{ATOM_NS}entry"):
        title = html.unescape(entry.findtext(f"{ATOM_NS}title") or "").strip()
        entry_id = (entry.findtext(f"{ATOM_NS}id") or "").strip()
        link_el = entry.find(f"{ATOM_NS}link")
        link = (link_el.attrib.get("href", "") if link_el is not None else "").strip()
        summary = entry.findtext(f"{ATOM_NS}summary") or entry.findtext(f"{ATOM_NS}content") or ""
        pub_iso = _parse_timestamp(
            entry.findtext(f"{ATOM_NS}published") or entry.findtext(f"{ATOM_NS}updated")
        )
        if not title or not link:
            continue

        stable_id = entry_id or link or title
        items.append(
            VinylItem(
                item_id=f"news:{feed_id}:{stable_id}",
                source_id=feed_id,
                source_name=feed_name,
                source_kind="news",
                mode="news_vinyl",
                title=title,
                vendor="",
                product_type="News",
                tags=[],
                variant_titles=[],
                body_text=_strip_html(summary)[:500],
                url=link,
                available=True,
                price=None,
                published_at=pub_iso,
            )
        )

    return items


def _fetch_single_feed(
    feed_cfg: dict[str, Any],
    timeout: int,
    etag_cache: dict[str, tuple[str, list[VinylItem]]] | None,
) -> tuple[list[VinylItem], SourceResult]:
    """Pobiera pojedynczy kanał RSS/Atom (z opcjonalnym cache ETag / HTTP 304)."""
    feed_id = str(feed_cfg["id"])
    feed_name = str(feed_cfg.get("name") or feed_id)
    rss_url = str(feed_cfg["rss_url"]).strip()
    cache_key = f"news:{feed_id}"

    headers = {
        "User-Agent": DEFAULT_NEWS_USER_AGENT,
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml",
    }
    if etag_cache is not None and cache_key in etag_cache:
        cached_etag, _ = etag_cache[cache_key]
        if cached_etag:
            headers["If-None-Match"] = cached_etag

    try:
        response = requests.get(rss_url, headers=headers, timeout=timeout)
        status_code = response.status_code

        if status_code == 304 and etag_cache is not None and cache_key in etag_cache:
            _, cached_items = etag_cache[cache_key]
            return list(cached_items), SourceResult(
                source_id=feed_id,
                source_name=feed_name,
                ok=True,
                status_code=304,
                item_count=len(cached_items),
                not_modified=True,
            )

        if status_code != 200:
            return [], SourceResult(
                source_id=feed_id,
                source_name=feed_name,
                ok=False,
                status_code=status_code,
                error=f"HTTP {status_code} {response.reason}",
            )

        parsed_items = parse_news_feed(response.content, feed_cfg)
        if etag_cache is not None:
            new_etag = response.headers.get("ETag")
            if new_etag:
                etag_cache[cache_key] = (new_etag, list(parsed_items))

        return parsed_items, SourceResult(
            source_id=feed_id,
            source_name=feed_name,
            ok=True,
            status_code=status_code,
            item_count=len(parsed_items),
        )
    except (requests.RequestException, ET.ParseError) as exc:
        return [], SourceResult(
            source_id=feed_id,
            source_name=feed_name,
            ok=False,
            error=str(exc),
        )


def fetch_news_feeds(
    config: dict[str, Any],
    etag_cache: dict[str, tuple[str, list[VinylItem]]] | None = None,
) -> tuple[list[VinylItem], list[SourceResult]]:
    """Pobiera równolegle wszystkie aktywne kanały RSS z zapowiedziami dropów winyli."""
    feeds = [f for f in config.get("news_feeds", []) if f.get("enabled", False)]
    if not feeds:
        return [], []

    timeout = int((config.get("settings") or {}).get("request_timeout_seconds", 15))
    all_items: list[VinylItem] = []
    results: list[SourceResult] = []

    with ThreadPoolExecutor(max_workers=min(10, len(feeds))) as executor:
        futures = [
            executor.submit(_fetch_single_feed, feed_cfg, timeout, etag_cache)
            for feed_cfg in feeds
        ]
        for future in futures:
            items, result = future.result()
            all_items.extend(items)
            results.append(result)

    return all_items, results
