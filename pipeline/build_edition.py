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
    CARD_NEAR_DUPLICATE_THRESHOLD,
    CATEGORIES_ORDER,
    CONCRETE_ACTION_PATTERNS,
    DEFAULT_OUTPUT_PATH,
    HTTP_HEADERS,
    HTTP_MAX_REDIRECTS,
    HTTP_TIMEOUT_SECONDS,
    LOOKBACK_HOURS,
    MAX_CARDS_PER_CATEGORY,
    MAX_SINGLE_SOURCE_TIER,
    MIN_CARDS_PER_CATEGORY,
    MIN_EXTRA_CARD_SCORE,
    NEGATIVE_LEAD_PATTERNS,
    NEGATIVE_TITLE_PATTERNS,
    NEGATIVE_URL_SEGMENTS,
    NEWS_MAX_CARDS,
    NEXT_EDITION_HOUR,
    POLISH_STOPWORDS,
    PROFILE_PRIORITY,
    QUALITY_MIN_CARDS,
    REPEAT_PENALTY_FACTOR,
    SIMILARITY_THRESHOLD,
    SOURCES_PATH,
    STATE_HISTORY_DAYS,
    STATE_REPEAT_SIMILARITY_THRESHOLD,
    SYSTEMIC_EVENT_PATTERNS,
    TIER1_MIN_AVAILABILITY,
    TIMEZONE,
    TRAGEDY_BLOTTER_PATTERNS,
    TRAGEDY_BLOTTER_PENALTY_FACTOR,
    VERBAL_DISPUTE_PATTERNS,
    VERBAL_DISPUTE_PENALTY_FACTOR,
)
from models import (
    ArticleCluster,
    Category,
    DayStateEntry,
    Edition,
    EditionState,
    RawArticle,
    RegisteredSource,
    SourceConfig,
    SourceItem,
    canonicalize_url,
)
from summarizer import DeterministicSummarizer, truncate_sentences

logger = logging.getLogger(__name__)

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_HTML_HEADING_RE = re.compile(r"<h[1-6]\b[^>]*>.*?</h[1-6]>", flags=re.IGNORECASE | re.DOTALL)
_HTML_BLOCK_BREAK_RE = re.compile(
    r"</(?:p|div|li|blockquote|section|article|tr)\s*>|<br\s*/?>",
    flags=re.IGNORECASE,
)
_WHITESPACE_RE = re.compile(r"\s+")
_WORD_TOKEN_RE = re.compile(r"(?u)\b[a-zA-ZąćęłńóśźżĄĆĘŁŃÓŚŹŻ0-9]{2,}\b")
_STOPWORDS_SET = frozenset(POLISH_STOPWORDS)
_GENERIC_TIME_FILLERS = frozenset(
    {
        "stycznia",
        "lutego",
        "marca",
        "kwietnia",
        "maja",
        "czerwca",
        "lipca",
        "sierpnia",
        "września",
        "października",
        "listopada",
        "grudnia",
        "poniedziałek",
        "wtorek",
        "środę",
        "środa",
        "czwartek",
        "piątek",
        "sobotę",
        "sobota",
        "niedzielę",
        "niedziela",
        "wczoraj",
        "jutro",
        "roku",
        "2025",
        "2026",
        "2027",
        "2028",
    }
)
_TECH_CATEGORY_RE = re.compile(
    r"\b(?:"
    r"cyberatak\w*|cyberbezpieczeństw\w*|haker\w*|wyciek\w*\s+danych|"
    r"ransomware|malware|phishing\w*|podatnoś\w*\s+w\s+system\w*|"
    r"sztuczn\w*\s+inteligencj\w*|model\w*\s+(?:ai|gemini|gpt|claude|llm)|"
    r"chmur\w*\s+(?:google|microsoft|aws)|openai|anthropic|"
    r"półprzewodnik\w*|satelit\w*|nasa|"
    r"teleskop\w*|egzoplanet\w*|szczepionk\w*|badani\w*\s+kliniczn\w*|"
    r"fuzj\w*\s+jądrow\w*|komputer\w*\s+kwantow\w*"
    r")\b",
    flags=re.IGNORECASE,
)
_CANONICAL_SYNONYMS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bzawieszeni\w*\s+broni\b", re.IGNORECASE), "rozejm"),
    (re.compile(r"\bolej\w*\s+napędow\w*\b", re.IGNORECASE), "diesel"),
    (re.compile(r"\bsztuczn\w*\s+inteligencj\w*\b", re.IGNORECASE), "ai_tech"),
    (re.compile(r"\bai\b", re.IGNORECASE), "ai_tech"),
    (re.compile(r"\bwyciek\w*\s+danych\b", re.IGNORECASE), "naruszenie_danych"),
    (re.compile(r"\bkradzie[żz]\w*\s+danych\b", re.IGNORECASE), "naruszenie_danych"),
    (re.compile(r"\b(?:stopy?\s+procentow\w*|stop\w*\s+referencyjn\w*)\b", re.IGNORECASE), "stopy_nbp"),
    (
        re.compile(
            r"\b(?:zdymisjonowan\w*|złożył\s+rezygnacj\w*|stracił\s+stanowisk\w*|przyjął\s+dymisj\w*)\b",
            re.IGNORECASE,
        ),
        "dymisja",
    ),
)
_WORLD_CATEGORY_RE = re.compile(
    r"\b(?:"
    r"waszyngton\w*|amerykańsk\w*|usa|biały\s+dom|trump\w*|"
    r"kub[aęy]|hawan\w*|chin\w*|pekin\w*|rosj\w*|moskw\w*|"
    r"ukrain\w*|kij[oó]w\w*|izrael\w*|iran\w*|gaz[aęy]|"
    r"bliski\w*\s+wsch[oó]d|tajwan\w*|korea\s+północn\w*|"
    r"wenezuel\w*|nato|kreml\w*|"
    r"ue|unii\s+europejskiej|bruksel\w*|niemc\w*|niemieck\w*|"
    r"francj\w*|paryż\w*|londyn\w*|wielk\w*\s+brytani\w*|onz"
    r")\b",
    flags=re.IGNORECASE,
)
_POLAND_ANCHOR_RE = re.compile(
    r"\b(?:"
    r"pols[ck]\w*|warszaw\w*|sejm\w*|senat\w*|rząd\w*\s+tuska|tusk\w*|"
    r"nawrock\w*|trzaskowsk\w*|kaczyńsk\w*|pis|konfederacj\w*|"
    r"msz|mon|nbp|uokik|tk|trybunał\w*|"
    r"kprm|posiedzeni\w*\s+rządu|rzecznik\w*\s+rządu|premier\w*|"
    r"sikorsk\w*|kosiniak\w*|mentzen\w*|bbn|mswia|cbśp|abw|skw"
    r")\b",
    flags=re.IGNORECASE,
)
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
_CLICKBAIT_SUFFIX_RE = re.compile(r"\s*\[[^\]]{2,28}\]\s*$")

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
_VERBAL_DISPUTE_RES = tuple(
    re.compile(pattern, flags=re.IGNORECASE) for pattern in VERBAL_DISPUTE_PATTERNS
)
_CONCRETE_ACTION_RES = tuple(
    re.compile(pattern, flags=re.IGNORECASE) for pattern in CONCRETE_ACTION_PATTERNS
)
_TRAGEDY_BLOTTER_RES = tuple(
    re.compile(pattern, flags=re.IGNORECASE) for pattern in TRAGEDY_BLOTTER_PATTERNS
)
_SYSTEMIC_EVENT_RES = tuple(
    re.compile(pattern, flags=re.IGNORECASE) for pattern in SYSTEMIC_EVENT_PATTERNS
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
    total_clusters: int
    multi_source_clusters: int
    repeated_cards: int
    selected_cards: int
    cards_by_category: dict[str, int]
    warnings: list[str] = field(default_factory=list)


def _unescape_plain(text: str) -> str:
    if not text:
        return ""
    value = html.unescape(text)
    value = html.unescape(value)
    value = value.replace("\xa0", " ")
    value = re.sub(r"[\u200b\u200c\u200d\ufeff\u00ad]", "", value)
    return _WHITESPACE_RE.sub(" ", value).strip()


def clean_text(text: str, is_title: bool = False) -> str:
    """Usuwa HTML, osadzone śródtytuły (w leadach), encje, clickbait i nadmiarowe spacje."""
    if not text:
        return ""

    value = html.unescape(text)
    if not is_title:
        without_headings = _HTML_HEADING_RE.sub("\n", value)
        if _WHITESPACE_RE.sub(" ", _HTML_TAG_RE.sub(" ", without_headings)).strip():
            value = without_headings
        value = _HTML_BLOCK_BREAK_RE.sub("\n", value)
        value = _HTML_TAG_RE.sub(" ", value)
        value = html.unescape(value)
        value = value.replace("\xa0", " ")
        raw_blocks = [
            _WHITESPACE_RE.sub(" ", part).strip() for part in value.split("\n")
        ]
        blocks = [part for part in raw_blocks if part]
        if len(blocks) > 1:
            normalized_blocks: list[str] = []
            for idx, block in enumerate(blocks):
                if idx < len(blocks) - 1 and block[-1] not in ".!?…:;—-":
                    block = f"{block}."
                normalized_blocks.append(block)
            value = " ".join(normalized_blocks)
        else:
            value = blocks[0] if blocks else ""
    else:
        value = _HTML_TAG_RE.sub(" ", value)
        value = html.unescape(value)
        value = value.replace("\xa0", " ")
        value = _WHITESPACE_RE.sub(" ", value).strip()

    value = _CLICKBAIT_PREFIX_RE.sub("", value).strip()
    if not is_title:
        value = _RSS_TRAILER_RE.sub("", value).strip()

    value = re.sub(r"[\u200b\u200c\u200d\ufeff\u00ad]", "", value)
    value = _MULTI_BANG_RE.sub("", value)
    value = _MULTI_Q_RE.sub("?", value)
    value = _MULTI_MIX_RE.sub("?", value)

    if is_title:
        value = _CLICKBAIT_SUFFIX_RE.sub("", value).strip()
        value = value.rstrip("!").strip()
        value = value.rstrip(" -–—|").strip()

    return _WHITESPACE_RE.sub(" ", value).strip()


def classify_noise_reason(article: RawArticle) -> Optional[str]:
    """Zwraca powód odrzucenia ('empty_title', 'url_pattern', 'keyword') lub None."""
    if not article.cleaned_title.strip():
        return "empty_title"

    url_path = urlparse(article.url).path.lower()
    if url_path and any(seg in url_path for seg in _NEGATIVE_URL_SEGMENTS_LOWER):
        return "url_pattern"

    for text in (article.cleaned_title, article.original_title):
        if any(regex.search(text) for regex in _NEGATIVE_TITLE_RES):
            return "keyword"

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


def _cluster_fingerprint(cluster: ArticleCluster) -> str:
    """Zwięzły tekstowy odcisk klastra do wykrywania duplikatów między kartami i dniami."""
    rep = DeterministicSummarizer().select_representative(cluster)
    lead_first = truncate_sentences(rep.cleaned_lead, max_sentences=1, max_chars=180)
    return f"{rep.cleaned_title} {lead_first}".strip()


def save_state(
    path: Path,
    edition: Edition,
    selected_clusters: list[ArticleCluster],
    now: Optional[datetime] = None,
    prev_state: Optional[EditionState] = None,
    history_days: int = STATE_HISTORY_DAYS,
) -> EditionState:
    """Zapisuje lekki plik `state.json` z kroczącym oknem `history_days` dni."""
    tz = ZoneInfo(TIMEZONE)
    current_local = (now or datetime.now(tz)).astimezone(tz)

    today_hashes = sorted({compute_cluster_hash(c) for c in selected_clusters})
    today_urls = sorted(
        {
            canonicalize_url(article.url)
            for cluster in selected_clusters
            for article in cluster.articles
            if article.url
        }
    )
    today_fingerprints = [
        _cluster_fingerprint(cluster) for cluster in selected_clusters
    ]

    today_entry = DayStateEntry(
        edition_date=edition.edition_date,
        cluster_hashes=today_hashes,
        canonical_urls=today_urls,
        card_fingerprints=today_fingerprints,
    )

    prev_entries: list[DayStateEntry] = []
    if prev_state is not None:
        if prev_state.history:
            prev_entries = list(prev_state.history)
        elif (
            prev_state.cluster_hashes
            or prev_state.canonical_urls
            or prev_state.card_fingerprints
        ):
            prev_entries = [
                DayStateEntry(
                    edition_date=prev_state.edition_date,
                    cluster_hashes=list(prev_state.cluster_hashes),
                    canonical_urls=list(prev_state.canonical_urls),
                    card_fingerprints=list(prev_state.card_fingerprints),
                )
            ]

    merged_by_date: dict[str, DayStateEntry] = {
        entry.edition_date: entry for entry in prev_entries
    }
    merged_by_date[today_entry.edition_date] = today_entry
    keep_limit = max(1, history_days)
    kept_history = sorted(
        merged_by_date.values(),
        key=lambda e: e.edition_date,
        reverse=True,
    )[:keep_limit]

    all_hashes = sorted(
        {h for entry in kept_history for h in entry.cluster_hashes}
    )
    all_urls = sorted(
        {u for entry in kept_history for u in entry.canonical_urls}
    )
    all_fingerprints: list[str] = []
    seen_fps: set[str] = set()
    for entry in kept_history:
        for fp in entry.card_fingerprints:
            if fp and fp not in seen_fps:
                seen_fps.add(fp)
                all_fingerprints.append(fp)

    state = EditionState(
        updated_at=current_local.isoformat(timespec="seconds"),
        edition_date=edition.edition_date,
        cluster_hashes=all_hashes,
        canonical_urls=all_urls,
        card_fingerprints=all_fingerprints,
        history=kept_history,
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
                tier=source.tier,
                publisher_group=source.publisher_group,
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
                items = fetch_feed_articles(
                    source, cutoff_utc, client, now_utc=now_utc
                )
                ok_feeds += 1
                if source.tier == 1:
                    tier1_ok += 1
                logger.info(
                    "Źródło %-26s [T%d] -> %d artykułów",
                    source.name,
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
                            "Źródło %-26s [FALLBACK T%d] -> %d artykułów",
                            source.name,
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
                    "SKIP [%-10s | T%d] %-26s (%s) %s",
                    source.category,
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
                    "OK   [%-10s | T%d] %-26s (%3d wpisów) %s",
                    source.category,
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
                        error_type=err_type,
                        detail=detail,
                    )
                )
                logger.warning(
                    "FAIL [%-10s | T%d] %-26s (%s: %s) %s",
                    source.category,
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


def refine_category(default_category: Category, title: str, lead: str) -> Category:
    """Deterministyczna korekta kategorii tematycznej dla ewidentnych przypadków Tech i Świat."""
    title_clean = title.strip()
    lead_clean = lead.strip()

    if _TECH_CATEGORY_RE.search(title_clean):
        return "Tech"
    combined_tech_hits = len(_TECH_CATEGORY_RE.findall(f"{title_clean} {lead_clean}"))
    if combined_tech_hits >= 2:
        return "Tech"

    if (
        default_category == "Polska"
        and _WORLD_CATEGORY_RE.search(title_clean)
        and not _POLAND_ANCHOR_RE.search(title_clean)
    ):
        return "Świat"

    return default_category


def _resolve_cluster_category(articles: list[RawArticle]) -> Category:
    counts = Counter(article.category for article in articles)
    max_count = max(counts.values())
    tied = [cat for cat, cnt in counts.items() if cnt == max_count]
    if len(tied) == 1:
        base_category = tied[0]
    else:
        best_article = min(
            (a for a in articles if a.category in tied),
            key=lambda a: (a.tier, PROFILE_PRIORITY.get(a.profile, 99)),
        )
        base_category = best_article.category

    rep = DeterministicSummarizer().select_representative(
        ArticleCluster(cluster_id="tmp-cat", category=base_category, articles=articles)
    )
    return refine_category(base_category, rep.cleaned_title, rep.cleaned_lead)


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


def _canonicalize_synonyms(text: str) -> str:
    """Normalizuje najczęstsze polskie synonimy wyłącznie na potrzeby klastrowania TF-IDF."""
    normalized = text
    for pattern, replacement in _CANONICAL_SYNONYMS:
        normalized = pattern.sub(replacement, normalized)
    return normalized


def _prepare_clustering_text(title: str, lead: str) -> str:
    """Usuwa polskie stopwords i generyczne wypełniacze datowe na potrzeby TF-IDF."""
    raw = _canonicalize_synonyms(f"{title} {title} {lead}")
    tokens = _WORD_TOKEN_RE.findall(raw.lower())
    filtered = [
        tok
        for tok in tokens
        if tok not in _STOPWORDS_SET and tok not in _GENERIC_TIME_FILLERS
    ]
    return " ".join(filtered) if filtered else raw.lower()


def _prepare_word_stem_text(title: str, lead: str) -> str:
    """Tworzy tekst pseudostemów (6 zn.) z podwójną wagą nazw własnych z tytułu."""
    stems: list[str] = []
    title_tokens = _WORD_TOKEN_RE.findall(_canonicalize_synonyms(title))
    for tok in title_tokens:
        low = tok.lower()
        if len(low) < 3 or low in _STOPWORDS_SET or low in _GENERIC_TIME_FILLERS:
            continue
        stem = low if "_" in low else low[:6]
        stems.append(stem)
        stems.append(stem)
        # Podwójna waga dla nazw własnych (np. Lidl, Biedronka, Gemini, Bartoszewski).
        if tok[0].isupper() and not tok.isupper() and "_" not in low:
            stems.append(stem)

    for tok in _WORD_TOKEN_RE.findall(_canonicalize_synonyms(lead)):
        low = tok.lower()
        if len(low) < 3 or low in _STOPWORDS_SET or low in _GENERIC_TIME_FILLERS:
            continue
        stems.append(low if "_" in low else low[:6])

    return " ".join(stems)


def _pairwise_char_similarity(
    query_texts: list[str], ref_texts: list[str]
) -> np.ndarray:
    """Oblicza macierz podobieństwa kosinusowego (char_wb + pseudostemy) po usunięciu stopwords."""
    if not query_texts or not ref_texts:
        return np.zeros((len(query_texts), len(ref_texts)), dtype=float)

    q_clean = [_prepare_clustering_text(t, "") for t in query_texts]
    r_clean = [_prepare_clustering_text(t, "") for t in ref_texts]
    all_clean = q_clean + r_clean

    char_vec = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(3, 5),
        min_df=1,
        max_df=1.0,
        sublinear_tf=True,
    )
    char_matrix = char_vec.fit_transform(all_clean)
    n_q = len(q_clean)
    sim_char = cosine_similarity(char_matrix[:n_q], char_matrix[n_q:])

    q_stem = [_prepare_word_stem_text(t, "") for t in query_texts]
    r_stem = [_prepare_word_stem_text(t, "") for t in ref_texts]
    all_stem = q_stem + r_stem
    if all(not s for s in all_stem):
        return sim_char

    try:
        word_vec = TfidfVectorizer(
            analyzer="word",
            token_pattern=r"(?u)\b\w{3,}\b",
            min_df=1,
            max_df=1.0,
            sublinear_tf=True,
        )
        word_matrix = word_vec.fit_transform(all_stem)
        sim_word = cosine_similarity(word_matrix[:n_q], word_matrix[n_q:])
        return 0.65 * sim_char + 0.35 * sim_word
    except ValueError:
        return sim_char


def cluster_articles(
    articles: list[RawArticle], threshold: float = SIMILARITY_THRESHOLD
) -> list[ArticleCluster]:
    """Grupuje artykuły tematycznie łącząc n-gramy char_wb (0.65) i pseudostemy wyrazów (0.35)."""
    if not articles:
        return []

    if len(articles) == 1:
        single = articles[0]
        return [
            ArticleCluster(
                cluster_id=f"c-1-{_slugify(single.cleaned_title, 'wydarzenie')}",
                category=refine_category(
                    single.category, single.cleaned_title, single.cleaned_lead
                ),
                articles=[single],
            )
        ]

    char_corpus = [
        _prepare_clustering_text(a.cleaned_title, a.cleaned_lead) for a in articles
    ]
    word_corpus = [
        _prepare_word_stem_text(a.cleaned_title, a.cleaned_lead) for a in articles
    ]

    effective_max_df = 0.85 if len(articles) >= 10 else 1.0
    char_vectorizer = TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=(3, 5),
        min_df=1,
        max_df=effective_max_df,
        sublinear_tf=True,
    )
    char_matrix = char_vectorizer.fit_transform(char_corpus)
    sim_char = cosine_similarity(char_matrix)

    similarity = sim_char
    if any(word_corpus):
        try:
            word_vectorizer = TfidfVectorizer(
                analyzer="word",
                token_pattern=r"(?u)\b\w{3,}\b",
                min_df=1,
                max_df=effective_max_df,
                sublinear_tf=True,
            )
            word_matrix = word_vectorizer.fit_transform(word_corpus)
            sim_word = cosine_similarity(word_matrix)
            similarity = 0.65 * sim_char + 0.35 * sim_word
        except ValueError:
            similarity = sim_char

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


def _resolve_source_site_url(source: SourceConfig) -> str:
    """Wyznacza główny adres WWW źródła dla rejestru w latest.json."""
    if source.site_url:
        return source.site_url
    parsed = urlparse(source.rss_url.strip())
    host = (parsed.hostname or "").lower().strip(".")
    if host.startswith("rss."):
        host = host[4:]
    scheme = parsed.scheme if parsed.scheme in ("http", "https") else "https"
    return f"{scheme}://{host}" if host else source.rss_url


def build_sources_registry(sources: list[SourceConfig]) -> list[RegisteredSource]:
    """Buduje posortowany rejestr aktywnych źródeł (źródło prawdy dla UI)."""
    category_rank = {cat: idx for idx, cat in enumerate(CATEGORIES_ORDER)}
    active = [src for src in sources if src.enabled]
    ordered = sorted(
        active,
        key=lambda src: (
            category_rank.get(src.category, 99),
            src.name.lower(),
        ),
    )
    return [
        RegisteredSource(
            name=src.name,
            category=src.category,
            profile=src.profile,
            tier=src.tier,
            publisher_group=src.publisher_group,
            url=_resolve_source_site_url(src),
        )
        for src in ordered
    ]


def _compute_repeated_cluster_ids(
    clusters: list[ArticleCluster],
    prev_state: Optional[EditionState],
    repeat_similarity_threshold: float = STATE_REPEAT_SIMILARITY_THRESHOLD,
) -> set[int]:
    """Wykrywa klastry powtórzone względem state.json po hashu, URL lub podobieństwie fingerprintu."""
    if not prev_state or not clusters:
        return set()

    prev_hashes = set(prev_state.cluster_hashes)
    prev_urls = set(prev_state.canonical_urls)
    prev_fps = [fp for fp in prev_state.card_fingerprints if fp.strip()]

    repeated_ids: set[int] = set()
    to_check: list[ArticleCluster] = []
    for cluster in clusters:
        if _is_repeated_cluster(cluster, prev_hashes, prev_urls):
            repeated_ids.add(id(cluster))
        elif prev_fps:
            to_check.append(cluster)

    if to_check and prev_fps:
        query_fps = [_cluster_fingerprint(c) for c in to_check]
        sim_matrix = _pairwise_char_similarity(query_fps, prev_fps)
        for row_idx, cluster in enumerate(to_check):
            if float(np.max(sim_matrix[row_idx])) >= repeat_similarity_threshold:
                repeated_ids.add(id(cluster))

    return repeated_ids


def is_verbal_dispute_cluster(cluster: ArticleCluster) -> bool:
    """Wykrywa klastry będące czystą wymianą słów bez twardej decyzji lub działania."""
    articles = cluster.articles
    n = len(articles)
    if n == 0:
        return False

    concrete_hits = sum(
        1
        for a in articles
        if any(
            r.search(t)
            for t in (a.cleaned_title, a.original_title)
            for r in _CONCRETE_ACTION_RES
        )
    )
    if (n >= 3 and concrete_hits >= 2) or (n < 3 and concrete_hits >= 0.4 * n):
        return False

    if n == 1:
        a = articles[0]
        return any(
            r.search(t)
            for t in (a.cleaned_title, a.original_title)
            for r in _VERBAL_DISPUTE_RES
        )

    verbal_hits = sum(
        1
        for a in articles
        if any(
            r.search(t)
            for t in (a.cleaned_title, a.original_title, a.cleaned_lead[:160])
            for r in _VERBAL_DISPUTE_RES
        )
    )
    return verbal_hits >= 2 and verbal_hits >= 0.4 * n


def is_tragedy_blotter_cluster(cluster: ArticleCluster) -> bool:
    """Wykrywa klastry będące kroniką wypadków/lokalnych tragedii bez wagi systemowej."""
    articles = cluster.articles
    n = len(articles)
    if n == 0:
        return False

    systemic_hits = sum(
        1
        for a in articles
        if any(
            r.search(t)
            for t in (a.cleaned_title, a.original_title)
            for r in _SYSTEMIC_EVENT_RES
        )
    )
    if (n >= 3 and (systemic_hits >= 2 or systemic_hits >= 0.4 * n)) or (
        n < 3 and systemic_hits >= 1
    ):
        return False

    if n == 1:
        a = articles[0]
        return any(
            r.search(t)
            for t in (a.cleaned_title, a.original_title)
            for r in _TRAGEDY_BLOTTER_RES
        )

    blotter_hits = sum(
        1
        for a in articles
        if any(
            r.search(t)
            for t in (a.cleaned_title, a.original_title, a.cleaned_lead[:160])
            for r in _TRAGEDY_BLOTTER_RES
        )
    )
    return blotter_hits >= 2 and blotter_hits >= 0.4 * n


def freshness_multiplier(
    newest_published_at: datetime, now_utc: Optional[datetime]
) -> float:
    """Łagodny mnożnik świeżości dla wydania porannego (None -> 1.0)."""
    if now_utc is None:
        return 1.0
    pub = newest_published_at
    if pub.tzinfo is None:
        pub = pub.replace(tzinfo=timezone.utc)
    else:
        pub = pub.astimezone(timezone.utc)
    ref = now_utc
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    else:
        ref = ref.astimezone(timezone.utc)

    age_hours = max(0.0, (ref - pub).total_seconds() / 3600.0)
    if age_hours <= 18.0:
        return 1.0
    if age_hours <= 24.0:
        return 0.92
    return 0.80


def _effective_cluster_score(
    cluster: ArticleCluster,
    repeated_ids: set[int],
    repeat_penalty: float,
    verbal_dispute_ids: Optional[set[int]] = None,
    verbal_dispute_penalty: float = VERBAL_DISPUTE_PENALTY_FACTOR,
    tragedy_blotter_ids: Optional[set[int]] = None,
    tragedy_blotter_penalty: float = TRAGEDY_BLOTTER_PENALTY_FACTOR,
    now_utc: Optional[datetime] = None,
) -> float:
    score = cluster.weighted_score * freshness_multiplier(
        cluster.newest_published_at, now_utc
    )
    if id(cluster) in repeated_ids:
        score *= repeat_penalty
    if verbal_dispute_ids and id(cluster) in verbal_dispute_ids:
        score *= verbal_dispute_penalty
    if tragedy_blotter_ids and id(cluster) in tragedy_blotter_ids:
        score *= tragedy_blotter_penalty
    return score


def _cluster_sort_key(
    cluster: ArticleCluster,
    repeated_ids: set[int],
    repeat_penalty: float,
    verbal_dispute_ids: Optional[set[int]] = None,
    verbal_dispute_penalty: float = VERBAL_DISPUTE_PENALTY_FACTOR,
    tragedy_blotter_ids: Optional[set[int]] = None,
    tragedy_blotter_penalty: float = TRAGEDY_BLOTTER_PENALTY_FACTOR,
    now_utc: Optional[datetime] = None,
) -> tuple[float, float, int]:
    """Klucz sortowania: efektywna waga wydawców po karach i świeżości, potem czas publikacji."""
    score = _effective_cluster_score(
        cluster,
        repeated_ids=repeated_ids,
        repeat_penalty=repeat_penalty,
        verbal_dispute_ids=verbal_dispute_ids,
        verbal_dispute_penalty=verbal_dispute_penalty,
        tragedy_blotter_ids=tragedy_blotter_ids,
        tragedy_blotter_penalty=tragedy_blotter_penalty,
        now_utc=now_utc,
    )
    return (
        -score,
        -cluster.newest_published_at.timestamp(),
        -cluster.unique_publisher_count,
    )


def select_news_clusters(
    clusters: list[ArticleCluster],
    max_cards: int = NEWS_MAX_CARDS,
    min_per_category: int = MIN_CARDS_PER_CATEGORY,
    max_per_category: int = MAX_CARDS_PER_CATEGORY,
    max_single_source_tier: int = MAX_SINGLE_SOURCE_TIER,
    prev_state: Optional[EditionState] = None,
    repeat_penalty: float = REPEAT_PENALTY_FACTOR,
    verbal_dispute_penalty: float = VERBAL_DISPUTE_PENALTY_FACTOR,
    tragedy_blotter_penalty: float = TRAGEDY_BLOTTER_PENALTY_FACTOR,
    near_duplicate_threshold: float = CARD_NEAR_DUPLICATE_THRESHOLD,
    min_cards: int = QUALITY_MIN_CARDS,
    min_extra_score: float = MIN_EXTRA_CARD_SCORE,
    now_utc: Optional[datetime] = None,
) -> list[ArticleCluster]:
    """Wybiera do `max_cards` kart z gwarancją `min_per_category`, limitem `max_per_category`,
    progiem jakości dla kart powyżej `min_cards`, miękką karą za powtórki/spory/kronikę
    oraz blokadą near-duplikatów."""
    repeated_ids = _compute_repeated_cluster_ids(clusters, prev_state)
    verbal_dispute_ids = {
        id(c) for c in clusters if is_verbal_dispute_cluster(c)
    }
    tragedy_blotter_ids = {
        id(c) for c in clusters if is_tragedy_blotter_cluster(c)
    }
    fingerprints = {id(c): _cluster_fingerprint(c) for c in clusters}

    def _effective_score(cluster: ArticleCluster) -> float:
        return _effective_cluster_score(
            cluster,
            repeated_ids=repeated_ids,
            repeat_penalty=repeat_penalty,
            verbal_dispute_ids=verbal_dispute_ids,
            verbal_dispute_penalty=verbal_dispute_penalty,
            tragedy_blotter_ids=tragedy_blotter_ids,
            tragedy_blotter_penalty=tragedy_blotter_penalty,
            now_utc=now_utc,
        )

    def _sort_key(cluster: ArticleCluster) -> tuple[float, float, int]:
        return _cluster_sort_key(
            cluster,
            repeated_ids,
            repeat_penalty,
            verbal_dispute_ids=verbal_dispute_ids,
            verbal_dispute_penalty=verbal_dispute_penalty,
            tragedy_blotter_ids=tragedy_blotter_ids,
            tragedy_blotter_penalty=tragedy_blotter_penalty,
            now_utc=now_utc,
        )

    selected: list[ArticleCluster] = []
    selected_ids: set[int] = set()
    cat_counts: Counter[Category] = Counter()

    def _is_near_duplicate(candidate: ArticleCluster) -> bool:
        same_cat = [c for c in selected if c.category == candidate.category]
        if not same_cat:
            return False
        sim = _pairwise_char_similarity(
            [fingerprints[id(candidate)]],
            [fingerprints[id(c)] for c in same_cat],
        )
        return float(np.max(sim[0])) >= near_duplicate_threshold

    def _try_add(cluster: ArticleCluster) -> bool:
        if id(cluster) in selected_ids or _is_near_duplicate(cluster):
            return False
        selected.append(cluster)
        selected_ids.add(id(cluster))
        cat_counts[cluster.category] += 1
        return True

    # Przebieg 1: gwarantowane kwoty minimalne dla każdej kategorii.
    for category in CATEGORIES_ORDER:
        cat_multi = sorted(
            [
                c
                for c in clusters
                if c.category == category and c.unique_publisher_count >= 2
            ],
            key=_sort_key,
        )
        for cluster in cat_multi:
            if len(selected) >= max_cards or cat_counts[category] >= min_per_category:
                break
            _try_add(cluster)

        if len(selected) < max_cards and cat_counts[category] < min_per_category:
            cat_single_quality = sorted(
                [
                    c
                    for c in clusters
                    if c.category == category
                    and c.unique_publisher_count == 1
                    and c.best_tier <= max_single_source_tier
                    and id(c) not in selected_ids
                ],
                key=lambda c: (
                    id(c) in repeated_ids,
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
                _try_add(cluster)

    # Przebieg 2: uzupełnienie do max_cards najlepszymi pozostałymi klastrami (max 4 / kat.).
    # Powyżej `min_cards` (domyślnie 6) wymagany jest próg jakości `min_extra_score`,
    # aby w spokojne dni (np. święta/weekendy) nie dopychać wydania słabymi tematami.
    if len(selected) < max_cards:
        remaining_multi = sorted(
            [
                c
                for c in clusters
                if c.unique_publisher_count >= 2 and id(c) not in selected_ids
            ],
            key=_sort_key,
        )
        for cluster in remaining_multi:
            if len(selected) >= max_cards:
                break
            if cat_counts[cluster.category] >= max_per_category:
                continue
            if len(selected) >= min_cards and _effective_score(cluster) < min_extra_score:
                continue
            _try_add(cluster)

    if len(selected) < max_cards:
        remaining_single = sorted(
            [
                c
                for c in clusters
                if c.unique_publisher_count == 1
                and c.best_tier <= max_single_source_tier
                and id(c) not in selected_ids
            ],
            key=lambda c: (
                id(c) in repeated_ids,
                id(c) in verbal_dispute_ids or id(c) in tragedy_blotter_ids,
                c.best_tier,
                -c.newest_published_at.timestamp(),
            ),
        )
        for cluster in remaining_single:
            if len(selected) >= max_cards:
                break
            if cat_counts[cluster.category] >= max_per_category:
                continue
            if len(selected) >= min_cards and _effective_score(cluster) < min_extra_score:
                continue
            _try_add(cluster)

    return sorted(selected, key=_sort_key)


def _evaluate_warnings(
    tier1_total: int,
    tier1_ok: int,
    selected_cards: int,
) -> list[str]:
    warnings: list[str] = []
    if tier1_total > 0:
        ratio = tier1_ok / tier1_total
        if ratio < TIER1_MIN_AVAILABILITY:
            warnings.append(
                f"Spadek dostępności źródeł tier 1: {tier1_ok}/{tier1_total} ({ratio:.0%} < {TIER1_MIN_AVAILABILITY:.0%})."
            )
    if selected_cards == 0:
        warnings.append("Wydanie wygenerowało 0 kart wydarzeń.")
    return warnings


def build_edition_with_stats(
    articles: list[RawArticle],
    threshold: float = SIMILARITY_THRESHOLD,
    max_cards: int = NEWS_MAX_CARDS,
    min_per_category: int = MIN_CARDS_PER_CATEGORY,
    max_per_category: int = MAX_CARDS_PER_CATEGORY,
    lookback_hours: int = LOOKBACK_HOURS,
    prev_state: Optional[EditionState] = None,
    repeat_penalty: float = REPEAT_PENALTY_FACTOR,
    verbal_dispute_penalty: float = VERBAL_DISPUTE_PENALTY_FACTOR,
    tragedy_blotter_penalty: float = TRAGEDY_BLOTTER_PENALTY_FACTOR,
    min_cards: int = QUALITY_MIN_CARDS,
    min_extra_score: float = MIN_EXTRA_CARD_SCORE,
    now: Optional[datetime] = None,
    total_feeds: int = 0,
    ok_feeds: int = 0,
    disabled_feeds: int = 0,
    failed_feeds: int = 0,
    tier1_total: int = 0,
    tier1_ok: int = 0,
    failed_by_type: Optional[dict[str, int]] = None,
    sources: Optional[list[SourceConfig]] = None,
) -> tuple[Edition, BuildStats, list[ArticleCluster]]:
    """Buduje zwalidowany obiekt `Edition`, statystyki oraz wybrane klastry."""
    tz = ZoneInfo(TIMEZONE)
    current_local = (now or datetime.now(tz)).astimezone(tz)
    current_utc = current_local.astimezone(timezone.utc)
    next_morning = (current_local + timedelta(days=1)).replace(
        hour=NEXT_EDITION_HOUR, minute=0, second=0, microsecond=0
    )

    fresh_articles, stale_count = filter_by_freshness(
        articles,
        now_utc=current_utc,
        lookback_hours=lookback_hours,
    )
    clean_articles, noise_reasons = filter_noise_articles(fresh_articles)
    total_noise = sum(noise_reasons.values())

    summarizer = DeterministicSummarizer()
    clusters = cluster_articles(clean_articles, threshold=threshold)
    multi_source_count = sum(1 for c in clusters if c.unique_publisher_count >= 2)
    chosen_clusters = select_news_clusters(
        clusters,
        max_cards=max_cards,
        min_per_category=min_per_category,
        max_per_category=max_per_category,
        prev_state=prev_state,
        repeat_penalty=repeat_penalty,
        verbal_dispute_penalty=verbal_dispute_penalty,
        tragedy_blotter_penalty=tragedy_blotter_penalty,
        min_cards=min_cards,
        min_extra_score=min_extra_score,
        now_utc=current_utc,
    )

    repeated_ids = _compute_repeated_cluster_ids(chosen_clusters, prev_state)
    repeated_cards = len(repeated_ids)

    cards_payload: list[dict] = []
    used_ids: set[str] = set()
    category_counter: Counter[str] = Counter()

    for idx, cluster in enumerate(chosen_clusters, start=1):
        content = summarizer.summarize_cluster(cluster)
        sources_payload = [
            SourceItem(
                name=article.source_name,
                profile=article.profile,
                publisher_group=article.publisher_group,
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
                "lead_source_name": content.lead_source_name,
                "lead_source_url": content.lead_source_url,
                "source_count": len(sources_payload),
                "publisher_count": cluster.unique_publisher_count,
                "sources": [s.model_dump() for s in sources_payload],
            }
        )

    registry_payload = (
        [entry.model_dump() for entry in build_sources_registry(sources)]
        if sources
        else []
    )

    edition = Edition.model_validate(
        {
            "edition_date": current_local.date().isoformat(),
            "generated_at": current_local.isoformat(timespec="seconds"),
            "next_edition_at": next_morning.isoformat(timespec="seconds"),
            "mode": "deterministic",
            "cards": cards_payload,
            "sources_registry": registry_payload,
        }
    )

    warnings = _evaluate_warnings(
        tier1_total=tier1_total,
        tier1_ok=tier1_ok,
        selected_cards=len(edition.cards),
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
        news_articles=len(clean_articles),
        total_clusters=len(clusters),
        multi_source_clusters=multi_source_count,
        repeated_cards=repeated_cards,
        selected_cards=len(edition.cards),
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
    lookback_hours: int = LOOKBACK_HOURS,
    now: Optional[datetime] = None,
) -> Edition:
    edition, _, _ = build_edition_with_stats(
        articles=articles,
        threshold=threshold,
        max_cards=max_cards,
        min_per_category=min_per_category,
        max_per_category=max_per_category,
        lookback_hours=lookback_hours,
        now=now,
    )
    return edition


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Deterministyczny generator wydania Sedno (10 faktów rano) z polskich kanałów RSS."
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
    parser.add_argument(
        "--lookback-hours",
        type=int,
        default=LOOKBACK_HOURS,
        help=f"Okno świeżości w godzinach (domyślnie {LOOKBACK_HOURS}h).",
    )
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
        f"- Klastry (hybryda TF-IDF `{threshold:.2f}`): `{stats.total_clusters}` (wieloźródłowe: `{stats.multi_source_clusters}`)",
        f"- Karty wydarzeń: `{stats.selected_cards}` ({cats}), powtórek ze stanu: `{stats.repeated_cards}`",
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
    print(f"Czyste artykuły do klastrow.: {stats.news_articles}")
    print(f"Próg podobieństwa (hybryda):  {threshold:.2f}")
    print(
        f"Powstałe klastry (wieloźr.):  {stats.total_clusters} ({stats.multi_source_clusters})"
    )
    print(
        f"Karty wydarzeń:               {stats.selected_cards} [{cats}] (powtórek={stats.repeated_cards})"
    )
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
            "Wczytano stan z %s (%d hashy klastrów, %d fingerprintów)",
            prev_state.edition_date,
            len(prev_state.cluster_hashes),
            len(prev_state.card_fingerprints),
        )

    report = fetch_all_articles_with_report(
        sources,
        lookback_hours=args.lookback_hours,
        ci_mode=ci_mode,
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
        sources=sources,
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(edition.model_dump_json(indent=2), encoding="utf-8")

    if args.state:
        save_state(args.state, edition, chosen_clusters, prev_state=prev_state)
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
