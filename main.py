"""Główny punkt wejścia bota vinyl-drop-bot (pojedynczy przebieg + tryb snajperski --watch)."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

from analyzer import find_watched_sold_out, process_items
from models import VinylItem
from notifier import (
    format_console_preview,
    send_alerts_batch,
    send_error_alert,
    send_test_notification,
)
from sources_news import fetch_news_feeds
from sources_reddit import fetch_reddit_releases
from sources_shopify import fetch_shopify_stores
from sources_swiatksiazki import fetch_swiatksiazki_vinyls
from storage import load_state, save_state


def _configure_utf8_console() -> None:
    """Zapewnia bezpieczne wypisywanie polskich znaków i emoji w konsoli Windows."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except OSError:
                pass


def load_config(config_path: str | Path) -> dict[str, Any]:
    """Wczytuje plik konfiguracyjny config.json."""
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Brak pliku konfiguracyjnego: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def parse_args() -> argparse.Namespace:
    """Parsuje argumenty wiersza poleceń."""
    parser = argparse.ArgumentParser(
        description="vinyl-drop-bot — monitor dropów i restocków winyli topowych artystów."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Pobiera prawdziwe dane i pokazuje dopasowane alerty bez wysyłki i zapisu state.json.",
    )
    parser.add_argument(
        "--test-notify",
        action="store_true",
        help="Wysyła testowe powiadomienie na skonfigurowane kanały (Telegram / ntfy.sh).",
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Tryb snajperski 24/7: odpytuje sklepy w pętli (idealny na dropy < 1 min).",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=None,
        help="Interwał w sekundach dla trybu --watch (minimum 10s, domyślnie z config.json).",
    )
    parser.add_argument(
        "--config",
        default="config.json",
        help="Ścieżka do pliku konfiguracyjnego (domyślnie: config.json).",
    )
    return parser.parse_args()


def _state_snapshot_changed(old_state: dict[str, Any], new_state: dict[str, Any]) -> bool:
    """Sprawdza, czy zaszła istotna zmiana wymagająca zapisu state.json na dysk."""
    if old_state.get("initialized") != new_state.get("initialized"):
        return True
    if old_state.get("consecutive_all_fail") != new_state.get("consecutive_all_fail"):
        return True
    old_items = old_state.get("items") or {}
    new_items = new_state.get("items") or {}
    if set(old_items.keys()) != set(new_items.keys()):
        return True
    for key, new_val in new_items.items():
        old_val = old_items.get(key) or {}
        if old_val.get("available") != new_val.get("available") or old_val.get("price") != new_val.get("price"):
            return True
    return False


def run_cycle(
    config: dict[str, Any],
    dry_run: bool = False,
    etag_cache: dict[str, tuple[str, list[VinylItem]]] | None = None,
    compact_log: bool = False,
) -> int:
    """Wykonuje pojedynczy cykl sprawdzania wszystkich aktywnych źródeł."""
    settings = config.get("settings") or {}
    state_file = settings.get("state_file", "state.json")
    max_state_items = int(settings.get("max_state_items", 5000))
    error_threshold = max(1, int(settings.get("error_alert_threshold", 3)))

    t0 = time.perf_counter()
    shopify_items, shopify_results = fetch_shopify_stores(config, etag_cache=etag_cache)
    sk_items, sk_result = fetch_swiatksiazki_vinyls(config)
    news_items, news_results = fetch_news_feeds(config, etag_cache=etag_cache)
    reddit_items, reddit_result = fetch_reddit_releases(config)
    elapsed = time.perf_counter() - t0

    all_results = list(shopify_results)
    if sk_result is not None:
        all_results.append(sk_result)
    all_results.extend(news_results)
    if reddit_result is not None:
        all_results.append(reddit_result)

    ok_results = [r for r in all_results if r.ok]
    failed_results = [r for r in all_results if not r.ok]
    not_mod_count = sum(1 for r in ok_results if r.not_modified)

    if compact_log:
        stamp = time.strftime("%H:%M:%S")
        print(
            f"[{stamp}] Sprawdzono {len(all_results)} źródeł w {elapsed:.1f}s "
            f"(OK: {len(ok_results)}, 304: {not_mod_count}, FAIL: {len(failed_results)})"
        )
        for res in failed_results:
            code_txt = f"HTTP {res.status_code}" if res.status_code else "błąd sieci"
            print(f"  [FAIL] {res.source_name}: {code_txt} — {res.error}")
    else:
        print(f"\n--- Status źródeł ({elapsed:.1f}s) ---")
        for res in all_results:
            if res.ok:
                tag = "HTTP 304 (bez zmian)" if res.not_modified else f"HTTP {res.status_code}"
                print(f"  [OK]   {res.source_name}: {tag} ({res.item_count} pozycji)")
            else:
                code_txt = f"HTTP {res.status_code}" if res.status_code else "błąd sieci"
                print(f"  [FAIL] {res.source_name}: {code_txt} — {res.error}")
        if reddit_result is None:
            print("  [OFF]  r/VinylReleases: wyłączone w config.json")

    state = load_state(state_file)

    # Obsługa sytuacji, gdy wszystkie aktywne źródła zawiodą
    if all_results and not ok_results:
        if dry_run:
            print("\n[ERROR] Wszystkie aktywne źródła zawiodły (--dry-run: nie zmieniam state.json).")
            return 1

        consecutive = int(state.get("consecutive_all_fail", 0)) + 1
        state["consecutive_all_fail"] = consecutive
        save_state(state_file, state, max_items=max_state_items)
        print(f"\n[ERROR] Wszystkie źródła zawiodły ({consecutive}x z rzędu).")

        if consecutive >= error_threshold and consecutive % error_threshold == 0:
            send_error_alert(failed_results, consecutive, config)
        return 1

    # Jeśli przynajmniej jedno źródło odpowiedziało, zerujemy licznik błędów
    had_prev_failures = int(state.get("consecutive_all_fail", 0)) > 0
    state_for_analysis = dict(state)
    state_for_analysis["consecutive_all_fail"] = 0

    all_items = shopify_items + sk_items + news_items + reddit_items
    alerts, updated_state, did_baseline = process_items(
        all_items,
        state_for_analysis,
        config,
        dry_run=dry_run,
    )

    if dry_run:
        watched_sold_out = find_watched_sold_out(all_items, config)
        print(f"\n--- Dostępne winyle topowych artystów (dopasowano: {len(alerts)}) ---")
        if not alerts:
            print("  Brak aktualnie dostępnych wydań pasujących do filtrów.")
        else:
            for alert in alerts:
                print()
                print(format_console_preview(alert))

        print(f"\n--- Wyprzedane graile pod obserwacją na RESTOCK ({len(watched_sold_out)}) ---")
        if not watched_sold_out:
            print("  Brak wyprzedanych pozycji w bieżącym oknie katalogu.")
        else:
            for w in watched_sold_out[:25]:
                price_txt = f" ({w.item.price})" if w.item.price else ""
                print(f"  [WATCH] {w.item.source_name}: {w.item.title}{price_txt} -> {w.item.url}")
            if len(watched_sold_out) > 25:
                print(f"  ... i jeszcze {len(watched_sold_out) - 25} kolejnych.")

        print("\n[INFO] --dry-run zakończony: nie wysłano powiadomień i nie zapisano state.json.")
        return 0

    if not compact_log or did_baseline or alerts or had_prev_failures or _state_snapshot_changed(state, updated_state):
        save_state(state_file, updated_state, max_items=max_state_items)

    if did_baseline:
        total_saved = len(updated_state.get("items") or {})
        print(
            f"[INIT] Wykonano cichy baseline pierwszego uruchomienia "
            f"(zapisano {total_saved} produktów w {state_file}, wysłano 0 alertów)."
        )
        return 0

    if not alerts:
        if not compact_log:
            print("\n[OK] Brak nowych dropów, pre-dropów ani restocków topowych artystów.")
        return 0

    print(f"[ALERT] Wykryto {len(alerts)} nowych zdarzeń — wysyłam powiadomienia...")
    sent = send_alerts_batch(alerts, config)
    print(f"[OK] Wysłano {sent}/{len(alerts)} alertów.")
    return 0


def main() -> int:
    _configure_utf8_console()
    args = parse_args()
    config = load_config(args.config)

    if args.test_notify:
        ok = send_test_notification(config)
        return 0 if ok else 1

    print("=== vinyl-drop-bot: start ===")
    if args.dry_run:
        print("[TRYB] --dry-run (bez wysyłki alertów i bez zapisu state.json)")
        return run_cycle(config, dry_run=True)

    if args.watch:
        default_interval = int((config.get("settings") or {}).get("watch_interval_seconds", 30))
        interval = max(10, args.interval if args.interval is not None else default_interval)
        etag_cache: dict[str, tuple[str, list[VinylItem]]] = {}
        print(f"[TRYB] --watch (snajper co {interval}s, cache ETag/HTTP 304 aktywny; Ctrl+C aby zatrzymać)")
        first_cycle = True
        try:
            while True:
                run_cycle(
                    config,
                    dry_run=False,
                    etag_cache=etag_cache,
                    compact_log=not first_cycle,
                )
                first_cycle = False
                time.sleep(interval)
        except KeyboardInterrupt:
            print("\n[STOP] Zatrzymano tryb --watch.")
            return 0

    return run_cycle(config, dry_run=False)


if __name__ == "__main__":
    raise SystemExit(main())
