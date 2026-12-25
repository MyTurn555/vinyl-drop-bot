"""Silnik Hype Filter, wykrywania autografów (SIGNED), nietypowych winyli i pre-dropów."""

from __future__ import annotations

import copy
import re
import unicodedata
from datetime import datetime, timezone
from typing import Any

from models import AlertEvent, VinylItem

# Wzorzec wymiarów plakatów/litografii typu '18" x 12"', żeby nie mylić ich z winylem 12"
POSTER_DIM_RE = re.compile(r'\d+\s*"\s*x\s*\d+\s*"', flags=re.IGNORECASE)


def normalize_text(text: str, keep_quotes: bool = False) -> str:
    """Normalizuje tekst: usuwa akcenty, zamienia na małe litery i ujednolica znaki.

    Dzięki temu np. 'Beyoncé' pasuje do 'Beyonce', 'Dawid Podsiadło' do 'Dawid Podsiadlo',
    a 'z płynem' / 'z autografem' działa niezależnie od wielkości liter.
    """
    decomposed = unicodedata.normalize("NFKD", text or "")
    without_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    lowered = without_accents.lower()

    if keep_quotes:
        cleaned = re.sub(r'[^a-z0-9"]+', " ", lowered)
    else:
        cleaned = re.sub(r"[^a-z0-9]+", " ", lowered)
    return re.sub(r"\s+", " ", cleaned).strip()


def _keyword_matches(raw_text: str, norm_text: str, norm_text_quotes: str, keyword: str) -> bool:
    """Dopasowuje słowo kluczowe z bezpiecznymi granicami słów (regex)."""
    kw_raw = keyword.strip().lower()
    if not kw_raw:
        return False

    # Liczebność limitowanych nakładów typu /100, /500, /1000
    if kw_raw.startswith("/"):
        pattern = re.escape(kw_raw) + r"(?!\d)"
        return re.search(pattern, raw_text.lower()) is not None

    # Rozmiary płyt typu 7", 10", 12"
    if kw_raw.endswith('"'):
        norm_kw = normalize_text(kw_raw, keep_quotes=True)
        if not norm_kw:
            return False
        pattern = rf"(?<!\w){re.escape(norm_kw)}(?!\d)"
        return re.search(pattern, norm_text_quotes) is not None

    # Standardowe słowa/frazy — granica słowa chroni np. 'signed' przed 'designed' i 'obi' przed 'mobile'
    norm_kw = normalize_text(kw_raw)
    if not norm_kw:
        return False
    pattern = rf"(?<!\w){re.escape(norm_kw)}(?!\w)"
    return re.search(pattern, norm_text) is not None


def find_matches(text: str, terms: list[str]) -> list[str]:
    """Zwraca listę wszystkich pasujących fraz z zachowaniem oryginalnej pisowni."""
    raw = text or ""
    norm = normalize_text(raw, keep_quotes=False)
    norm_quotes = normalize_text(raw, keep_quotes=True)
    matched: list[str] = []
    seen: set[str] = set()

    for term in terms:
        if not term or not term.strip():
            continue
        key = term.strip().lower()
        if key in seen:
            continue
        if _keyword_matches(raw, norm, norm_quotes, term):
            matched.append(term.strip())
            seen.add(key)
    return matched


def _is_vinyl_product(item: VinylItem, vinyl_indicators: list[str]) -> bool:
    """Sprawdza wyłącznie w tytule i typie produktu, czy pozycja jest prawdziwym winylem."""
    if not vinyl_indicators:
        return True
    cleaned_title = POSTER_DIM_RE.sub(" ", item.title)
    cleaned_type = POSTER_DIM_RE.sub(" ", item.product_type)
    vinyl_haystack = " | ".join([cleaned_title, cleaned_type])
    return bool(find_matches(vinyl_haystack, vinyl_indicators))


def evaluate_item(
    item: VinylItem,
    config: dict[str, Any],
) -> tuple[bool, list[str], list[str], list[str], bool, bool]:
    """Ocenia pojedynczy produkt według rygorystycznych reguł Hype Filter (rynek PL/EU).

    Zwraca krotkę: (czy_pasuje, artyści, hype_tagi, ultra_hype_tagi, czy_signed, czy_nietypowy).
    """
    artists = list(config.get("artists") or [])
    ultra_only_artists = list(config.get("ultra_only_artists") or [])
    ultra_rare_rap_kw = list(config.get("ultra_rare_rap_keywords") or [])
    hype_keywords = list(config.get("hype_keywords") or [])
    ultra_hype_keywords = list(config.get("ultra_hype_keywords") or [])
    signed_keywords = list(config.get("signed_keywords") or [])
    novelty_keywords = list(config.get("novelty_keywords") or [])
    exclude_keywords = list(config.get("exclude_keywords") or [])
    vinyl_indicators = list(config.get("vinyl_indicators") or [])

    # Tryb radaru newsów / zapowiedzi: dopasowanie WYŁĄCZNIE po tytule artykułu
    if item.mode == "news_vinyl":
        news_exclude = list(config.get("news_exclude_keywords") or [])
        news_vinyl_kw = list(config.get("news_vinyl_keywords") or [])
        # W Google News RSS ucinamy nazwę wydawcy po ostatnim ' - ', żeby np. '- Modern Vinyl'
        # nie wywoływało fałszywego alarmu dla zwykłej plotki o artyście
        headline = item.title
        if item.source_id.startswith("gnews-") and " - " in headline:
            headline = headline.rsplit(" - ", 1)[0].strip()

        if find_matches(headline, news_exclude):
            return False, [], [], [], False, False

        main_artists = find_matches(headline, artists)
        rap_artists = find_matches(headline, ultra_only_artists)
        rap_grail_matches = find_matches(headline, ultra_rare_rap_kw) if rap_artists else []
        matched_artists = list(main_artists)
        if not matched_artists and rap_artists and rap_grail_matches:
            matched_artists = list(rap_artists)

        matched_news_vinyl = find_matches(headline, news_vinyl_kw)
        matched_signed = find_matches(headline, signed_keywords)
        matched_novelty = find_matches(headline, novelty_keywords)

        # Dedykowany radar Urban Outfitters: łapie też zbiorcze dropy typu
        # 'Urban Outfitters Drops 11 Limited-Edition Singles Day Vinyl'
        if item.source_id == "gnews-urban-outfitters":
            has_uo = bool(find_matches(headline, ["urban outfitters"]))
            if not has_uo or not matched_news_vinyl:
                return False, matched_artists, [], [], False, False
        elif not matched_artists or not matched_news_vinyl:
            return False, matched_artists, [], [], False, False

        matched_hype = list(dict.fromkeys(find_matches(headline, hype_keywords) + rap_grail_matches))
        matched_ultra = list(
            dict.fromkeys(
                matched_signed
                + matched_novelty
                + rap_grail_matches
                + find_matches(headline, ultra_hype_keywords)
            )
        )
        tags_combined = list(dict.fromkeys(matched_signed + matched_novelty + matched_hype + matched_news_vinyl))
        return True, matched_artists, tags_combined, matched_ultra, bool(matched_signed), bool(matched_novelty)

    # Wykluczenia sprawdzamy w tytule, typie produktu i nazwach wariantów
    # (chroni np. przed 'Scented Candle' czy 'Hologram Poster'!)
    exclude_haystack = " | ".join(
        [item.title, item.product_type, " ".join(item.variant_titles)]
    )
    if find_matches(exclude_haystack, exclude_keywords):
        return False, [], [], [], False, False

    # Artystów szukamy w tytule, polu vendor, tagach ORAZ w url_slug (np. Third Man Records)
    artist_haystack = " | ".join(
        [item.title, item.vendor, " ".join(item.tags), item.url_slug]
    )
    main_artists = find_matches(artist_haystack, artists)
    if item.store_artist and item.store_artist not in main_artists:
        main_artists = [item.store_artist] + main_artists

    # WAŻNE: NIE skanujemy item.vendor w hype_haystack (żeby nazwa sklepu np.
    # 'Vinyl Collector Store' nie wyzwalała słowa kluczowego!)
    title_tags_haystack = " | ".join([item.title, " ".join(item.tags)])
    full_hype_haystack = " | ".join([title_tags_haystack, item.body_text])

    # Artyści rapowi (ultra_only_artists): przepuszczani TYLKO dla absolutnych graili
    # lub dropów w Blood Records / Bad World / Third Man
    matched_artists = list(main_artists)
    rap_grail_matches: list[str] = []
    source_low = item.source_name.lower()
    is_boutique_grail_label = item.mode == "artist_only" and any(
        lbl in source_low for lbl in ("blood records", "bad world", "third man")
    )
    if not matched_artists and ultra_only_artists:
        rap_artists = find_matches(artist_haystack, ultra_only_artists)
        if rap_artists:
            rap_grail_matches = find_matches(full_hype_haystack, ultra_rare_rap_kw)
            if rap_grail_matches or is_boutique_grail_label:
                matched_artists = list(rap_artists)
            else:
                return False, [], [], [], False, False

    matched_signed = find_matches(full_hype_haystack, signed_keywords)
    matched_novelty = find_matches(full_hype_haystack, novelty_keywords)
    is_signed = bool(matched_signed)
    is_novelty = bool(matched_novelty)

    # Dla sklepów `filtered` w opisie HTML szukamy WYŁĄCZNIE naprawdę rzadkich / nietypowych cech
    if item.mode == "filtered":
        hype_from_title = find_matches(title_tags_haystack, hype_keywords)
        ultra_from_body = find_matches(item.body_text, ultra_hype_keywords)
        matched_hype = list(
            dict.fromkeys(matched_signed + matched_novelty + rap_grail_matches + hype_from_title + ultra_from_body)
        )
        matched_ultra = list(
            dict.fromkeys(
                matched_signed
                + matched_novelty
                + rap_grail_matches
                + find_matches(title_tags_haystack, ultra_hype_keywords)
                + ultra_from_body
            )
        )
    else:
        matched_hype = list(
            dict.fromkeys(
                matched_signed + matched_novelty + rap_grail_matches + find_matches(full_hype_haystack, hype_keywords)
            )
        )
        matched_ultra = list(
            dict.fromkeys(
                matched_signed
                + matched_novelty
                + rap_grail_matches
                + find_matches(full_hype_haystack, ultra_hype_keywords)
            )
        )

    # 1. Tryb wstecznie kompatybilny: wszystko poza wykluczeniami
    if item.mode == "all_in_stock":
        return True, matched_artists, matched_hype, matched_ultra, is_signed, is_novelty

    # 2. Blood Records / Bad World / Third Man / MusicDrop PL / Świat Książki: tylko artyści Tier-1
    if item.mode == "artist_only":
        if not matched_artists:
            return False, [], matched_hype, matched_ultra, is_signed, is_novelty

        source_low = item.source_name.lower()
        if item.source_kind == "shopify" and not _is_vinyl_product(item, vinyl_indicators):
            # Fallback na opis tylko dla Blood Records / Bad World (gdzie product_type bywa pusty).
            # Dla MusicDrop PL (sprzedaje też CD i merch) wymagamy twardego znacznika w tytule/typie!
            if any(lbl in source_low for lbl in ("blood records", "bad world")):
                body_vinyl = find_matches(POSTER_DIM_RE.sub(" ", item.body_text), vinyl_indicators)
                if not body_vinyl:
                    return False, matched_artists, matched_hype, matched_ultra, is_signed, is_novelty
            else:
                return False, matched_artists, matched_hype, matched_ultra, is_signed, is_novelty

        # Automatyczne podbicie do ULTRA HYPE wyłącznie dla kultowych wytwórni limitowanych
        for label in ("blood records", "bad world", "third man"):
            if label in source_low and label not in [t.lower() for t in matched_ultra]:
                matched_ultra = [label] + matched_ultra
        return True, matched_artists, matched_hype, matched_ultra, is_signed, is_novelty

    # 3. Oficjalny sklep topowego artysty: każdy prawdziwy winyl (bez merchu i litografii!)
    if item.mode == "official_artist_vinyl":
        if not _is_vinyl_product(item, vinyl_indicators):
            return False, matched_artists, matched_hype, matched_ultra, is_signed, is_novelty
        return True, matched_artists, matched_hype, matched_ultra, is_signed, is_novelty

    # 4. Tryb "filtered" (duże sklepy i butiki): artysta + REALNE słowo rzadkości/signed/novelty + winyl
    if item.source_kind == "shopify" and not _is_vinyl_product(item, vinyl_indicators):
        return False, matched_artists, matched_hype, matched_ultra, is_signed, is_novelty

    passes = bool(matched_artists) and bool(matched_hype)
    return passes, matched_artists, matched_hype, matched_ultra, is_signed, is_novelty


def _build_alert_event(
    item: VinylItem,
    event_type: str,
    matched_artists: list[str],
    matched_hype: list[str],
    matched_ultra: list[str],
    is_signed: bool = False,
    is_novelty: bool = False,
) -> AlertEvent:
    """Tworzy obiekt AlertEvent z odpowiednim oznaczeniem poziomu Hype / SIGNED / NIETYPOWY."""
    is_ultra = bool(matched_ultra) or is_signed or is_novelty

    if item.source_kind == "news" or event_type == "NEWS":
        event_type = "NEWS"
        if is_signed:
            hype_level = "✍️ SIGNED • 📰 ZAPOWIEDŹ DROPU"
        elif is_novelty:
            hype_level = "✨ NIETYPOWY • 📰 ZAPOWIEDŹ DROPU"
        else:
            hype_level = "📰 ZAPOWIEDŹ / NEWS O DROPIE"
    elif event_type == "PREDROP":
        if is_signed:
            hype_level = "✍️ SIGNED • 👀 PRE-DROP (CHWILOWO BRAK)"
        elif is_novelty:
            hype_level = "✨ NIETYPOWY • 👀 PRE-DROP (CHWILOWO BRAK)"
        else:
            hype_level = "👀 PRE-DROP / NOWY PRODUKT (CHWILOWO BRAK)"
    elif event_type == "RESTOCK":
        if is_signed:
            hype_level = "✍️ SIGNED • ♻️ RESTOCK"
        elif is_novelty:
            hype_level = "✨ NIETYPOWY • ♻️ RESTOCK"
        elif is_ultra:
            hype_level = "🚨 ULTRA HYPE • ♻️ RESTOCK"
        else:
            hype_level = "♻️ RESTOCK"
    else:
        if is_signed and is_novelty:
            hype_level = "✍️ SIGNED • ✨ NIETYPOWY • 🚨 ULTRA HYPE"
        elif is_signed:
            hype_level = "✍️ SIGNED • 🚨 ULTRA HYPE"
        elif is_novelty:
            hype_level = "✨ NIETYPOWY WINYL • 🚨 ULTRA HYPE"
        elif is_ultra:
            hype_level = "🚨 ULTRA HYPE"
        else:
            hype_level = "🔥 GORĄCY DROP"

    return AlertEvent(
        item=item,
        event_type=event_type,
        hype_level=hype_level,
        is_ultra_hype=is_ultra,
        matched_artists=matched_artists,
        matched_hype=matched_hype,
        matched_ultra_hype=matched_ultra,
        is_signed=is_signed,
        is_novelty=is_novelty,
    )


def find_watched_sold_out(
    items: list[VinylItem],
    config: dict[str, Any],
) -> list[AlertEvent]:
    """Zwraca listę obecnie wyprzedanych graili obserwowanych pod kątem restocku (--dry-run)."""
    watched: list[AlertEvent] = []
    for item in items:
        if item.available:
            continue
        passes, artists, hype_tags, ultra_tags, is_signed, is_novelty = evaluate_item(item, config)
        if passes:
            watched.append(
                _build_alert_event(
                    item, "PREDROP", artists, hype_tags, ultra_tags, is_signed, is_novelty
                )
            )
    watched.sort(
        key=lambda a: (
            not a.is_signed,
            not a.is_novelty,
            not a.is_ultra_hype,
            a.item.source_name,
            a.item.title,
        )
    )
    return watched


def process_items(
    items: list[VinylItem],
    state: dict[str, Any],
    config: dict[str, Any],
    dry_run: bool = False,
    now_utc: datetime | None = None,
) -> tuple[list[AlertEvent], dict[str, Any], bool]:
    """Analizuje pobrane wydania, wykrywa dropy/pre-dropy/restocki i aktualizuje stan.

    Zwraca krotkę: (lista_alertów, nowy_stan, czy_zrobiono_cichy_baseline).
    """
    now_iso = (now_utc or datetime.now(timezone.utc)).isoformat()
    settings = config.get("settings") or {}
    silent_first_run = bool(settings.get("silent_first_run", True))
    alert_predrop = bool(settings.get("alert_on_new_sold_out_predrop", True))
    is_initialized = bool(state.get("initialized", False))
    prev_items = state.get("items") or {}

    # Tryb --dry-run nigdy nie modyfikuje state.json — pokazuje aktualne pasujące hity
    if dry_run:
        preview_alerts: list[AlertEvent] = []
        for item in items:
            if not item.available:
                continue
            passes, artists, hype_tags, ultra_tags, is_signed, is_novelty = evaluate_item(item, config)
            if passes:
                ev_type = "NEWS" if item.source_kind == "news" else "DROP"
                preview_alerts.append(
                    _build_alert_event(
                        item, ev_type, artists, hype_tags, ultra_tags, is_signed, is_novelty
                    )
                )
        preview_alerts.sort(
            key=lambda a: (
                a.event_type == "NEWS",
                not a.is_signed,
                not a.is_novelty,
                not a.is_ultra_hype,
                a.item.source_name,
                a.item.title,
            )
        )
        return preview_alerts, state, False

    new_state = copy.deepcopy(state)
    new_items = new_state.setdefault("items", {})
    alerts: list[AlertEvent] = []
    do_silent_baseline = (not is_initialized) and silent_first_run

    for item in items:
        prev_entry = prev_items.get(item.item_id)
        was_known = prev_entry is not None
        prev_available = bool(prev_entry.get("available")) if was_known else False

        # Zapisujemy WSZYSTKIE produkty (również wyprzedane), aby wykryć późniejszy RESTOCK (False -> True)
        new_items[item.item_id] = {
            "title": item.title,
            "source_name": item.source_name,
            "available": item.available,
            "price": item.price,
            "first_seen_utc": (prev_entry.get("first_seen_utc") if was_known else now_iso),
            "last_seen_utc": now_iso,
        }

        if do_silent_baseline:
            continue

        # Wykrywanie nowego dropu, pre-dropu (chwilowo niedostępny) lub restocku
        if not item.available:
            if (
                alert_predrop
                and not was_known
                and item.mode in ("official_artist_vinyl", "artist_only")
            ):
                event_type = "PREDROP"
            else:
                continue
        elif not was_known:
            event_type = "NEWS" if item.source_kind == "news" else "DROP"
        elif not prev_available and item.available:
            event_type = "RESTOCK"
        else:
            continue

        passes, artists, hype_tags, ultra_tags, is_signed, is_novelty = evaluate_item(item, config)
        if passes:
            alerts.append(
                _build_alert_event(
                    item, event_type, artists, hype_tags, ultra_tags, is_signed, is_novelty
                )
            )

    new_state["initialized"] = True
    new_state["last_run_utc"] = now_iso
    alerts.sort(
        key=lambda a: (
            a.event_type == "PREDROP",
            not a.is_signed,
            not a.is_novelty,
            not a.is_ultra_hype,
            a.event_type != "RESTOCK",
            a.item.title,
        )
    )
    return alerts, new_state, do_silent_baseline
