"""Deterministyczny generator dwutorowego wydania Sedno z kanałów RSS."""

from __future__ import annotations

import argparse
import calendar
import html
import logging
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

import feedparser
import httpx
import numpy as np
import yaml
from sklearn.cluster import AgglomerativeClustering
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from config import (
    CATEGORIES_ORDER,
    DEFAULT_OUTPUT_PATH,
    HTTP_TIMEOUT_SECONDS,
    LOOKBACK_HOURS,
    MAX_ANALYSES,
    MAX_CARDS_PER_CATEGORY,
    MAX_SINGLE_SOURCE_TIER,
    MIN_CARDS_PER_CATEGORY,
    NEGATIVE_LEAD_PATTERNS,
    NEGATIVE_TITLE_PATTERNS,
    NEWS_MAX_CARDS,
    NEXT_EDITION_HOUR,
    PROFILE_PRIORITY,
    SIMILARITY_THRESHOLD,
    SOURCES_PATH,
    TIMEZONE,
    USER_AGENT,
)
from models import (
    AnalysisItem,
    ArticleCluster,
    Category,
    Edition,
    RawArticle,
    SourceConfig,
    SourceItem,
)
from summarizer import DeterministicSummarizer

logger = logging.getLogger(__name__)

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")
_MULTI_BANG_RE = re.compile(r"!{2,}")
_MULTI_Q_RE = re.compile(r"\?{2,}")
_MULTI_MIX_RE = re.compile(r"[!?]{2,}")

# Prefiksy clickbaitowe i etykiety redakcyjne do usunięcia z początków tytułów/leadów.
_CLICKBAIT_PREFIX_RE = re.compile(
    r"^\s*(?:"
    r"\[[^\]]{2,24}\]\s*|"
    r"(?:PILNE|BREAKING|ZOBACZ|WIDEO|VIDEO|TYLKO U NAS|NA ŻYWO|RELACJA NA ŻYWO|"
    r"SZOK|HIT|WAŻNE|UWAGA|ALARM|RAPORT|NOWE INFORMACJE|SPRAWDŹ|AKTUALIZACJA)"
    r"\s*[:!|–—-]\s*"
    r")+",
    flags=re.IGNORECASE,
)

# Typowe stopki doklejane przez portale w opisach RSS.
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


@dataclass(frozen=True)
class FetchReport:
    """Wynik pobierania artykułów ze wszystkich skonfigurowanych kanałów RSS."""

    articles: list[RawArticle]
    ok_feeds: int
    total_feeds: int
    failed_feeds: list[tuple[str, str]]


@dataclass(frozen=True)
class BuildStats:
    """Statystyki budowy dwutorowego wydania."""

    total_feeds: int
    ok_feeds: int
    fetched_articles: int
    filtered_noise: int
    news_articles: int
    analysis_articles: int
    total_clusters: int
    multi_source_clusters: int
    selected_cards: int
    selected_analyses: int
    cards_by_category: dict[str, int]


def clean_text(text: str, is_title: bool = False) -> str:
    """Usuwa HTML, encje, oczywisty clickbait i nadmiarowe spacje."""
    if not text:
        return ""

    value = html.unescape(text)
    value = _HTML_TAG_RE.sub(" ", value)
    value = html.unescape(value)  # podwójnie zakodowane encje w niektórych feedach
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

    value = _WHITESPACE_RE.sub(" ", value).strip()
    return value


def is_noise_article(article: RawArticle) -> bool:
    """Zwraca True, jeśli artykuł pasuje do filtra szumu / treści clickbaitowych."""
    title_candidates = (article.cleaned_title, article.original_title)
    for text in title_candidates:
        if any(regex.search(text) for regex in _NEGATIVE_TITLE_RES):
            return True

    lead_prefix = article.cleaned_lead[:200]
    if lead_prefix and any(regex.search(lead_prefix) for regex in _NEGATIVE_LEAD_RES):
        return True

    return False


def filter_noise_articles(articles: list[RawArticle]) -> tuple[list[RawArticle], int]:
    """Odrzuca szum (horoskopy, pogodę lokalną, plotki, dyskonty, quizy, niższe ligi)."""
    kept: list[RawArticle] = []
    rejected = 0
    for article in articles:
        if is_noise_article(article):
            rejected += 1
        else:
            kept.append(article)
    return kept, rejected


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


def _parse_entry_timestamp(entry: object, fallback_utc: datetime) -> Optional[datetime]:
    for attr in ("published_parsed", "updated_parsed"):
        parsed = getattr(entry, attr, None) or (
            entry.get(attr) if isinstance(entry, dict) else None
        )
        if parsed:
            try:
                ts = calendar.timegm(parsed)
                return datetime.fromtimestamp(ts, tz=timezone.utc)
            except (OverflowError, ValueError, TypeError):
                continue
    return fallback_utc


def load_sources(path: Path = SOURCES_PATH) -> list[SourceConfig]:
    """Wczytuje i waliduje listę kanałów RSS z pliku YAML (w tym kind i tier)."""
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

    parsed = feedparser.parse(response.content)
    if parsed.bozo and not parsed.entries:
        raise ValueError(f"Nieprawidłowy XML RSS ({parsed.bozo_exception})")

    articles: list[RawArticle] = []
    seen_urls: set[str] = set()

    for entry in parsed.entries:
        url = (entry.get("link") or "").strip()
        if not url or not url.startswith(("http://", "https://")) or url in seen_urls:
            continue

        published_utc = _parse_entry_timestamp(entry, fallback_utc=current_utc)
        if published_utc is None or published_utc < cutoff_utc:
            continue

        raw_title = (entry.get("title") or "").strip()
        raw_lead = (entry.get("summary") or entry.get("description") or "").strip()

        cleaned_title = clean_text(raw_title, is_title=True)
        if not cleaned_title:
            continue
        cleaned_lead = clean_text(raw_lead, is_title=False)

        seen_urls.add(url)
        articles.append(
            RawArticle(
                source_name=source.name,
                category=source.category,
                profile=source.profile,
                kind=source.kind,
                tier=source.tier,
                original_title=raw_title,
                cleaned_title=cleaned_title,
                cleaned_lead=cleaned_lead,
                url=url,
                published_at=published_utc,
            )
        )

    return articles


def fetch_all_articles_with_report(
    sources: list[SourceConfig], lookback_hours: int = LOOKBACK_HOURS
) -> FetchReport:
    """Pobiera artykuły z ostatnich `lookback_hours` godzin i zwraca raport."""
    now_utc = datetime.now(timezone.utc)
    cutoff_utc = now_utc - timedelta(hours=lookback_hours)
    collected: list[RawArticle] = []
    ok_feeds = 0
    failed_feeds: list[tuple[str, str]] = []

    headers = {"User-Agent": USER_AGENT}
    with httpx.Client(
        headers=headers, timeout=HTTP_TIMEOUT_SECONDS, follow_redirects=True
    ) as client:
        for source in sources:
            try:
                items = fetch_feed_articles(source, cutoff_utc, client, now_utc=now_utc)
                ok_feeds += 1
                logger.info(
                    "Źródło %-26s [%s/T%d] -> %d artykułów",
                    source.name,
                    source.kind,
                    source.tier,
                    len(items),
                )
                collected.extend(items)
            except Exception as exc:
                reason = str(exc) or type(exc).__name__
                failed_feeds.append((source.name, reason))
                logger.warning("Pominięto źródło %s (%s)", source.name, reason)

    return FetchReport(
        articles=collected,
        ok_feeds=ok_feeds,
        total_feeds=len(sources),
        failed_feeds=failed_feeds,
    )


def fetch_all_articles(
    sources: list[SourceConfig], lookback_hours: int = LOOKBACK_HOURS
) -> list[RawArticle]:
    """Pobiera artykuły z ostatnich `lookback_hours` godzin ze wszystkich kanałów."""
    return fetch_all_articles_with_report(sources, lookback_hours=lookback_hours).articles


def check_feeds(sources: list[SourceConfig]) -> int:
    """Sprawdza dostępność wszystkich kanałów RSS z sources.yaml."""
    ok_count = 0
    failed: list[tuple[str, str, str]] = []

    headers = {"User-Agent": USER_AGENT}
    with httpx.Client(
        headers=headers, timeout=HTTP_TIMEOUT_SECONDS, follow_redirects=True
    ) as client:
        for source in sources:
            try:
                response = client.get(source.rss_url)
                if response.status_code != 200:
                    raise ValueError(f"HTTP {response.status_code}")
                parsed = feedparser.parse(response.content)
                entry_count = len(parsed.entries)
                if entry_count == 0:
                    detail = (
                        f"0 wpisów ({parsed.bozo_exception})"
                        if parsed.bozo
                        else "0 wpisów"
                    )
                    raise ValueError(detail)
                ok_count += 1
                logger.info(
                    "OK   [%-10s | %-8s | T%d] %-26s (%3d wpisów) %s",
                    source.category,
                    source.kind,
                    source.tier,
                    source.name,
                    entry_count,
                    source.rss_url,
                )
            except Exception as exc:
                reason = str(exc) or type(exc).__name__
                failed.append((source.name, source.rss_url, reason))
                logger.warning(
                    "FAIL [%-10s | %-8s | T%d] %-26s (%s) %s",
                    source.category,
                    source.kind,
                    source.tier,
                    source.name,
                    reason,
                    source.rss_url,
                )

    print("\n=== Raport sprawdzania kanałów RSS ===")
    print(f"Działające: {ok_count} / {len(sources)}")
    print(f"Niedziałające: {len(failed)}")
    if failed:
        print("Lista problematycznych kanałów:")
        for name, url, reason in failed:
            print(f"  - {name}: {reason} ({url})")
    return 0 if not failed else 1


def _resolve_cluster_category(articles: list[RawArticle]) -> Category:
    counts = Counter(article.category for article in articles)
    max_count = max(counts.values())
    tied = [cat for cat, cnt in counts.items() if cnt == max_count]
    if len(tied) == 1:
        return tied[0]

    # Przy remisie decyduje najniższy tier, potem priorytet profilu neutralności.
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

    # Tytuł ma większą wagę niż lead (powtórzony dwukrotnie w dokumencie).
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


def _cluster_sort_key(cluster: ArticleCluster) -> tuple[float, float, int]:
    """Klucz sortowania Toru 1: waga tierów unikalnych domen, potem świeżość."""
    return (
        -cluster.weighted_score,
        -cluster.newest_published_at.timestamp(),
        -cluster.unique_source_count,
    )


def select_news_clusters(
    clusters: list[ArticleCluster],
    max_cards: int = NEWS_MAX_CARDS,
    min_per_category: int = MIN_CARDS_PER_CATEGORY,
    max_per_category: int = MAX_CARDS_PER_CATEGORY,
    max_single_source_tier: int = MAX_SINGLE_SOURCE_TIER,
) -> list[ArticleCluster]:
    """Tor 1: wybiera do 12 kart z gwarantowanym min. 2 na kategorię i max 4 na kategorię.

    Przebieg 1: dla każdej z 4 kategorii dobiera min. `min_per_category` kart
    (najpierw klastry wieloźródłowe, a jeśli brakuje — jednoźródłowe z tier <= 2).
    Przebieg 2: uzupełnia do `max_cards` najlepszymi pozostałymi klastrami
    (najpierw wieloźródłowe wg `weighted_score`, potem ewentualnie jednoźródłowe tier <= 2)
    z twardym limitem `max_per_category` na kategorię.
    """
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
            key=_cluster_sort_key,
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
            key=_cluster_sort_key,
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

    return sorted(selected, key=_cluster_sort_key)


def select_analyses(
    articles: list[RawArticle], max_items: int = MAX_ANALYSES
) -> list[RawArticle]:
    """Tor 2: do 4 najnowszych analiz wg (tier, -timestamp), max 1 na źródło."""
    ordered = sorted(
        articles,
        key=lambda article: (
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


def build_edition_with_stats(
    articles: list[RawArticle],
    threshold: float = SIMILARITY_THRESHOLD,
    max_cards: int = NEWS_MAX_CARDS,
    min_per_category: int = MIN_CARDS_PER_CATEGORY,
    max_per_category: int = MAX_CARDS_PER_CATEGORY,
    max_analyses: int = MAX_ANALYSES,
    now: Optional[datetime] = None,
    total_feeds: int = 0,
    ok_feeds: int = 0,
) -> tuple[Edition, BuildStats]:
    """Buduje zwalidowany obiekt `Edition` (Tor 1 + Tor 2) i statystyki."""
    tz = ZoneInfo(TIMEZONE)
    current_local = (now or datetime.now(tz)).astimezone(tz)
    next_morning = (current_local + timedelta(days=1)).replace(
        hour=NEXT_EDITION_HOUR, minute=0, second=0, microsecond=0
    )

    summarizer = DeterministicSummarizer()
    clean_articles, rejected_noise = filter_noise_articles(articles)

    news_articles = [a for a in clean_articles if a.kind == "news"]
    analysis_articles = [a for a in clean_articles if a.kind == "analysis"]

    # Tor 1: klasteryzacja i ranking ważony tierami z gwarantowanymi kwotami kategorii.
    clusters = cluster_articles(news_articles, threshold=threshold)
    multi_source_count = sum(1 for c in clusters if c.unique_source_count >= 2)
    chosen_clusters = select_news_clusters(
        clusters,
        max_cards=max_cards,
        min_per_category=min_per_category,
        max_per_category=max_per_category,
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

    # Tor 2: analizy i raporty (bez wymogu klasteryzacji wieloźródłowej).
    chosen_analyses = select_analyses(analysis_articles, max_items=max_analyses)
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

    stats = BuildStats(
        total_feeds=total_feeds,
        ok_feeds=ok_feeds,
        fetched_articles=len(articles),
        filtered_noise=rejected_noise,
        news_articles=len(news_articles),
        analysis_articles=len(analysis_articles),
        total_clusters=len(clusters),
        multi_source_clusters=multi_source_count,
        selected_cards=len(edition.cards),
        selected_analyses=len(edition.analyses),
        cards_by_category={
            cat: category_counter.get(cat, 0) for cat in CATEGORIES_ORDER
        },
    )
    return edition, stats


def build_edition_from_articles(
    articles: list[RawArticle],
    threshold: float = SIMILARITY_THRESHOLD,
    max_cards: int = NEWS_MAX_CARDS,
    min_per_category: int = MIN_CARDS_PER_CATEGORY,
    max_per_category: int = MAX_CARDS_PER_CATEGORY,
    max_analyses: int = MAX_ANALYSES,
    now: Optional[datetime] = None,
) -> Edition:
    """Buduje zwalidowany obiekt `Edition` z gotowej listy artykułów."""
    edition, _ = build_edition_with_stats(
        articles=articles,
        threshold=threshold,
        max_cards=max_cards,
        min_per_category=min_per_category,
        max_per_category=max_per_category,
        max_analyses=max_analyses,
        now=now,
    )
    return edition


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Deterministyczny generator dwutorowego wydania Sedno z polskich kanałów RSS."
    )
    parser.add_argument(
        "--sources",
        type=Path,
        default=SOURCES_PATH,
        help="Ścieżka do pliku sources.yaml",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help="Ścieżka zapisu wyjściowego pliku latest.json",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=SIMILARITY_THRESHOLD,
        help=f"Próg podobieństwa kosinusowego char_wb (domyślnie {SIMILARITY_THRESHOLD})",
    )
    parser.add_argument(
        "--max-cards",
        type=int,
        default=NEWS_MAX_CARDS,
        help=f"Maksymalna liczba kart w Torze 1 (domyślnie {NEWS_MAX_CARDS})",
    )
    parser.add_argument(
        "--min-per-category",
        type=int,
        default=MIN_CARDS_PER_CATEGORY,
        help=f"Gwarantowane minimum kart na kategorię w Torze 1 (domyślnie {MIN_CARDS_PER_CATEGORY})",
    )
    parser.add_argument(
        "--max-per-category",
        type=int,
        default=MAX_CARDS_PER_CATEGORY,
        help=f"Maksymalna liczba kart z jednej kategorii w Torze 1 (domyślnie {MAX_CARDS_PER_CATEGORY})",
    )
    parser.add_argument(
        "--max-analyses",
        type=int,
        default=MAX_ANALYSES,
        help=f"Maksymalna liczba analiz w Torze 2 (domyślnie {MAX_ANALYSES})",
    )
    parser.add_argument(
        "--lookback-hours",
        type=int,
        default=LOOKBACK_HOURS,
        help=f"Okno czasowe RSS w godzinach (domyślnie {LOOKBACK_HOURS})",
    )
    parser.add_argument(
        "--check-feeds",
        action="store_true",
        help="Testuje dostępność wszystkich kanałów RSS w sources.yaml bez zapisu latest.json.",
    )
    return parser.parse_args()


def _print_summary(stats: BuildStats, threshold: float, output_path: Path) -> None:
    cats = ", ".join(f"{cat}: {cnt}" for cat, cnt in stats.cards_by_category.items())
    print("\n=== Podsumowanie generowania wydania Sedno (100% deterministyczne) ===")
    print(f"Kanały RSS (OK / wszystkie):  {stats.ok_feeds} / {stats.total_feeds}")
    print(f"Pobrane artykuły:             {stats.fetched_articles}")
    print(f"Odrzucone filtrem śmieci:     {stats.filtered_noise}")
    print(
        f"Podział torów:                news={stats.news_articles} | analysis={stats.analysis_articles}"
    )
    print(f"Próg podobieństwa (char_wb):  {threshold:.2f}")
    print(
        f"Powstałe klastry (wieloźr.):  {stats.total_clusters} ({stats.multi_source_clusters})"
    )
    print(f"Tor 1 — karty wydarzeń:       {stats.selected_cards} [{cats}]")
    print(f"Tor 2 — analizy i raporty:    {stats.selected_analyses}")
    print(f"Zapisano do:                  {output_path}")


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
    )
    args = parse_args()

    sources = load_sources(args.sources)
    logger.info("Załadowano %d kanałów RSS z %s", len(sources), args.sources)

    if args.check_feeds:
        raise SystemExit(check_feeds(sources))

    report = fetch_all_articles_with_report(sources, lookback_hours=args.lookback_hours)
    if not report.articles:
        raise RuntimeError(
            "Nie pobrano żadnych artykułów z RSS — przerywam, aby nie nadpisać wydania pustym plikiem."
        )

    edition, stats = build_edition_with_stats(
        articles=report.articles,
        threshold=args.threshold,
        max_cards=args.max_cards,
        min_per_category=args.min_per_category,
        max_per_category=args.max_per_category,
        max_analyses=args.max_analyses,
        total_feeds=report.total_feeds,
        ok_feeds=report.ok_feeds,
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        edition.model_dump_json(indent=2),
        encoding="utf-8",
    )
    _print_summary(stats, threshold=args.threshold, output_path=args.output)


if __name__ == "__main__":
    main()
