"""Moduł pobierający produkty z otwartych endpointów Shopify (/products.json).

Obsługuje równoległe odpytywanie wielu sklepów (ThreadPoolExecutor),
oficjalne sklepy artystów (`store_artist`) oraz cache ETag (HTTP 304) dla trybu --watch.
"""

from __future__ import annotations

import html
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import requests

from models import SourceResult, VinylItem

# Mapowanie kodów walut na czytelne symbole w powiadomieniach
CURRENCY_SYMBOLS: dict[str, str] = {
    "GBP": "£",
    "EUR": "€",
    "USD": "$",
    "PLN": "zł",
    "CAD": "CA$",
    "AUD": "A$",
}

DEFAULT_SHOPIFY_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


def strip_html(raw_html: str | None) -> str:
    """Czyści opis HTML z produktu Shopify do zwykłego tekstu."""
    if not raw_html:
        return ""
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw_html, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def format_price(amount: float | None, currency: str) -> str | None:
    """Formatuje cenę wraz z symbolem lub kodem waluty sklepu."""
    if amount is None:
        return None
    code = (currency or "").upper()
    symbol = CURRENCY_SYMBOLS.get(code)
    if code == "PLN":
        return f"{amount:.2f} {symbol}"
    if symbol:
        return f"{symbol}{amount:.2f}"
    return f"{amount:.2f} {code}".strip()


def _parse_variant_price(raw_price: Any) -> float | None:
    """Bezpiecznie konwertuje cenę wariantu na float."""
    if raw_price is None:
        return None
    try:
        return float(str(raw_price).strip())
    except ValueError:
        return None


def _build_display_title(
    title: str,
    vendor: str,
    store_vendor_names: list[str],
    store_artist: str | None = None,
) -> str:
    """Buduje czytelny tytuł z nazwą artysty.

    Dla oficjalnych sklepów artystów (np. Olivia Rodrigo US/UK) używamy czystego
    `store_artist` zamiast długiego `vendor` typu 'Olivia Rodrigo | Official Store'.
    """
    clean_title = title.strip()
    if store_artist:
        clean_artist = store_artist.strip()
        if clean_artist.lower() in clean_title.lower():
            return clean_title
        return f"{clean_artist} - {clean_title}"

    clean_vendor = vendor.strip()
    if not clean_vendor:
        return clean_title

    generic_names = {name.strip().lower() for name in store_vendor_names if name.strip()}
    if clean_vendor.lower() in generic_names:
        return clean_title

    if clean_vendor.lower() in clean_title.lower():
        return clean_title

    return f"{clean_vendor} - {clean_title}"


def _parse_product(product: dict[str, Any], store: dict[str, Any]) -> VinylItem | None:
    """Przekształca pojedynczy obiekt produktu Shopify w zunifikowany VinylItem."""
    product_id = product.get("id")
    handle = str(product.get("handle") or "").strip()
    raw_title = str(product.get("title") or "").strip()
    if product_id is None or not handle or not raw_title:
        return None

    store_id = str(store["id"])
    store_name = str(store.get("name") or store_id)
    base_url = str(store["base_url"]).rstrip("/")
    currency = str(store.get("currency") or "GBP")
    mode = str(store.get("mode") or "filtered")
    raw_vendor = str(product.get("vendor") or "").strip()
    store_artist = str(store.get("store_artist") or "").strip() or None
    product_type = str(product.get("product_type") or "").strip()
    store_vendor_names = list(store.get("store_vendor_names") or [store_name])

    # Jeśli to oficjalny sklep konkretnego artysty, normalizujemy vendor do jego nazwy
    vendor = store_artist if store_artist else raw_vendor

    raw_tags = product.get("tags") or []
    if isinstance(raw_tags, str):
        tags = [tag.strip() for tag in raw_tags.split(",") if tag.strip()]
    else:
        tags = [str(tag).strip() for tag in raw_tags if str(tag).strip()]

    variants = product.get("variants") or []
    available_prices: list[float] = []
    all_prices: list[float] = []
    variant_titles: list[str] = []
    is_available = False

    for variant in variants:
        if not isinstance(variant, dict):
            continue
        v_title = str(variant.get("title") or "").strip()
        if v_title and v_title.lower() != "default title":
            variant_titles.append(v_title)

        price_val = _parse_variant_price(variant.get("price"))
        if price_val is not None:
            all_prices.append(price_val)

        if variant.get("available") is True:
            is_available = True
            if price_val is not None:
                available_prices.append(price_val)

    # Wybieramy najniższą dostępną cenę (a jeśli wyprzedany — najniższą ogólną)
    chosen_price: float | None = None
    if available_prices:
        chosen_price = min(available_prices)
    elif all_prices:
        chosen_price = min(all_prices)

    images = product.get("images") or []
    image_url: str | None = None
    if images and isinstance(images[0], dict):
        src = images[0].get("src")
        if src:
            image_url = str(src)

    display_title = _build_display_title(
        raw_title,
        raw_vendor,
        store_vendor_names,
        store_artist=store_artist,
    )
    body_text = strip_html(product.get("body_html"))
    product_url = f"{base_url}/products/{handle}"
    url_slug = re.sub(r"[-_]+", " ", handle).strip()

    return VinylItem(
        item_id=f"shopify:{store_id}:{product_id}",
        source_id=store_id,
        source_name=store_name,
        source_kind="shopify",
        mode=mode,
        title=display_title,
        vendor=vendor,
        product_type=product_type,
        tags=tags,
        variant_titles=variant_titles,
        body_text=body_text,
        url=product_url,
        available=is_available,
        price=format_price(chosen_price, currency),
        image_url=image_url,
        published_at=product.get("published_at") or product.get("created_at"),
        store_artist=store_artist,
        url_slug=url_slug,
    )


def _fetch_single_store(
    store: dict[str, Any],
    timeout: int,
    etag_cache: dict[str, tuple[str, list[VinylItem]]] | None,
) -> tuple[list[VinylItem], SourceResult]:
    """Pobiera produkty pojedynczego sklepu Shopify (z opcjonalnym wsparciem ETag/304)."""
    store_id = str(store["id"])
    store_name = str(store.get("name") or store_id)
    base_url = str(store["base_url"]).rstrip("/")
    limit = int(store.get("limit", 50))
    endpoint = f"{base_url}/products.json?limit={limit}"

    headers = {
        "User-Agent": DEFAULT_SHOPIFY_USER_AGENT,
        "Accept": "application/json",
    }
    if etag_cache is not None and store_id in etag_cache:
        cached_etag, _ = etag_cache[store_id]
        if cached_etag:
            headers["If-None-Match"] = cached_etag

    try:
        response = requests.get(endpoint, headers=headers, timeout=timeout)
        status_code = response.status_code

        # HTTP 304: katalog sklepu nie zmienił się od ostatniego sprawdzenia
        if status_code == 304 and etag_cache is not None and store_id in etag_cache:
            _, cached_items = etag_cache[store_id]
            return list(cached_items), SourceResult(
                source_id=store_id,
                source_name=store_name,
                ok=True,
                status_code=304,
                item_count=len(cached_items),
                not_modified=True,
            )

        if status_code != 200:
            return [], SourceResult(
                source_id=store_id,
                source_name=store_name,
                ok=False,
                status_code=status_code,
                error=f"HTTP {status_code} {response.reason}",
            )

        payload = response.json()
        raw_products = payload.get("products")
        if not isinstance(raw_products, list):
            return [], SourceResult(
                source_id=store_id,
                source_name=store_name,
                ok=False,
                status_code=status_code,
                error="Nieprawidłowa odpowiedź JSON (brak listy 'products')",
            )

        parsed_items: list[VinylItem] = []
        for raw_product in raw_products:
            if not isinstance(raw_product, dict):
                continue
            item = _parse_product(raw_product, store)
            if item is not None:
                parsed_items.append(item)

        if etag_cache is not None:
            new_etag = response.headers.get("ETag")
            if new_etag:
                etag_cache[store_id] = (new_etag, list(parsed_items))

        return parsed_items, SourceResult(
            source_id=store_id,
            source_name=store_name,
            ok=True,
            status_code=status_code,
            item_count=len(parsed_items),
        )
    except (requests.RequestException, ValueError) as exc:
        return [], SourceResult(
            source_id=store_id,
            source_name=store_name,
            ok=False,
            error=str(exc),
        )


def fetch_shopify_stores(
    config: dict[str, Any],
    etag_cache: dict[str, tuple[str, list[VinylItem]]] | None = None,
) -> tuple[list[VinylItem], list[SourceResult]]:
    """Pobiera produkty ze wszystkich aktywnych sklepów Shopify równolegle."""
    settings = config.get("settings") or {}
    timeout = int(settings.get("request_timeout_seconds", 15))
    max_workers = max(1, int(settings.get("max_workers", 6)))

    stores = [s for s in config.get("shopify_stores", []) if s.get("enabled", False)]
    if not stores:
        return [], []

    all_items: list[VinylItem] = []
    results: list[SourceResult] = []

    workers = min(max_workers, len(stores))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [
            executor.submit(_fetch_single_store, store, timeout, etag_cache)
            for store in stores
        ]
        # Zachowujemy kolejność sklepów z config.json w logach i wynikach
        for future in futures:
            items, result = future.result()
            all_items.extend(items)
            results.append(result)

    return all_items, results
