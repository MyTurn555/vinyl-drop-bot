"""Obsługa trwałego stanu bota w pliku state.json."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def default_state() -> dict[str, Any]:
    """Zwraca domyślną strukturę pustego stanu."""
    return {
        "initialized": False,
        "consecutive_all_fail": 0,
        "last_run_utc": None,
        "items": {},
    }


def load_state(state_path: str | Path) -> dict[str, Any]:
    """Wczytuje state.json; w razie braku lub uszkodzenia zwraca czysty stan."""
    path = Path(state_path)
    if not path.exists():
        return default_state()

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return default_state()
    except (OSError, json.JSONDecodeError):
        return default_state()

    state = default_state()
    state["initialized"] = bool(raw.get("initialized", False))
    state["consecutive_all_fail"] = int(raw.get("consecutive_all_fail", 0))
    state["last_run_utc"] = raw.get("last_run_utc")
    items = raw.get("items")
    state["items"] = items if isinstance(items, dict) else {}
    return state


def _trim_items(items: dict[str, Any], max_items: int) -> dict[str, Any]:
    """Ogranicza rozmiar historii produktów, zostawiając najświeższe wpisy."""
    if max_items <= 0 or len(items) <= max_items:
        return items

    sorted_entries = sorted(
        items.items(),
        key=lambda pair: str(pair[1].get("last_seen_utc") or ""),
        reverse=True,
    )
    return dict(sorted_entries[:max_items])


def save_state(
    state_path: str | Path,
    state: dict[str, Any],
    max_items: int = 5000,
) -> None:
    """Atomicznie zapisuje state.json z kodowaniem UTF-8."""
    path = Path(state_path)
    payload = {
        "initialized": bool(state.get("initialized", False)),
        "consecutive_all_fail": int(state.get("consecutive_all_fail", 0)),
        "last_run_utc": state.get("last_run_utc"),
        "items": _trim_items(dict(state.get("items", {})), max_items),
    }

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    tmp_path.replace(path)
