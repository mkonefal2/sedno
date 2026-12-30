"""Deterministyczny generator dwutorowego wydania Sedno z kanałów RSS."""

from __future__ import annotations

import argparse
import calendar
import email.utils
import hashlib
import html
import json
import logging
import os
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import feedparser
import httpx
import numpy as np
import yaml
from sklearn.cluster import AgglomerativeClustering
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from config import (
    ARCHIVE_RETENTION_DAYS,
    CATEGORIES_ORDER,
    DEFAULT_OUTPUT_PATH,
    HTTP_HEADERS,
    HTTP_MAX_REDIRECTS,
    HTTP_TIMEOUT_SECONDS,
    LOOKBACK_HOURS,
    MAX_ANALYSES,
    MAX_CARDS_PER_CATEGORY,
    MAX_SINGLE_SOURCE_TIER,
    MIN_CARDS_PER_CATEGORY,
    NEGATIVE_LEAD_PATTERNS,
    NEGATIVE_TITLE_PATTERNS,
    NEGATIVE_URL_SEGMENTS,
    NEWS_MAX_CARDS,
    NEXT_EDITION_HOUR,
    PROFILE_PRIORITY,
    REPEAT_PENALTY_FACTOR,
    SIMILARITY_THRESHOLD,
    SOURCES_PATH,
    TIER1_MIN_AVAILABILITY,
    TIMEZONE,
)
from models import (
    AnalysisItem,
    ArticleCluster,
    Category,
    Edition,
    EditionState,
    RawArticle,
    SourceConfig,
    SourceItem,
    canonicalize_url,
)
from summarizer import DeterministicSummarizer

logger = logging.getLogger(__name__)

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")
_MULTI_BANG_RE = re.compile(r"!{2,}")
_MULTI_Q_RE = re.compile(r"\?{2,}")
_MULTI_MIX_RE = re.compile(r"[!?]{2,}")
_ARCHIVE_FILE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\.json$")

_CLICKBAIT_PREFIX_RE = re.compile(
    r"^\s*(?:"
    r"\[[^\]]{2,24}\]\s*|"
    r"(?:PILNE|BREAKING|ZOBACZ|WIDEO|VIDEO|TYLKO U NAS|NA ŻYWO|RELACJA NA ŻYWO|"
    r"SZOK|HIT|WAŻNE|UWAGA|ALARM|RAPORT|NOWE INFORMACJE|SPRAWDŹ|AKTUALIZACJA)"
    r"\s*[:!|–—-]\s*"
    r")+",
    flags=re.IGNORECASE,
)

_RSS_TRAILER_RE = re.compile(
    r"\s*(?:Czytaj więcej.*|Zobacz więcej.*|Artykuł .* pojawił się najpierw.*|"
    r"The post .* appeared first on .*)\s*$",
    flags=re.IGNORECASE,
)

_NEGATIVE_TITLE_RES = tuple(
    re.compile(pattern, flags=re.IGNORECASE) for pattern in NEGATIVE_TITLE_PATTERNS
)
_NEGATIVE_LEAD_RES = tuple(
    re.compile(pattern, flags=re.IGNORECASE) for pattern in NEGATIVE_LEAD_PATTERNS
)
_NEGATIVE_URL_SEGMENTS_LOWER = tuple(seg.lower() for seg in NEGATIVE_URL_SEGMENTS)

_NOISE_REASON_KEYS = ("url_pattern", "keyword", "empty_title")
_ERROR_TYPE_KEYS = (
    "timeout",
    "http_4xx",
    "http_5xx",
    "invalid_xml",
    "empty_feed",
    "network_error",
)


class InvalidXmlError(ValueError):
    """Odpowiedź HTTP nie zawiera poprawnego dokumentu RSS/Atom XML."""


class EmptyFeedError(ValueError):
    """Poprawna odpowiedź XML nie zawiera żadnych wpisów."""


@dataclass(frozen=True)
class FeedFailure:
    """Diagnostyka pojedynczego błędu pobierania kanału RSS."""

    name: str
    rss_url: str
    tier: int
    kind: str
    error_type: str
    detail: str


@dataclass(frozen=True)
class FetchReport:
    """Wynik pobierania artykułów ze wszystkich skonfigurowanych kanałów RSS."""

    articles: list[RawArticle]
    ok_feeds: int
    total_feeds: int
    failed_feeds: list[tuple[str, str]]
    disabled_feeds: list[str] = field(default_factory=list)
    tier1_total: int = 0
    tier1_ok: int = 0
    failed_by_type: dict[str, int] = field(default_factory=dict)
    failures: list[FeedFailure] = field(default_factory=list)


@dataclass(frozen=True)
class BuildStats:
    """Statystyki budowy dwutorowego wydania i kontrola zdrowia."""

    total_feeds: int
    ok_feeds: int
    disabled_feeds: int
    failed_feeds: int
    tier1_total: int
    tier1_ok: int
    failed_by_type: dict[str, int]
    lookback_hours: int
    fetched_articles: int
    filtered_stale: int
    filtered_noise: int
    noise_by_reason: dict[str, int]
    news_articles: int
    analysis_articles: int
    total_clusters: int
    multi_source_clusters: int
    repeated_cards: int
    selected_cards: int
    selected_analyses: int
    cards_by_category: dict[str, int]
    warnings: list[str] = field(default_factory=list)


def _unescape_plain(text: str) -> str:
    if not text:
        return ""
    value = html.unescape(text)
    value = html.unescape(value)
    value = value.replace("\xa0", " ")
    return _WHITESPACE_RE.sub(" ", value).strip()


def clean_text(text: str, is_title: bool = False) -> str:
    """Usuwa HTML, encje, oczywisty clickbait i nadmiarowe spacje."""
    if not text:
        return ""

    value = html.unescape(text)
    value = _HTML_TAG_RE.sub(" ", value)
    value = html.unescape(value)
    value = value.replace("\xa0", " ")
    value = _WHITESPACE_RE.sub(" ", value).strip()

    value = _CLICKBAIT_PREFIX_RE.sub("", value).strip()
    if not is_title:
        value = _RSS_TRAILER_RE.sub("", value).strip()

    value = _MULTI_BANG_RE.sub("", value)
    value = _MULTI_Q_RE.sub("?", value)
    value = _MULTI_MIX_RE.sub("?", value)

    if is_title:
        value = value.rstrip("!").strip()
        value = value.rstrip(" -–—|").strip()

    return _WHITESPACE_RE.sub(" ", value).strip()


def classify_noise_reason(article: RawArticle) -> Optional[str]:
    """Zwraca powód odrzucenia ('empty_title', 'url_pattern', 'keyword') lub None.

    Dla źródeł eksperckich (`kind == 'analysis'`) sprawdzamy wyłącznie tytuł i URL,
    aby nie odrzucać wartościowych tekstów przez pojedynczą wzmiankę w leadzie.
    """
    if not article.cleaned_title.strip():
        return "empty_title"

    url_path = urlparse(article.url).path.lower()
    if url_path and any(seg in url_path for seg in _NEGATIVE_URL_SEGMENTS_LOWER):
        return "url_pattern"

    for text in (article.cleaned_title, article.original_title):
        if any(regex.search(text) for regex in _NEGATIVE_TITLE_RES):
            return "keyword"

    if article.kind != "analysis":
        lead_prefix = article.cleaned_lead[:200]
        if lead_prefix and any(regex.search(lead_prefix) for regex in _NEGATIVE_LEAD_RES):
            return "keyword"

    return None


def is_noise_article(article: RawArticle) -> bool:
    return classify_noise_reason(article) is not None


def filter_noise_articles(
    articles: list[RawArticle],
) -> tuple[list[RawArticle], dict[str, int]]:
    """Odrzuca szum i zwraca `(pozostawione, liczniki_odrzucen_wg_powodu)`."""
    kept: list[RawArticle] = []
    reasons: dict[str, int] = {key: 0 for key in _NOISE_REASON_KEYS}

    for article in articles:
        reason = classify_noise_reason(article)
        if reason is not None:
            reasons[reason] = reasons.get(reason, 0) + 1
        else:
            kept.append(article)

    total_rejected = sum(reasons.values())
    if total_rejected > 0:
        logger.info(
            "Filtr szumu odrzucił %d artykułów (url_pattern=%d, keyword=%d, empty_title=%d)",
            total_rejected,
            reasons["url_pattern"],
            reasons["keyword"],
            reasons["empty_title"],
        )
    return kept, reasons


def filter_by_freshness(
    articles: list[RawArticle],
    now_utc: datetime,
    lookback_hours: int = LOOKBACK_HOURS,
) -> tuple[list[RawArticle], int]:
    """Ogranicza listę artykułów do okna `lookback_hours` godzin względem `now_utc`."""
    cutoff_utc = now_utc - timedelta(hours=lookback_hours)
    kept: list[RawArticle] = []
    stale_count = 0

    for article in articles:
        published = article.published_at
        if published.tzinfo is None:
            published = published.replace(tzinfo=timezone.utc)
        else:
            published = published.astimezone(timezone.utc)

        if published < cutoff_utc:
            stale_count += 1
        else:
            kept.append(article)

    return kept, stale_count


def _slugify(value: str, fallback: str) -> str:
    normalized = (
        unicodedata.normalize("NFKD", value)
        .encode("ascii", "ignore")
        .decode("ascii")
        .lower()
    )
    slug = re.sub(r"[^a-z0-9]+", "-", normalized).strip("-")
    if not slug:
        return fallback
    return slug[:64].rstrip("-")


def compute_cluster_hash(cluster: ArticleCluster) -> str:
    """Stabilny 16-znakowy hash klastra do wykrywania powtórek między wydaniami."""
    rep_title = DeterministicSummarizer().select_representative(cluster).cleaned_title
    raw_key = f"{cluster.category}:{_slugify(rep_title, cluster.cluster_id)}"
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:16]


def load_state(path: Path) -> Optional[EditionState]:
    """Wczytuje poprzedni stan wydań (`state.json`); brak/błąd zwraca None."""
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return EditionState.model_validate(data)
    except Exception as exc:
        logger.warning("Nie udało się wczytać pliku stanu %s (%s) — startuję od zera.", path, exc)
        return None


def save_state(
    path: Path,
    edition: Edition,
    selected_clusters: list[ArticleCluster],
    now: Optional[datetime] = None,
) -> EditionState:
    """Zapisuje lekki plik `state.json` z hashami klastrów, URL-ami i ID analiz."""
    tz = ZoneInfo(TIMEZONE)
    current_local = (now or datetime.now(tz)).astimezone(tz)

    cluster_hashes = sorted({compute_cluster_hash(c) for c in selected_clusters})
    canonical_urls = sorted(
        {
            canonicalize_url(article.url)
            for cluster in selected_clusters
            for article in cluster.articles
            if article.url
        }
    )
    analysis_ids = sorted({item.id for item in edition.analyses})
    analysis_urls = sorted({canonicalize_url(item.url) for item in edition.analyses})

    state = EditionState(
        updated_at=current_local.isoformat(timespec="seconds"),
        edition_date=edition.edition_date,
        cluster_hashes=cluster_hashes,
        canonical_urls=canonical_urls,
        analysis_ids=analysis_ids,
        analysis_urls=analysis_urls,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(state.model_dump_json(indent=2), encoding="utf-8")
    return state


def write_archive_with_retention(
    edition: Edition,
    archive_dir: Path,
    retention: int = ARCHIVE_RETENTION_DAYS,
) -> tuple[Path, list[Path]]:
    """Zapisuje `editions/YYYY-MM-DD.json` i usuwa najstarsze pliki ponad `retention`."""
    archive_dir.mkdir(parents=True, exist_ok=True)
    target_path = archive_dir / f"{edition.edition_date}.json"
    target_path.write_text(edition.model_dump_json(indent=2), encoding="utf-8")

    removed: list[Path] = []
    if retention >= 1:
        edition_files = sorted(
            (p for p in archive_dir.iterdir() if p.is_file() and _ARCHIVE_FILE_RE.match(p.name)),
            key=lambda p: p.name,
            reverse=True,
        )
        for stale_file in edition_files[retention:]:
            stale_file.unlink(missing_ok=True)
            removed.append(stale_file)

    return target_path, removed


def _parse_raw_date_string(raw_value: str) -> Optional[datetime]:
    text = raw_value.strip()
    if not text:
        return None

    try:
        dt = email.utils.parsedate_to_datetime(text)
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except (TypeError, ValueError, IndexError):
        pass

    try:
        iso_candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
        dt = datetime.fromisoformat(iso_candidate)
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _entry_get(entry: object, key: str) -> object:
    val = getattr(entry, key, None)
    if val is not None:
        return val
    if isinstance(entry, dict):
        return entry.get(key)
    return None


def _parse_entry_timestamp(
    entry: object, fallback_utc: datetime
) -> tuple[datetime, bool]:
    """Parsuje datę wpisu RSS/Atom/Feedburner; zwraca `(datetime_utc, used_fallback)`."""
    for attr in ("published_parsed", "updated_parsed", "created_parsed"):
        parsed = _entry_get(entry, attr)
        if parsed:
            try:
                ts = calendar.timegm(parsed)
                return datetime.fromtimestamp(ts, tz=timezone.utc), False
            except (OverflowError, ValueError, TypeError):
                continue

    for attr in ("published", "updated", "dc_date", "created"):
        raw = _entry_get(entry, attr)
        if isinstance(raw, str):
            dt = _parse_raw_date_string(raw)
            if dt is not None:
                return dt, False

    return fallback_utc, True


def _classify_feed_error(exc: Exception) -> tuple[str, str]:
    if isinstance(exc, InvalidXmlError):
        return "invalid_xml", str(exc)
    if isinstance(exc, EmptyFeedError):
        return "empty_feed", str(exc)
    if isinstance(exc, httpx.TimeoutException):
        return "timeout", f"timeout ({HTTP_TIMEOUT_SECONDS:.0f}s)"
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if 400 <= code < 500:
            return "http_4xx", f"HTTP {code}"
        if 500 <= code < 600:
            return "http_5xx", f"HTTP {code}"
        return "network_error", f"HTTP {code}"
    if isinstance(exc, httpx.TooManyRedirects):
        return "network_error", f"zbyt wiele przekierowań (>{HTTP_MAX_REDIRECTS})"
    return "network_error", str(exc) or type(exc).__name__


def load_sources(path: Path = SOURCES_PATH) -> list[SourceConfig]:
    """Wczytuje i waliduje listę kanałów RSS z pliku YAML."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or "sources" not in raw:
        raise ValueError(f"Plik {path} musi zawierać główny klucz 'sources'.")
    return [SourceConfig.model_validate(item) for item in raw["sources"]]


def fetch_feed_articles(
    source: SourceConfig,
    cutoff_utc: datetime,
    client: httpx.Client,
    now_utc: Optional[datetime] = None,
) -> list[RawArticle]:
    """Pobiera wyłącznie metadane (tytuł, lead, datę, link) z kanału RSS."""
    current_utc = now_utc or datetime.now(timezone.utc)
    response = client.get(source.rss_url)
    response.raise_for_status()

    final_url = str(response.url)
    if final_url.rstrip("/") != source.rss_url.rstrip("/"):
        logger.debug("Przekierowanie %s -> %s", source.rss_url, final_url)

    content_type = response.headers.get("content-type", "").lower()
    parsed = feedparser.parse(response.content)
    if not parsed.entries:
        if parsed.bozo:
            raise InvalidXmlError(f"niepoprawny XML RSS ({parsed.bozo_exception})")
        if "text/html" in content_type:
            raise InvalidXmlError(f"zwrócono HTML zamiast XML (content-type={content_type})")
        raise EmptyFeedError("pusty feed (0 wpisów)")

    articles: list[RawArticle] = []
    seen_urls: set[str] = set()
    stale_entries = 0
    missing_date_entries = 0

    for entry in parsed.entries:
        url = (entry.get("link") or "").strip()
        if not url or not url.startswith(("http://", "https://")) or url in seen_urls:
            continue

        published_utc, used_fallback = _parse_entry_timestamp(
            entry, fallback_utc=current_utc
        )
        if used_fallback:
            missing_date_entries += 1
        if published_utc < cutoff_utc:
            stale_entries += 1
            continue

        raw_title = (entry.get("title") or "").strip()
        raw_lead = (entry.get("summary") or entry.get("description") or "").strip()

        cleaned_title = clean_text(raw_title, is_title=True)
        if not cleaned_title:
            continue
        cleaned_lead = clean_text(raw_lead, is_title=False)
        display_title = _unescape_plain(raw_title) or cleaned_title

        seen_urls.add(url)
        articles.append(
            RawArticle(
                source_name=source.name,
                category=source.category,
                profile=source.profile,
                kind=source.kind,
                tier=source.tier,
                original_title=display_title,
                cleaned_title=cleaned_title,
                cleaned_lead=cleaned_lead,
                url=url,
                published_at=published_utc,
            )
        )

    if not articles and parsed.entries:
        logger.info(
            "Źródło %-26s: 0 w oknie (starszych=%d, brak_daty=%d, url=%s)",
            source.name,
            stale_entries,
            missing_date_entries,
            final_url,
        )
    elif missing_date_entries > 0:
        logger.debug(
            "Źródło %s: %d wpisów bez daty (użyto bieżącego czasu UTC)",
            source.name,
            missing_date_entries,
        )

    return articles


def fetch_all_articles_with_report(
    sources: list[SourceConfig],
    lookback_hours: int = LOOKBACK_HOURS,
    transport: Optional[httpx.BaseTransport] = None,
    ci_mode: bool = False,
) -> FetchReport:
    """Pobiera artykuły z aktywnych kanałów RSS z fallbackiem i klasyfikacją błędów."""
    now_utc = datetime.now(timezone.utc)
    cutoff_utc = now_utc - timedelta(hours=lookback_hours)
    collected: list[RawArticle] = []
    ok_feeds = 0
    tier1_total = 0
    tier1_ok = 0
    failed_feeds: list[tuple[str, str]] = []
    disabled_feeds: list[str] = []
    failed_by_type: dict[str, int] = {key: 0 for key in _ERROR_TYPE_KEYS}
    failures: list[FeedFailure] = []

    with httpx.Client(
        headers=HTTP_HEADERS,
        timeout=HTTP_TIMEOUT_SECONDS,
        follow_redirects=True,
        max_redirects=HTTP_MAX_REDIRECTS,
        transport=transport,
    ) as client:
        for source in sources:
            if not source.enabled or (ci_mode and not source.ci_enabled):
                reason = "enabled=false" if not source.enabled else "ci_enabled=false"
                disabled_feeds.append(source.name)
                logger.info("Pominięto wyłączone źródło %s (%s)", source.name, reason)
                continue

            if source.tier == 1:
                tier1_total += 1

            try:
                items = fetch_feed_articles(source, cutoff_utc, client, now_utc=now_utc)
                ok_feeds += 1
                if source.tier == 1:
                    tier1_ok += 1
                logger.info(
                    "Źródło %-26s [%s/T%d] -> %d artykułów",
                    source.name,
                    source.kind,
                    source.tier,
                    len(items),
                )
                collected.extend(items)
            except Exception as exc:
                err_type, detail = _classify_feed_error(exc)

                if source.fallback_rss_url:
                    logger.warning(
                        "Błąd głównego RSS %s [%s: %s] — próbuję fallback %s",
                        source.name,
                        err_type,
                        detail,
                        source.fallback_rss_url,
                    )
                    fallback_source = source.model_copy(
                        update={"rss_url": source.fallback_rss_url}
                    )
                    try:
                        items = fetch_feed_articles(
                            fallback_source, cutoff_utc, client, now_utc=now_utc
                        )
                        ok_feeds += 1
                        if source.tier == 1:
                            tier1_ok += 1
                        logger.info(
                            "Źródło %-26s [FALLBACK %s/T%d] -> %d artykułów",
                            source.name,
                            source.kind,
                            source.tier,
                            len(items),
                        )
                        collected.extend(items)
                        continue
                    except Exception as fb_exc:
                        err_type, fb_detail = _classify_feed_error(fb_exc)
                        detail = f"{detail}; fallback: {fb_detail}"

                failed_by_type[err_type] = failed_by_type.get(err_type, 0) + 1
                failed_feeds.append((source.name, f"{err_type}: {detail}"))
                failures.append(
                    FeedFailure(
                        name=source.name,
                        rss_url=source.rss_url,
                        tier=source.tier,
                        kind=source.kind,
                        error_type=err_type,
                        detail=detail,
                    )
                )
                logger.warning(
                    "Błąd źródła %s [%s | %s]: %s",
                    source.name,
                    err_type,
                    source.rss_url,
                    detail,
                )

    return FetchReport(
        articles=collected,
        ok_feeds=ok_feeds,
        total_feeds=len(sources),
        failed_feeds=failed_feeds,
        disabled_feeds=disabled_feeds,
        tier1_total=tier1_total,
        tier1_ok=tier1_ok,
        failed_by_type=failed_by_type,
        failures=failures,
    )


def fetch_all_articles(
    sources: list[SourceConfig], lookback_hours: int = LOOKBACK_HOURS
) -> list[RawArticle]:
    return fetch_all_articles_with_report(sources, lookback_hours=lookback_hours).articles


def check_feeds(sources: list[SourceConfig], ci_mode: bool = False) -> int:
    """Sprawdza dostępność wszystkich kanałów RSS z sources.yaml."""
    ok_count = 0
    skipped_count = 0
    failed: list[FeedFailure] = []

    with httpx.Client(
        headers=HTTP_HEADERS,
        timeout=HTTP_TIMEOUT_SECONDS,
        follow_redirects=True,
        max_redirects=HTTP_MAX_REDIRECTS,
    ) as client:
        for source in sources:
            if not source.enabled or (ci_mode and not source.ci_enabled):
                skipped_count += 1
                flag = "enabled=false" if not source.enabled else "ci_enabled=false"
                logger.info(
                    "SKIP [%-10s | %-8s | T%d] %-26s (%s) %s",
                    source.category,
                    source.kind,
                    source.tier,
                    source.name,
                    flag,
                    source.rss_url,
                )
                continue

            try:
                response = client.get(source.rss_url)
                response.raise_for_status()
                parsed = feedparser.parse(response.content)
                entry_count = len(parsed.entries)
                if entry_count == 0:
                    if parsed.bozo:
                        raise InvalidXmlError(f"niepoprawny XML ({parsed.bozo_exception})")
                    raise EmptyFeedError("pusty feed (0 wpisów)")
                ok_count += 1
                logger.info(
                    "OK   [%-10s | %-8s | T%d] %-26s (%3d wpisów) %s",
                    source.category,
                    source.kind,
                    source.tier,
                    source.name,
                    entry_count,
                    str(response.url),
                )
            except Exception as exc:
                err_type, detail = _classify_feed_error(exc)
                failed.append(
                    FeedFailure(
                        name=source.name,
                        rss_url=source.rss_url,
                        tier=source.tier,
                        kind=source.kind,
                        error_type=err_type,
                        detail=detail,
                    )
                )
                logger.warning(
                    "FAIL [%-10s | %-8s | T%d] %-26s (%s: %s) %s",
                    source.category,
                    source.kind,
                    source.tier,
                    source.name,
                    err_type,
                    detail,
                    source.rss_url,
                )

    print("\n=== Raport sprawdzania kanałów RSS ===")
    print(f"Działające: {ok_count} | Wyłączone: {skipped_count} | Błędy: {len(failed)}")
    if failed:
        print("Lista problematycznych kanałów:")
        for item in failed:
            print(f"  - {item.name} [T{item.tier} | {item.error_type}]: {item.detail} ({item.rss_url})")
    return 0 if not failed else 1


def _resolve_cluster_category(articles: list[RawArticle]) -> Category:
    counts = Counter(article.category for article in articles)
    max_count = max(counts.values())
    tied = [cat for cat, cnt in counts.items() if cnt == max_count]
    if len(tied) == 1:
        return tied[0]

    best_article = min(
        (a for a in articles if a.category in tied),
        key=lambda a: (a.tier, PROFILE_PRIORITY.get(a.profile, 99)),
    )
    return best_article.category


def _deduplicate_by_source(articles: list[RawArticle]) -> list[RawArticle]:
    """Zostawia po jednym artykule na unikalną redakcję (domenę) wg (tier, -len(lead))."""
    best_by_outlet: dict[str, RawArticle] = {}
    for article in articles:
        outlet_key = article.outlet_domain
        existing = best_by_outlet.get(outlet_key)
        if existing is None:
            best_by_outlet[outlet_key] = article
            continue
        candidate_rank = (
            article.tier,
            -len(article.cleaned_lead.strip()),
            -article.published_at.timestamp(),
        )
        existing_rank = (
            existing.tier,
            -len(existing.cleaned_lead.strip()),
            -existing.published_at.timestamp(),
        )
        if candidate_rank < existing_rank:
            best_by_outlet[outlet_key] = article

    return sorted(
        best_by_outlet.values(),
        key=lambda a: (
            a.tier,
            -len(a.cleaned_lead.strip()),
            PROFILE_PRIORITY.get(a.profile, 99),
            a.source_name.lower(),
        ),
    )


def cluster_articles(
    articles: list[RawArticle], threshold: float = SIMILARITY_THRESHOLD
) -> list[ArticleCluster]:
    """Grupuje artykuły tematycznie używając n-gramów znakowych TF-IDF (char_wb)."""
    if not articles:
        return []

    if len(articles) == 1:
        single = articles[0]
        return [
            ArticleCluster(
                cluster_id=f"c-1-{_slugify(single.cleaned_title, 'wydarzenie')}",
                category=single.category,
                articles=[single],
            )
        ]

    corpus = [
        f"{a.cleaned_title} {a.cleaned_title} {a.cleaned_lead}" for a in articles
    ]

    effective_max_df = 0.85 if len(articles) >= 10 else 1.0
    vectorizer = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(3, 5),
        min_df=1,
        max_df=effective_max_df,
        sublinear_tf=True,
    )
    tfidf_matrix = vectorizer.fit_transform(corpus)
    similarity = cosine_similarity(tfidf_matrix)

    distance = np.clip(1.0 - similarity, 0.0, 1.0)
    np.fill_diagonal(distance, 0.0)

    distance_threshold = float(np.clip(1.0 - threshold, 0.0, 1.0))
    model = AgglomerativeClustering(
        n_clusters=None,
        metric="precomputed",
        linkage="average",
        distance_threshold=distance_threshold,
    )
    labels = model.fit_predict(distance)

    grouped: dict[int, list[RawArticle]] = {}
    for label, article in zip(labels, articles):
        grouped.setdefault(int(label), []).append(article)

    clusters: list[ArticleCluster] = []
    for idx, (_, group_articles) in enumerate(sorted(grouped.items()), start=1):
        deduped = _deduplicate_by_source(group_articles)
        category = _resolve_cluster_category(deduped)
        lead_title = deduped[0].cleaned_title
        cluster_id = _slugify(f"{category}-{lead_title}", fallback=f"karta-{idx}")
        clusters.append(
            ArticleCluster(
                cluster_id=cluster_id,
                category=category,
                articles=deduped,
            )
        )

    return clusters


def _is_repeated_cluster(
    cluster: ArticleCluster, prev_hashes: set[str], prev_urls: set[str]
) -> bool:
    if not prev_hashes and not prev_urls:
        return False
    if compute_cluster_hash(cluster) in prev_hashes:
        return True
    return any(canonicalize_url(a.url) in prev_urls for a in cluster.articles)


def _cluster_sort_key(
    cluster: ArticleCluster,
    prev_hashes: set[str],
    prev_urls: set[str],
    repeat_penalty: float,
) -> tuple[float, float, int]:
    """Klucz sortowania Toru 1: waga tierów (z karą za powtórkę), potem świeżość."""
    score = cluster.weighted_score
    if _is_repeated_cluster(cluster, prev_hashes, prev_urls):
        score *= repeat_penalty
    return (
        -score,
        -cluster.newest_published_at.timestamp(),
        -cluster.unique_source_count,
    )


def select_news_clusters(
    clusters: list[ArticleCluster],
    max_cards: int = NEWS_MAX_CARDS,
    min_per_category: int = MIN_CARDS_PER_CATEGORY,
    max_per_category: int = MAX_CARDS_PER_CATEGORY,
    max_single_source_tier: int = MAX_SINGLE_SOURCE_TIER,
    prev_state: Optional[EditionState] = None,
    repeat_penalty: float = REPEAT_PENALTY_FACTOR,
) -> list[ArticleCluster]:
    """Tor 1: do 12 kart z gwarantowanym min. 2/kat., max 4/kat. i karą za powtórki."""
    prev_hashes = set(prev_state.cluster_hashes) if prev_state else set()
    prev_urls = set(prev_state.canonical_urls) if prev_state else set()

    def _sort_key(cluster: ArticleCluster) -> tuple[float, float, int]:
        return _cluster_sort_key(cluster, prev_hashes, prev_urls, repeat_penalty)

    selected: list[ArticleCluster] = []
    selected_ids: set[int] = set()
    cat_counts: Counter[Category] = Counter()

    def _add(cluster: ArticleCluster) -> None:
        selected.append(cluster)
        selected_ids.add(id(cluster))
        cat_counts[cluster.category] += 1

    # Przebieg 1: gwarantowane kwoty minimalne dla każdej kategorii.
    for category in CATEGORIES_ORDER:
        cat_multi = sorted(
            [
                c
                for c in clusters
                if c.category == category and c.unique_source_count >= 2
            ],
            key=_sort_key,
        )
        for cluster in cat_multi:
            if len(selected) >= max_cards or cat_counts[category] >= min_per_category:
                break
            _add(cluster)

        if len(selected) < max_cards and cat_counts[category] < min_per_category:
            cat_single_quality = sorted(
                [
                    c
                    for c in clusters
                    if c.category == category
                    and c.unique_source_count == 1
                    and c.best_tier <= max_single_source_tier
                    and id(c) not in selected_ids
                ],
                key=lambda c: (
                    _is_repeated_cluster(c, prev_hashes, prev_urls),
                    c.best_tier,
                    -c.newest_published_at.timestamp(),
                ),
            )
            for cluster in cat_single_quality:
                if (
                    len(selected) >= max_cards
                    or cat_counts[category] >= min_per_category
                ):
                    break
                _add(cluster)

    # Przebieg 2: uzupełnienie do max_cards najlepszymi pozostałymi klastrami (max 4 / kat.).
    if len(selected) < max_cards:
        remaining_multi = sorted(
            [
                c
                for c in clusters
                if c.unique_source_count >= 2 and id(c) not in selected_ids
            ],
            key=_sort_key,
        )
        for cluster in remaining_multi:
            if len(selected) >= max_cards:
                break
            if cat_counts[cluster.category] >= max_per_category:
                continue
            _add(cluster)

    if len(selected) < max_cards:
        remaining_single = sorted(
            [
                c
                for c in clusters
                if c.unique_source_count == 1
                and c.best_tier <= max_single_source_tier
                and id(c) not in selected_ids
            ],
            key=lambda c: (
                _is_repeated_cluster(c, prev_hashes, prev_urls),
                c.best_tier,
                -c.newest_published_at.timestamp(),
            ),
        )
        for cluster in remaining_single:
            if len(selected) >= max_cards:
                break
            if cat_counts[cluster.category] >= max_per_category:
                continue
            _add(cluster)

    return sorted(selected, key=_sort_key)


def select_analyses(
    articles: list[RawArticle],
    max_items: int = MAX_ANALYSES,
    prev_state: Optional[EditionState] = None,
) -> list[RawArticle]:
    """Tor 2: do 4 analiz wg (świeżość względem stanu, tier, -timestamp), max 1 na źródło."""
    prev_urls = set(prev_state.analysis_urls) if prev_state else set()
    ordered = sorted(
        articles,
        key=lambda article: (
            canonicalize_url(article.url) in prev_urls,
            article.tier,
            -article.published_at.timestamp(),
            PROFILE_PRIORITY.get(article.profile, 99),
        ),
    )

    selected: list[RawArticle] = []
    seen_outlets: set[str] = set()

    for article in ordered:
        if len(selected) >= max_items:
            break
        outlet = article.outlet_domain
        if outlet in seen_outlets:
            continue
        seen_outlets.add(outlet)
        selected.append(article)

    return selected


def _evaluate_warnings(
    tier1_total: int,
    tier1_ok: int,
    selected_cards: int,
    selected_analyses: int,
) -> list[str]:
    warnings: list[str] = []
    if tier1_total > 0:
        ratio = tier1_ok / tier1_total
        if ratio < TIER1_MIN_AVAILABILITY:
            warnings.append(
                f"Spadek dostępności źródeł tier 1: {tier1_ok}/{tier1_total} ({ratio:.0%} < {TIER1_MIN_AVAILABILITY:.0%})."
            )
    if selected_cards == 0:
        warnings.append("Tor 1 (news) wygenerował 0 kart wydarzeń.")
    if selected_analyses == 0:
        warnings.append("Tor 2 (analysis) wygenerował 0 analiz i raportów.")
    return warnings


def build_edition_with_stats(
    articles: list[RawArticle],
    threshold: float = SIMILARITY_THRESHOLD,
    max_cards: int = NEWS_MAX_CARDS,
    min_per_category: int = MIN_CARDS_PER_CATEGORY,
    max_per_category: int = MAX_CARDS_PER_CATEGORY,
    max_analyses: int = MAX_ANALYSES,
    lookback_hours: int = LOOKBACK_HOURS,
    prev_state: Optional[EditionState] = None,
    repeat_penalty: float = REPEAT_PENALTY_FACTOR,
    now: Optional[datetime] = None,
    total_feeds: int = 0,
    ok_feeds: int = 0,
    disabled_feeds: int = 0,
    failed_feeds: int = 0,
    tier1_total: int = 0,
    tier1_ok: int = 0,
    failed_by_type: Optional[dict[str, int]] = None,
) -> tuple[Edition, BuildStats, list[ArticleCluster]]:
    """Buduje zwalidowany obiekt `Edition`, statystyki oraz wybrane klastry Toru 1."""
    tz = ZoneInfo(TIMEZONE)
    current_local = (now or datetime.now(tz)).astimezone(tz)
    current_utc = current_local.astimezone(timezone.utc)
    next_morning = (current_local + timedelta(days=1)).replace(
        hour=NEXT_EDITION_HOUR, minute=0, second=0, microsecond=0
    )

    fresh_articles, stale_count = filter_by_freshness(
        articles, now_utc=current_utc, lookback_hours=lookback_hours
    )
    clean_articles, noise_reasons = filter_noise_articles(fresh_articles)
    total_noise = sum(noise_reasons.values())

    summarizer = DeterministicSummarizer()
    news_articles = [a for a in clean_articles if a.kind == "news"]
    analysis_articles = [a for a in clean_articles if a.kind == "analysis"]

    clusters = cluster_articles(news_articles, threshold=threshold)
    multi_source_count = sum(1 for c in clusters if c.unique_source_count >= 2)
    chosen_clusters = select_news_clusters(
        clusters,
        max_cards=max_cards,
        min_per_category=min_per_category,
        max_per_category=max_per_category,
        prev_state=prev_state,
        repeat_penalty=repeat_penalty,
    )

    prev_hashes = set(prev_state.cluster_hashes) if prev_state else set()
    prev_urls = set(prev_state.canonical_urls) if prev_state else set()
    repeated_cards = sum(
        1 for c in chosen_clusters if _is_repeated_cluster(c, prev_hashes, prev_urls)
    )

    cards_payload: list[dict] = []
    used_ids: set[str] = set()
    category_counter: Counter[str] = Counter()

    for idx, cluster in enumerate(chosen_clusters, start=1):
        content = summarizer.summarize_cluster(cluster)
        sources = [
            SourceItem(
                name=article.source_name,
                profile=article.profile,
                original_title=article.original_title,
                url=article.url,
            )
            for article in cluster.articles
        ]

        card_id = cluster.cluster_id
        if card_id in used_ids:
            card_id = f"{card_id}-{idx}"
        used_ids.add(card_id)
        category_counter[cluster.category] += 1

        cards_payload.append(
            {
                "id": card_id,
                "category": cluster.category,
                "title": content.title,
                "what_happened": content.what_happened,
                "source_count": len(sources),
                "sources": [s.model_dump() for s in sources],
            }
        )

    chosen_analyses = select_analyses(
        analysis_articles, max_items=max_analyses, prev_state=prev_state
    )
    analyses_payload: list[dict] = []
    used_analysis_ids: set[str] = set()

    for idx, article in enumerate(chosen_analyses, start=1):
        content = summarizer.summarize_article(article)
        base_id = _slugify(
            f"analiza-{article.category}-{content.title}",
            fallback=f"analiza-{idx}",
        )
        analysis_id = base_id if base_id not in used_analysis_ids else f"{base_id}-{idx}"
        used_analysis_ids.add(analysis_id)

        analyses_payload.append(
            AnalysisItem(
                id=analysis_id,
                category=article.category,
                title=content.title,
                what_happened=content.what_happened,
                source_name=article.source_name,
                profile=article.profile,
                tier=article.tier,
                url=article.url,
                published_at=article.published_at.astimezone(tz).isoformat(
                    timespec="seconds"
                ),
            ).model_dump()
        )

    edition = Edition.model_validate(
        {
            "edition_date": current_local.date().isoformat(),
            "generated_at": current_local.isoformat(timespec="seconds"),
            "next_edition_at": next_morning.isoformat(timespec="seconds"),
            "mode": "deterministic",
            "cards": cards_payload,
            "analyses": analyses_payload,
        }
    )

    warnings = _evaluate_warnings(
        tier1_total=tier1_total,
        tier1_ok=tier1_ok,
        selected_cards=len(edition.cards),
        selected_analyses=len(edition.analyses),
    )

    stats = BuildStats(
        total_feeds=total_feeds,
        ok_feeds=ok_feeds,
        disabled_feeds=disabled_feeds,
        failed_feeds=failed_feeds,
        tier1_total=tier1_total,
        tier1_ok=tier1_ok,
        failed_by_type=failed_by_type or {key: 0 for key in _ERROR_TYPE_KEYS},
        lookback_hours=lookback_hours,
        fetched_articles=len(articles),
        filtered_stale=stale_count,
        filtered_noise=total_noise,
        noise_by_reason=noise_reasons,
        news_articles=len(news_articles),
        analysis_articles=len(analysis_articles),
        total_clusters=len(clusters),
        multi_source_clusters=multi_source_count,
        repeated_cards=repeated_cards,
        selected_cards=len(edition.cards),
        selected_analyses=len(edition.analyses),
        cards_by_category={
            cat: category_counter.get(cat, 0) for cat in CATEGORIES_ORDER
        },
        warnings=warnings,
    )
    return edition, stats, chosen_clusters


def build_edition_from_articles(
    articles: list[RawArticle],
    threshold: float = SIMILARITY_THRESHOLD,
    max_cards: int = NEWS_MAX_CARDS,
    min_per_category: int = MIN_CARDS_PER_CATEGORY,
    max_per_category: int = MAX_CARDS_PER_CATEGORY,
    max_analyses: int = MAX_ANALYSES,
    lookback_hours: int = LOOKBACK_HOURS,
    now: Optional[datetime] = None,
) -> Edition:
    edition, _, _ = build_edition_with_stats(
        articles=articles,
        threshold=threshold,
        max_cards=max_cards,
        min_per_category=min_per_category,
        max_per_category=max_per_category,
        max_analyses=max_analyses,
        lookback_hours=lookback_hours,
        now=now,
    )
    return edition


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Deterministyczny generator dwutorowego wydania Sedno z polskich kanałów RSS."
    )
    parser.add_argument("--sources", type=Path, default=SOURCES_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument(
        "--state",
        type=Path,
        default=None,
        help="Ścieżka do pliku stanu między wydaniami (np. state.json).",
    )
    parser.add_argument(
        "--archive-dir",
        type=Path,
        default=None,
        help="Katalog archiwum wydań (editions/YYYY-MM-DD.json).",
    )
    parser.add_argument(
        "--archive-retention",
        type=int,
        default=ARCHIVE_RETENTION_DAYS,
        help=f"Liczba przechowywanych wydań w archiwum (domyślnie {ARCHIVE_RETENTION_DAYS}).",
    )
    parser.add_argument("--threshold", type=float, default=SIMILARITY_THRESHOLD)
    parser.add_argument("--max-cards", type=int, default=NEWS_MAX_CARDS)
    parser.add_argument("--min-per-category", type=int, default=MIN_CARDS_PER_CATEGORY)
    parser.add_argument("--max-per-category", type=int, default=MAX_CARDS_PER_CATEGORY)
    parser.add_argument("--max-analyses", type=int, default=MAX_ANALYSES)
    parser.add_argument("--lookback-hours", type=int, default=LOOKBACK_HOURS)
    parser.add_argument(
        "--repeat-penalty",
        type=float,
        default=REPEAT_PENALTY_FACTOR,
        help=f"Mnożnik wagi dla powtórzonych klastrów z state.json (domyślnie {REPEAT_PENALTY_FACTOR}).",
    )
    parser.add_argument(
        "--ci",
        action="store_true",
        help="Tryb CI (pomija źródła z ci_enabled=false).",
    )
    parser.add_argument(
        "--fail-on-warning",
        action="store_true",
        help="Zwraca kod wyjścia 2, gdy wystąpi ostrzeżenie zdrowia wydania.",
    )
    parser.add_argument(
        "--check-feeds",
        action="store_true",
        help="Testuje dostępność wszystkich kanałów RSS w sources.yaml bez zapisu latest.json.",
    )
    return parser.parse_args()


def _write_step_summary(stats: BuildStats, threshold: float) -> None:
    summary_path = os.getenv("GITHUB_STEP_SUMMARY", "").strip()
    if not summary_path:
        return
    cats = ", ".join(f"{cat}: **{cnt}**" for cat, cnt in stats.cards_by_category.items())
    err_parts = ", ".join(
        f"{k}={v}" for k, v in stats.failed_by_type.items() if v > 0
    ) or "brak"
    lines = [
        "### Sedno — podsumowanie wydania",
        f"- Źródła RSS: OK `{stats.ok_feeds}` / wyłączone `{stats.disabled_feeds}` / błędy `{stats.failed_feeds}` (`{err_parts}`)",
        f"- Dostępność Tier 1: `{stats.tier1_ok}/{stats.tier1_total}`",
        f"- Artykuły: pobrane `{stats.fetched_articles}`, okno `{stats.lookback_hours}h` (starsze `{stats.filtered_stale}`), szum `{stats.filtered_noise}`",
        f"- Klastry (`char_wb` `{threshold:.2f}`): `{stats.total_clusters}` (wieloźródłowe: `{stats.multi_source_clusters}`)",
        f"- Tor 1 (news): `{stats.selected_cards}` ({cats}), powtórek ze stanu: `{stats.repeated_cards}`",
        f"- Tor 2 (analysis): `{stats.selected_analyses}`",
    ]
    if stats.warnings:
        lines.append("- **Ostrzeżenia:**")
        lines.extend(f"  - {w}" for w in stats.warnings)
    with open(summary_path, "a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def _print_summary(stats: BuildStats, threshold: float, output_path: Path) -> None:
    cats = ", ".join(f"{cat}: {cnt}" for cat, cnt in stats.cards_by_category.items())
    noise_breakdown = ", ".join(
        f"{reason}={cnt}" for reason, cnt in stats.noise_by_reason.items()
    )
    err_breakdown = ", ".join(
        f"{err}={cnt}" for err, cnt in stats.failed_by_type.items() if cnt > 0
    ) or "brak"
    print("\n=== Podsumowanie generowania wydania Sedno (100% deterministyczne) ===")
    print(
        f"Źródła RSS:                   OK={stats.ok_feeds} | wyłączone={stats.disabled_feeds} | błędy={stats.failed_feeds} (razem {stats.total_feeds})"
    )
    print(
        f"Dostępność Tier 1:            {stats.tier1_ok} / {stats.tier1_total}"
    )
    print(f"Błędy wg typu:                {err_breakdown}")
    print(
        f"Okno świeżości:               {stats.lookback_hours}h (odrzucone starsze={stats.filtered_stale})"
    )
    print(f"Pobrane artykuły:             {stats.fetched_articles}")
    print(f"Odrzucone filtrem szumu:      {stats.filtered_noise} [{noise_breakdown}]")
    print(
        f"Podział torów:                news={stats.news_articles} | analysis={stats.analysis_articles}"
    )
    print(f"Próg podobieństwa (char_wb):  {threshold:.2f}")
    print(
        f"Powstałe klastry (wieloźr.):  {stats.total_clusters} ({stats.multi_source_clusters})"
    )
    print(
        f"Tor 1 — karty wydarzeń:       {stats.selected_cards} [{cats}] (powtórek={stats.repeated_cards})"
    )
    print(f"Tor 2 — analizy i raporty:    {stats.selected_analyses}")
    print(f"Zapisano do:                  {output_path}")
    if stats.warnings:
        print("OSTRZEŻENIA ZDROWIA WYDANIA:")
        for warning in stats.warnings:
            print(f"  ! {warning}")
            if os.getenv("GITHUB_ACTIONS", "").lower() == "true":
                print(f"::warning::{warning}")


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
    )
    args = parse_args()
    ci_mode = args.ci or os.getenv("CI", "").lower() == "true"

    sources = load_sources(args.sources)
    logger.info("Załadowano %d kanałów RSS z %s (ci_mode=%s)", len(sources), args.sources, ci_mode)

    if args.check_feeds:
        raise SystemExit(check_feeds(sources, ci_mode=ci_mode))

    prev_state = load_state(args.state) if args.state else None
    if prev_state:
        logger.info(
            "Wczytano stan z %s (%d hashy klastrów, %d analiz)",
            prev_state.edition_date,
            len(prev_state.cluster_hashes),
            len(prev_state.analysis_urls),
        )

    report = fetch_all_articles_with_report(
        sources, lookback_hours=args.lookback_hours, ci_mode=ci_mode
    )
    if not report.articles:
        raise RuntimeError(
            "Nie pobrano żadnych artykułów z RSS — przerywam, aby nie nadpisać wydania pustym plikiem."
        )

    edition, stats, chosen_clusters = build_edition_with_stats(
        articles=report.articles,
        threshold=args.threshold,
        max_cards=args.max_cards,
        min_per_category=args.min_per_category,
        max_per_category=args.max_per_category,
        max_analyses=args.max_analyses,
        lookback_hours=args.lookback_hours,
        prev_state=prev_state,
        repeat_penalty=args.repeat_penalty,
        total_feeds=report.total_feeds,
        ok_feeds=report.ok_feeds,
        disabled_feeds=len(report.disabled_feeds),
        failed_feeds=len(report.failed_feeds),
        tier1_total=report.tier1_total,
        tier1_ok=report.tier1_ok,
        failed_by_type=report.failed_by_type,
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(edition.model_dump_json(indent=2), encoding="utf-8")

    if args.state:
        save_state(args.state, edition, chosen_clusters)
        logger.info("Zapisano stan wydania do %s", args.state)

    if args.archive_dir:
        archive_path, removed = write_archive_with_retention(
            edition, args.archive_dir, retention=args.archive_retention
        )
        logger.info(
            "Zapisano archiwum %s (usunięto przestarzałych=%d)", archive_path, len(removed)
        )

    _print_summary(stats, threshold=args.threshold, output_path=args.output)
    _write_step_summary(stats, threshold=args.threshold)

    if stats.selected_cards == 0:
        raise SystemExit(2)
    if args.fail_on_warning and stats.warnings:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
