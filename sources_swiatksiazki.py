"""Moduł pobierający nowe winyle ze sklepu Świat Książki przez publiczne API GraphQL."""

from __future__ import annotations

import html
import re
from typing import Any

import requests

from models import SourceResult, VinylItem

DEFAULT_SK_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


def _strip_html(raw_html: str | None) -> str:
    """Czyści opis HTML z GraphQL do zwykłego tekstu."""
    if not raw_html:
        return ""
    text = re.sub(r"<[^>]+>", " ", raw_html)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _extract_artist(dictionary_label: Any) -> str:
    """Wyciąga nazwę wykonawcy z pola dictionary_label (preferuje type == 'performer')."""
    if not isinstance(dictionary_label, list) or not dictionary_label:
        return ""
    for entry in dictionary_label:
        if isinstance(entry, dict) and str(entry.get("type") or "").lower() == "performer":
            name = str(entry.get("name") or "").strip()
            if name:
                return name
    first = dictionary_label[0]
    if isinstance(first, dict):
        return str(first.get("name") or "").strip()
    return ""


def _parse_sk_item(raw: dict[str, Any], source_name: str, mode: str) -> VinylItem | None:
    """Konwertuje pojedynczy wynik GraphQL Świat Książki na VinylItem."""
    sku = str(raw.get("sku") or "").strip()
    name = str(raw.get("name") or "").strip()
    url_key = str(raw.get("url_key") or "").strip()
    if not sku or not name or not url_key:
        return None

    url_suffix = str(raw.get("url_suffix") or ".html")
    product_url = f"https://www.swiatksiazki.pl/{url_key.lstrip('/')}{url_suffix}"

    artist = _extract_artist(raw.get("dictionary_label"))
    if artist and artist.lower() not in name.lower():
        display_title = f"{artist} - {name}"
    else:
        display_title = name

    price_str: str | None = None
    final_price = (
        (raw.get("price_range") or {})
        .get("minimum_price", {})
        .get("final_price", {})
    )
    if isinstance(final_price, dict) and final_price.get("value") is not None:
        try:
            price_val = float(final_price["value"])
            currency = str(final_price.get("currency") or "PLN").upper()
            price_str = f"{price_val:.2f} zł" if currency == "PLN" else f"{price_val:.2f} {currency}"
        except (TypeError, ValueError):
            price_str = None

    desc_html = (raw.get("description") or {}).get("html") if isinstance(raw.get("description"), dict) else ""
    stock_status = str(raw.get("stock_status") or "").upper()
    url_slug = re.sub(r"[-_]+", " ", url_key).strip()

    return VinylItem(
        item_id=f"swiatksiazki:{sku}",
        source_id="swiatksiazki",
        source_name=source_name,
        source_kind="swiatksiazki",
        mode=mode,
        title=display_title,
        vendor=artist or source_name,
        product_type="Vinyl",
        tags=[],
        variant_titles=[],
        body_text=_strip_html(desc_html),
        url=product_url,
        available=(stock_status == "IN_STOCK"),
        price=price_str,
        url_slug=url_slug,
    )


def fetch_swiatksiazki_vinyls(
    config: dict[str, Any],
) -> tuple[list[VinylItem], SourceResult | None]:
    """Pobiera najnowsze i przedsprzedażowe winyle ze Świata Książki (1 zapytanie GraphQL)."""
    sk_cfg = config.get("swiatksiazki") or {}
    if not sk_cfg.get("enabled", False):
        return [], None

    source_name = str(sk_cfg.get("name") or "Świat Książki PL")
    endpoint = str(sk_cfg.get("graphql_url") or "https://www.swiatksiazki.pl/graphql")
    category_id = str(sk_cfg.get("category_id") or "155")
    page_size = max(1, min(100, int(sk_cfg.get("page_size", 50))))
    mode = str(sk_cfg.get("mode") or "artist_only")
    timeout = int((config.get("settings") or {}).get("request_timeout_seconds", 15))

    query = f"""
    {{
      preorders: products(filter: {{ category_id: {{ eq: "{category_id}" }} }}, sort: {{ is_preorder: DESC }}, pageSize: {page_size}) {{
        items {{
          sku
          name
          url_key
          url_suffix
          stock_status
          dictionary_label {{ name type }}
          description {{ html }}
          price_range {{ minimum_price {{ final_price {{ value currency }} }} }}
        }}
      }}
      newest: products(filter: {{ category_id: {{ eq: "{category_id}" }} }}, sort: {{ release_date: DESC }}, pageSize: {page_size}) {{
        items {{
          sku
          name
          url_key
          url_suffix
          stock_status
          dictionary_label {{ name type }}
          description {{ html }}
          price_range {{ minimum_price {{ final_price {{ value currency }} }} }}
        }}
      }}
    }}
    """

    try:
        response = requests.post(
            endpoint,
            json={"query": query},
            headers={
                "User-Agent": DEFAULT_SK_USER_AGENT,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            timeout=timeout,
        )
        if response.status_code != 200:
            return [], SourceResult(
                source_id="swiatksiazki",
                source_name=source_name,
                ok=False,
                status_code=response.status_code,
                error=f"HTTP {response.status_code} {response.reason}",
            )

        payload = response.json()
        data = payload.get("data") or {}
        raw_pre = (data.get("preorders") or {}).get("items") or []
        raw_new = (data.get("newest") or {}).get("items") or []

        items: list[VinylItem] = []
        seen_skus: set[str] = set()
        for raw_item in list(raw_pre) + list(raw_new):
            if not isinstance(raw_item, dict):
                continue
            sku = str(raw_item.get("sku") or "").strip()
            if not sku or sku in seen_skus:
                continue
            seen_skus.add(sku)
            parsed = _parse_sk_item(raw_item, source_name, mode)
            if parsed is not None:
                items.append(parsed)

        return items, SourceResult(
            source_id="swiatksiazki",
            source_name=source_name,
            ok=True,
            status_code=response.status_code,
            item_count=len(items),
        )
    except (requests.RequestException, ValueError) as exc:
        return [], SourceResult(
            source_id="swiatksiazki",
            source_name=source_name,
            ok=False,
            error=str(exc),
        )
