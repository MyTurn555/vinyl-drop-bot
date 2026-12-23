"""Moduł wysyłający powiadomienia przez Telegram (HTML) oraz opcjonalnie ntfy.sh (JSON)."""

from __future__ import annotations

import html
import os
import time
from typing import Any

import requests
from dotenv import load_dotenv

from models import AlertEvent, SourceResult

# Automatyczne wczytanie zmiennych z lokalnego pliku .env (jeśli istnieje)
load_dotenv()


def _get_credentials() -> tuple[str, str, str]:
    """Odczytuje klucze powiadomień ze zmiennych środowiskowych / GitHub Secrets."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    ntfy_topic = os.getenv("NTFY_TOPIC", "").strip()
    return token, chat_id, ntfy_topic


def format_telegram_html(alert: AlertEvent) -> str:
    """Formatuje czytelny alert w trybie HTML dla Telegram Bot API."""
    item = alert.item
    if alert.event_type == "NEWS":
        lines = [
            f"<b>{html.escape(alert.hype_level)}</b>",
            f"📰 <b>Źródło:</b> {html.escape(item.source_name)}",
            f"🗞 <b>Tytuł:</b> {html.escape(item.title)}",
        ]
        if alert.matched_artists:
            lines.append(f"🎤 <b>Artysta:</b> {html.escape(', '.join(alert.matched_artists))}")
        tags_to_show = list(dict.fromkeys(alert.matched_ultra_hype + alert.matched_hype))
        if tags_to_show:
            tags_txt = ", ".join(
                f"#{tag}" if " " not in tag and not tag.startswith("/") else tag
                for tag in tags_to_show[:8]
            )
            lines.append(f"🏷 <b>Tagi:</b> {html.escape(tags_txt)}")
        safe_url = html.escape(item.url, quote=True)
        lines.append(f'\n🔗 <a href="{safe_url}">CZYTAJ ZAPOWIEDŹ</a>')
        return "\n".join(lines)

    lines = [
        f"<b>{html.escape(alert.hype_level)}</b>",
        f"🏪 <b>Sklep:</b> {html.escape(item.source_name)}",
        f"💿 <b>Wydanie:</b> {html.escape(item.title)}",
    ]

    if item.price:
        lines.append(f"💷 <b>Cena:</b> {html.escape(item.price)}")

    if alert.matched_artists:
        artists_txt = ", ".join(alert.matched_artists)
        lines.append(f"🎤 <b>Artysta:</b> {html.escape(artists_txt)}")

    tags_to_show = list(dict.fromkeys(alert.matched_ultra_hype + alert.matched_hype))
    if tags_to_show:
        tags_txt = ", ".join(f"#{tag}" if " " not in tag and not tag.startswith("/") else tag for tag in tags_to_show[:8])
        lines.append(f"🏷 <b>Tagi:</b> {html.escape(tags_txt)}")

    if alert.event_type == "PREDROP":
        lines.append(
            "ℹ️ <i>Nowy produkt właśnie pojawił się na stronie jako niedostępny — może zaraz ruszyć drop lub pojawić się fala restocków!</i>"
        )

    safe_url = html.escape(item.url, quote=True)
    cta = "ZOBACZ PRODUKT" if alert.event_type == "PREDROP" else "KUP TERAZ"
    icon = "👀" if alert.event_type == "PREDROP" else "🛒"
    lines.append(f'\n{icon} <a href="{safe_url}">{cta}</a>')

    if item.discussion_url and item.discussion_url != item.url:
        safe_disc = html.escape(item.discussion_url, quote=True)
        lines.append(f'💬 <a href="{safe_disc}">Wątek na Reddit</a>')

    return "\n".join(lines)


def format_ntfy_payload(alert: AlertEvent, topic: str) -> dict[str, Any]:
    """Tworzy ładunek JSON dla opcjonalnych powiadomień push ntfy.sh."""
    item = alert.item
    parts = [f"Sklep: {item.source_name}"]
    if item.price:
        parts.append(f"Cena: {item.price}")
    if alert.matched_artists:
        parts.append(f"Artysta: {', '.join(alert.matched_artists)}")
    tags_to_show = list(dict.fromkeys(alert.matched_ultra_hype + alert.matched_hype))
    if tags_to_show:
        parts.append(f"Tagi: {', '.join(tags_to_show[:8])}")
    if alert.event_type == "PREDROP":
        parts.append("Nowy produkt właśnie pojawił się na stronie jako niedostępny — może zaraz ruszyć drop lub restock!")
    parts.append(f"Link: {item.url}")

    if alert.event_type == "NEWS":
        priority = 4
        ntfy_tags = ["newspaper", "cd"]
    elif alert.event_type == "PREDROP":
        priority = 4
        ntfy_tags = ["cd", "eyes"]
    elif alert.is_ultra_hype:
        priority = 5
        ntfy_tags = ["cd", "rotating_light"]
    else:
        priority = 4
        ntfy_tags = ["cd", "fire"]

    return {
        "topic": topic,
        "title": f"{alert.hype_level} — {item.title}"[:180],
        "message": "\n".join(parts),
        "priority": priority,
        "click": item.url,
        "tags": ntfy_tags,
    }


def format_console_preview(alert: AlertEvent) -> str:
    """Formatuje czytelny podgląd alertu do konsoli (--dry-run)."""
    item = alert.item
    if alert.event_type == "NEWS":
        lines = [
            f"[{alert.hype_level}] {item.source_name}",
            f"  Tytuł:   {item.title}",
        ]
    else:
        lines = [
            f"[{alert.hype_level}] {item.source_name}",
            f"  Wydanie: {item.title}",
            f"  Cena:    {item.price or 'brak danych'}",
        ]
    if alert.matched_artists:
        lines.append(f"  Artysta: {', '.join(alert.matched_artists)}")
    tags_to_show = list(dict.fromkeys(alert.matched_ultra_hype + alert.matched_hype))
    if tags_to_show:
        lines.append(f"  Tagi:    {', '.join(tags_to_show)}")
    lines.append(f"  Link:    {item.url}")
    return "\n".join(lines)


def _send_telegram_message(text_html: str, token: str, chat_id: str, timeout: int = 15) -> bool:
    """Wysyła pojedynczą wiadomość HTML przez Telegram Bot API."""
    if not token or not chat_id:
        print("[WARN] Brak TELEGRAM_BOT_TOKEN lub TELEGRAM_CHAT_ID — pomijam wysyłkę na Telegram.")
        return False

    endpoint = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text_html,
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
    }
    try:
        response = requests.post(endpoint, json=payload, timeout=timeout)
        if response.status_code != 200:
            print(f"[ERROR] Telegram API zwrócił HTTP {response.status_code}: {response.text[:300]}")
            return False
        return True
    except requests.RequestException as exc:
        print(f"[ERROR] Błąd wysyłki do Telegram: {exc}")
        return False


def _send_ntfy_payload(payload: dict[str, Any], server_url: str, timeout: int = 15) -> bool:
    """Wysyła powiadomienie JSON do serwera ntfy.sh."""
    topic = str(payload.get("topic") or "").strip()
    if not topic:
        print("[WARN] Brak NTFY_TOPIC — pomijam wysyłkę do ntfy.sh.")
        return False

    endpoint = server_url.rstrip("/")
    try:
        response = requests.post(endpoint, json=payload, timeout=timeout)
        if response.status_code not in (200, 201, 202):
            print(f"[ERROR] ntfy.sh zwrócił HTTP {response.status_code}: {response.text[:300]}")
            return False
        return True
    except requests.RequestException as exc:
        print(f"[ERROR] Błąd wysyłki do ntfy.sh: {exc}")
        return False


def send_alert(alert: AlertEvent, config: dict[str, Any]) -> bool:
    """Wysyła alert na wszystkie włączone kanały powiadomień."""
    notif_cfg = config.get("notifications") or {}
    timeout = int((config.get("settings") or {}).get("request_timeout_seconds", 15))
    token, chat_id, ntfy_topic = _get_credentials()
    any_sent = False

    if notif_cfg.get("telegram_enabled", True):
        if _send_telegram_message(format_telegram_html(alert), token, chat_id, timeout=timeout):
            any_sent = True

    if notif_cfg.get("ntfy_enabled", False):
        server = str(notif_cfg.get("ntfy_server") or "https://ntfy.sh")
        if _send_ntfy_payload(format_ntfy_payload(alert, ntfy_topic), server, timeout=timeout):
            any_sent = True

    return any_sent


def send_alerts_batch(alerts: list[AlertEvent], config: dict[str, Any]) -> int:
    """Wysyła listę alertów z krótką przerwą, aby uniknąć limitów Telegram API."""
    pause = float((config.get("settings") or {}).get("telegram_pause_seconds", 0.5))
    sent_count = 0
    for idx, alert in enumerate(alerts):
        if idx > 0 and pause > 0:
            time.sleep(pause)
        if send_alert(alert, config):
            sent_count += 1
    return sent_count


def send_error_alert(
    failed_sources: list[SourceResult],
    consecutive_count: int,
    config: dict[str, Any],
) -> bool:
    """Wysyła alarm techniczny, gdy wszystkie źródła zawiodą pod rząd."""
    notif_cfg = config.get("notifications") or {}
    timeout = int((config.get("settings") or {}).get("request_timeout_seconds", 15))
    token, chat_id, ntfy_topic = _get_credentials()
    any_sent = False

    details = "\n".join(
        f"• {html.escape(src.source_name)}: {html.escape(src.error or 'nieznany błąd')}"
        for src in failed_sources
    )
    tg_text = (
        f"⚠️ <b>vinyl-drop-bot: AWARIA ŹRÓDEŁ</b>\n"
        f"Wszystkie aktywne źródła zawiodły <b>{consecutive_count}</b> razy z rzędu.\n\n"
        f"{details}"
    )

    if notif_cfg.get("telegram_enabled", True):
        if _send_telegram_message(tg_text, token, chat_id, timeout=timeout):
            any_sent = True

    if notif_cfg.get("ntfy_enabled", False):
        server = str(notif_cfg.get("ntfy_server") or "https://ntfy.sh")
        plain_details = "\n".join(
            f"- {src.source_name}: {src.error or 'nieznany błąd'}" for src in failed_sources
        )
        payload = {
            "topic": ntfy_topic,
            "title": f"⚠️ vinyl-drop-bot: awaria ({consecutive_count}x z rzędu)",
            "message": f"Wszystkie aktywne źródła zawiodły:\n{plain_details}",
            "priority": 4,
            "tags": ["warning"],
        }
        if _send_ntfy_payload(payload, server, timeout=timeout):
            any_sent = True

    return any_sent


def send_test_notification(config: dict[str, Any]) -> bool:
    """Wysyła testowe powiadomienie sprawdzające poprawność konfiguracji kluczy."""
    notif_cfg = config.get("notifications") or {}
    timeout = int((config.get("settings") or {}).get("request_timeout_seconds", 15))
    token, chat_id, ntfy_topic = _get_credentials()
    any_sent = False

    tg_text = (
        "✅ <b>vinyl-drop-bot: TEST POWIADOMIEŃ</b>\n"
        "Połączenie działa poprawnie! Bot jest gotowy do monitorowania dropów i restocków."
    )

    if notif_cfg.get("telegram_enabled", True):
        if _send_telegram_message(tg_text, token, chat_id, timeout=timeout):
            print("[OK] Wysłano wiadomość testową na Telegram.")
            any_sent = True
        else:
            print("[FAIL] Nie udało się wysłać wiadomości testowej na Telegram.")

    if notif_cfg.get("ntfy_enabled", False):
        server = str(notif_cfg.get("ntfy_server") or "https://ntfy.sh")
        payload = {
            "topic": ntfy_topic,
            "title": "✅ vinyl-drop-bot: TEST POWIADOMIEŃ",
            "message": "Połączenie ntfy.sh działa poprawnie!",
            "priority": 3,
            "tags": ["white_check_mark"],
        }
        if _send_ntfy_payload(payload, server, timeout=timeout):
            print("[OK] Wysłano wiadomość testową na ntfy.sh.")
            any_sent = True
        else:
            print("[FAIL] Nie udało się wysłać wiadomości testowej na ntfy.sh.")

    if not notif_cfg.get("telegram_enabled", True) and not notif_cfg.get("ntfy_enabled", False):
        print("[WARN] Oba kanały powiadomień (Telegram i ntfy.sh) są wyłączone w config.json.")

    return any_sent
