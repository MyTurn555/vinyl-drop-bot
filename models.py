"""Modele danych wykorzystywane przez moduły vinyl-drop-bot."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class VinylItem:
    """Zunifikowany rekord pojedynczego wydania z dowolnego źródła."""

    item_id: str
    source_id: str
    source_name: str
    source_kind: str  # "shopify", "reddit", "news" lub "swiatksiazki"
    mode: str  # "all_in_stock", "artist_only", "official_artist_vinyl", "news_vinyl" lub "filtered"
    title: str
    vendor: str
    product_type: str
    tags: list[str]
    variant_titles: list[str]
    body_text: str
    url: str
    available: bool
    price: str | None = None
    image_url: str | None = None
    discussion_url: str | None = None
    published_at: str | None = None
    store_artist: str | None = None  # Ustawiane dla oficjalnych sklepów konkretnego artysty
    url_slug: str = ""  # Slug z URL (np. 'olivia rodrigo live at third man records')


@dataclass
class SourceResult:
    """Wynik pojedynczego odpytania źródła (do logowania i alertów o awariach)."""

    source_id: str
    source_name: str
    ok: bool
    status_code: int | None = None
    item_count: int = 0
    error: str | None = None
    not_modified: bool = False  # True, gdy serwer zwrócił HTTP 304 (ETag)


@dataclass
class AlertEvent:
    """Gotowe zdarzenie alertu po przejściu przez Hype Filter i silnik anty-spamu."""

    item: VinylItem
    event_type: str  # "DROP", "RESTOCK" lub "PREDROP"
    hype_level: str  # np. "🚨 ULTRA HYPE", "🔥 GORĄCY DROP", "♻️ RESTOCK", "👀 PRE-DROP..."
    is_ultra_hype: bool
    matched_artists: list[str] = field(default_factory=list)
    matched_hype: list[str] = field(default_factory=list)
    matched_ultra_hype: list[str] = field(default_factory=list)
    is_signed: bool = False  # True dla winyli z autografem / podpisem
    is_novelty: bool = False  # True dla nietypowych wydań (liquid, shaped, hologram, lenticular itd.)
