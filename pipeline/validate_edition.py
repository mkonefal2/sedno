"""Bramka jakości (sanity checks) dla wygenerowanego pliku latest.json."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

PIPELINE_DIR = Path(__file__).resolve().parent
if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))

from config import (  # noqa: E402
    DEFAULT_OUTPUT_PATH,
    MAX_ANALYSES,
    NEWS_MAX_CARDS,
    QUALITY_MIN_ANALYSES,
    QUALITY_MIN_CARDS,
)
from models import Edition  # noqa: E402

_HTML_ENTITY_RE = re.compile(
    r"&(?:#\d+|#x[0-9a-fA-F]+|amp|quot|apos|lt|gt|nbsp);"
)
_HTML_TAG_RE = re.compile(r"<(?:/)?(?:p|br|b|i|em|strong|div|span|a|ul|li|h[1-6])\b[^>]*>", re.IGNORECASE)

MIN_TITLE_CHARS = 8
MIN_SUMMARY_CHARS = 20


def _is_valid_http_url(url: str) -> bool:
    parsed = urlparse(url.strip())
    return parsed.scheme in ("http", "https") and bool(parsed.hostname)


def _check_text_quality(label: str, text: str, min_len: int, errors: list[str]) -> None:
    stripped = text.strip()
    if not stripped:
        errors.append(f"{label}: pusty tekst")
        return
    if len(stripped) < min_len:
        errors.append(f"{label}: zbyt krótki tekst ({len(stripped)} < {min_len} znaków): {stripped!r}")
    if _HTML_ENTITY_RE.search(stripped):
        errors.append(f"{label}: wykryto nieodkodowaną encję HTML w {stripped!r}")
    if _HTML_TAG_RE.search(stripped):
        errors.append(f"{label}: wykryto surowy tag HTML w {stripped!r}")


def validate_edition_data(
    data: dict,
    min_cards: int = QUALITY_MIN_CARDS,
    max_cards: int = NEWS_MAX_CARDS,
    min_analyses: int = QUALITY_MIN_ANALYSES,
    max_analyses: int = MAX_ANALYSES,
) -> list[str]:
    """Waliduje słownik JSON wydania i zwraca listę błędów (pusta = OK)."""
    errors: list[str] = []

    if not isinstance(data, dict):
        return ["Główny dokument JSON nie jest obiektem."]

    try:
        edition = Edition.model_validate(data)
    except Exception as exc:
        errors.append(f"Błąd kontraktu Pydantic: {exc}")
        return errors

    if len(edition.cards) < min_cards:
        errors.append(
            f"Tor 1 (cards): za mało kart ({len(edition.cards)} < {min_cards})"
        )
    if len(edition.cards) > max_cards:
        errors.append(
            f"Tor 1 (cards): za dużo kart ({len(edition.cards)} > {max_cards})"
        )
    if len(edition.analyses) < min_analyses:
        errors.append(
            f"Tor 2 (analyses): za mało analiz ({len(edition.analyses)} < {min_analyses})"
        )
    if len(edition.analyses) > max_analyses:
        errors.append(
            f"Tor 2 (analyses): za dużo analiz ({len(edition.analyses)} > {max_analyses})"
        )

    raw_cards = data.get("cards", [])
    seen_card_ids: set[str] = set()
    for idx, card in enumerate(edition.cards, start=1):
        prefix = f"cards[{idx}] ({card.id})"
        if card.id in seen_card_ids:
            errors.append(f"{prefix}: zduplikowane id karty")
        seen_card_ids.add(card.id)

        if idx - 1 < len(raw_cards) and isinstance(raw_cards[idx - 1], dict):
            if "why_it_matters" in raw_cards[idx - 1]:
                errors.append(f"{prefix}: niedozwolone przestarzałe pole 'why_it_matters'")

        _check_text_quality(f"{prefix}.title", card.title, MIN_TITLE_CHARS, errors)
        _check_text_quality(
            f"{prefix}.what_happened", card.what_happened, MIN_SUMMARY_CHARS, errors
        )

        if card.source_count != len(card.sources):
            errors.append(
                f"{prefix}: source_count ({card.source_count}) != len(sources) ({len(card.sources)})"
            )
        if card.publisher_count > card.source_count:
            errors.append(
                f"{prefix}: publisher_count ({card.publisher_count}) > source_count ({card.source_count})"
            )
        for s_idx, src in enumerate(card.sources, start=1):
            _check_text_quality(
                f"{prefix}.sources[{s_idx}].original_title",
                src.original_title,
                3,
                errors,
            )
            if not _is_valid_http_url(src.url):
                errors.append(f"{prefix}.sources[{s_idx}].url: niepoprawny URL {src.url!r}")

    seen_analysis_ids: set[str] = set()
    for idx, item in enumerate(edition.analyses, start=1):
        prefix = f"analyses[{idx}] ({item.id})"
        if item.id in seen_analysis_ids:
            errors.append(f"{prefix}: zduplikowane id analizy")
        seen_analysis_ids.add(item.id)

        _check_text_quality(f"{prefix}.title", item.title, MIN_TITLE_CHARS, errors)
        _check_text_quality(
            f"{prefix}.what_happened", item.what_happened, MIN_SUMMARY_CHARS, errors
        )
        if not _is_valid_http_url(item.url):
            errors.append(f"{prefix}.url: niepoprawny URL {item.url!r}")

    for idx, src in enumerate(edition.sources_registry, start=1):
        prefix = f"sources_registry[{idx}] ({src.name})"
        if not src.name.strip():
            errors.append(f"{prefix}: pusta nazwa źródła")
        if not src.publisher_group.strip():
            errors.append(f"{prefix}: pusta grupa wydawnicza")
        if not _is_valid_http_url(src.url):
            errors.append(f"{prefix}.url: niepoprawny URL {src.url!r}")

    return errors


def validate_edition_file(
    path: Path,
    min_cards: int = QUALITY_MIN_CARDS,
    max_cards: int = NEWS_MAX_CARDS,
    min_analyses: int = QUALITY_MIN_ANALYSES,
    max_analyses: int = MAX_ANALYSES,
) -> list[str]:
    """Wczytuje plik JSON wydania i uruchamia pełny zestaw sanity checks."""
    if not path.exists():
        return [f"Plik wydania nie istnieje: {path}"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"Niepoprawny JSON w {path}: {exc}"]

    return validate_edition_data(
        data,
        min_cards=min_cards,
        max_cards=max_cards,
        min_analyses=min_analyses,
        max_analyses=max_analyses,
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Waliduje jakość wygenerowanego pliku latest.json przed publikacją."
    )
    parser.add_argument(
        "path",
        nargs="?",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help=f"Ścieżka do pliku JSON (domyślnie {DEFAULT_OUTPUT_PATH})",
    )
    parser.add_argument("--min-cards", type=int, default=QUALITY_MIN_CARDS)
    parser.add_argument("--max-cards", type=int, default=NEWS_MAX_CARDS)
    parser.add_argument("--min-analyses", type=int, default=QUALITY_MIN_ANALYSES)
    parser.add_argument("--max-analyses", type=int, default=MAX_ANALYSES)
    args = parser.parse_args()

    errors = validate_edition_file(
        args.path,
        min_cards=args.min_cards,
        max_cards=args.max_cards,
        min_analyses=args.min_analyses,
        max_analyses=args.max_analyses,
    )
    if errors:
        print(f"WALIDACJA NIEUDANA ({len(errors)} błędów) dla {args.path}:")
        for err in errors:
            print(f"  - {err}")
        raise SystemExit(1)

    print(f"WALIDACJA OK: {args.path} spełnia wszystkie bramki jakości.")


if __name__ == "__main__":
    main()
