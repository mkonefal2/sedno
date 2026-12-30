"""Deterministyczny generator dziennego wydania Sedno z kanałów RSS."""

from __future__ import annotations

import argparse
import calendar
import html
import logging
import re
import time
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
    MAX_CARDS,
    MAX_CARDS_PER_CATEGORY,
    MIN_CARDS,
    NEGATIVE_LEAD_PATTERNS,
    NEGATIVE_TITLE_PATTERNS,
    NEXT_EDITION_HOUR,
    PROFILE_PRIORITY,
    SIMILARITY_THRESHOLD,
    SOURCES_PATH,
    TIMEZONE,
    USER_AGENT,
)
from models import (
    ArticleCluster,
    Category,
    Edition,
    EditionMode,
    RawArticle,
    SourceConfig,
    SourceItem,
)
from summarizer import BaseSummarizer, get_summarizer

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
    """Statystyki budowy wydania do logów podsumowujących."""

    total_feeds: int
    ok_feeds: int
    fetched_articles: int
    filtered_noise: int
    total_clusters: int
    multi_source_clusters: int
    selected_cards: int
    cards_by_category: dict[str, int]
    llm_cards: int = 0
    deterministic_fallback_cards: int = 0


def clean_text(text: str, is_title: bool = False) -> str:
    """Usuwa HTML, encje, oczywisty clickbait i nadmiarowe spacje."""
    if not text:
        return ""

    value = html.unescape(text)
    value = _HTML_TAG_RE.sub(" ", value)
    value = html.unescape(value)  # podwójnie zakodowane encje w niektórych feedach
    value = value.replace("\xa0", " ")
    value = _WHITESPACE_RE.sub(" ", value).strip()

    # Usuwamy powtarzające się prefiksy clickbaitowe (np. "PILNE: ZOBACZ: ...").
    value = _CLICKBAIT_PREFIX_RE.sub("", value).strip()
    if not is_title:
        value = _RSS_TRAILER_RE.sub("", value).strip()

    # Redukujemy nadmiarową interpunkcję emocjonalną.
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
                logger.info("Źródło %-26s -> %d artykułów", source.name, len(items))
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
                    "OK   [%-10s] %-26s (%3d wpisów) %s",
                    source.category,
                    source.name,
                    entry_count,
                    source.rss_url,
                )
            except Exception as exc:
                reason = str(exc) or type(exc).__name__
                failed.append((source.name, source.rss_url, reason))
                logger.warning(
                    "FAIL [%-10s] %-26s (%s) %s",
                    source.category,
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

    # Przy remisie decyduje najwyższy priorytet profilu (agencja -> centrum -> ...).
    best_article = min(
        (a for a in articles if a.category in tied),
        key=lambda a: PROFILE_PRIORITY.get(a.profile, 99),
    )
    return best_article.category


def _deduplicate_by_source(articles: list[RawArticle]) -> list[RawArticle]:
    """Zostawia po jednym artykule na unikalną redakcję (domenę)."""
    best_by_outlet: dict[str, RawArticle] = {}
    for article in articles:
        outlet_key = article.outlet_domain
        existing = best_by_outlet.get(outlet_key)
        if existing is None:
            best_by_outlet[outlet_key] = article
            continue
        # Wybieramy wpis z dłuższym leadem; przy remisie nowszy.
        if (len(article.cleaned_lead), article.published_at) > (
            len(existing.cleaned_lead),
            existing.published_at,
        ):
            best_by_outlet[outlet_key] = article

    return sorted(
        best_by_outlet.values(),
        key=lambda a: (PROFILE_PRIORITY.get(a.profile, 99), a.source_name.lower()),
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

    # W małych korpusach testowych nie obcinamy wspólnych n-gramów progiem max_df.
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

    # Konwersja podobieństwa na macierz odległości bez ujemnych wartości z błędów float.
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


def select_top_clusters(
    clusters: list[ArticleCluster],
    min_cards: int = MIN_CARDS,
    max_cards: int = MAX_CARDS,
    max_per_category: int = MAX_CARDS_PER_CATEGORY,
) -> list[ArticleCluster]:
    """Wybiera 6–12 najważniejszych klastrów z limitem maks. 4 kart na kategorię.

    Priorytet mają klastry potwierdzone przez >= 2 niezależne redakcje (sortowane
    malejąco po liczbie źródeł, a następnie po świeżości). Jeśli jest co najmniej
    `min_cards` takich klastrów, wydanie NIE jest dopychane wpisami z 1 źródła.
    """
    target_min = min(min_cards, max_cards)
    multi_source = sorted(
        [c for c in clusters if c.unique_source_count >= 2],
        key=lambda c: (
            -c.unique_source_count,
            -c.newest_published_at.timestamp(),
            -c.profile_diversity,
        ),
    )

    selected: list[ArticleCluster] = []
    cat_counts: Counter[Category] = Counter()

    for cluster in multi_source:
        if len(selected) >= max_cards:
            break
        if cat_counts[cluster.category] >= max_per_category:
            continue
        selected.append(cluster)
        cat_counts[cluster.category] += 1

    if len(selected) >= target_min:
        return selected

    # Fallback wyłącznie gdy w danym dniu klastrów >=2 źródłowych jest mniej niż min_cards.
    single_source = [c for c in clusters if c.unique_source_count == 1]
    cat_order = {cat: idx for idx, cat in enumerate(CATEGORIES_ORDER)}
    pool = list(single_source)

    while len(selected) < target_min and pool:
        eligible = [c for c in pool if cat_counts[c.category] < max_per_category]
        if not eligible:
            break
        eligible.sort(
            key=lambda c: (
                cat_counts[c.category],
                PROFILE_PRIORITY.get(c.articles[0].profile, 99),
                cat_order.get(c.category, 99),
                -c.newest_published_at.timestamp(),
            )
        )
        chosen = eligible[0]
        pool.remove(chosen)
        selected.append(chosen)
        cat_counts[chosen.category] += 1

    return selected


def build_edition_with_stats(
    articles: list[RawArticle],
    summarizer: BaseSummarizer,
    threshold: float = SIMILARITY_THRESHOLD,
    min_cards: int = MIN_CARDS,
    max_cards: int = MAX_CARDS,
    max_per_category: int = MAX_CARDS_PER_CATEGORY,
    now: Optional[datetime] = None,
    total_feeds: int = 0,
    ok_feeds: int = 0,
) -> tuple[Edition, BuildStats]:
    """Buduje zwalidowany obiekt `Edition` oraz statystyki uruchomienia."""
    tz = ZoneInfo(TIMEZONE)
    current_local = (now or datetime.now(tz)).astimezone(tz)
    next_morning = (current_local + timedelta(days=1)).replace(
        hour=NEXT_EDITION_HOUR, minute=0, second=0, microsecond=0
    )

    clean_articles, rejected_noise = filter_noise_articles(articles)
    clusters = cluster_articles(clean_articles, threshold=threshold)
    multi_source_count = sum(1 for c in clusters if c.unique_source_count >= 2)
    chosen_clusters = select_top_clusters(
        clusters,
        min_cards=min_cards,
        max_cards=max_cards,
        max_per_category=max_per_category,
    )

    cards_payload: list[dict] = []
    used_ids: set[str] = set()
    category_counter: Counter[str] = Counter()
    llm_cards = 0
    deterministic_fallback_cards = 0

    for idx, cluster in enumerate(chosen_clusters, start=1):
        content = summarizer.summarize_cluster(cluster)
        if content.generated_by == "llm":
            llm_cards += 1
        else:
            deterministic_fallback_cards += 1

        # Linki i lista źródeł ZAWSZE pochodzą deterministycznie z obiektów RSS.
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
                "why_it_matters": content.why_it_matters,
                "source_count": len(sources),
                "sources": [s.model_dump() for s in sources],
            }
        )

        # Pauza anty-429 między kartami (bez pauzy po ostatniej karcie).
        if idx < len(chosen_clusters) and summarizer.request_delay_seconds > 0:
            time.sleep(summarizer.request_delay_seconds)

    edition_mode: EditionMode = "llm" if llm_cards > 0 else "deterministic"

    edition = Edition.model_validate(
        {
            "edition_date": current_local.date().isoformat(),
            "generated_at": current_local.isoformat(timespec="seconds"),
            "next_edition_at": next_morning.isoformat(timespec="seconds"),
            "mode": edition_mode,
            "cards": cards_payload,
        }
    )

    stats = BuildStats(
        total_feeds=total_feeds,
        ok_feeds=ok_feeds,
        fetched_articles=len(articles),
        filtered_noise=rejected_noise,
        total_clusters=len(clusters),
        multi_source_clusters=multi_source_count,
        selected_cards=len(edition.cards),
        cards_by_category={
            cat: category_counter.get(cat, 0) for cat in CATEGORIES_ORDER
        },
        llm_cards=llm_cards,
        deterministic_fallback_cards=deterministic_fallback_cards,
    )
    return edition, stats


def build_edition_from_articles(
    articles: list[RawArticle],
    summarizer: BaseSummarizer,
    threshold: float = SIMILARITY_THRESHOLD,
    min_cards: int = MIN_CARDS,
    max_cards: int = MAX_CARDS,
    max_per_category: int = MAX_CARDS_PER_CATEGORY,
    now: Optional[datetime] = None,
) -> Edition:
    """Buduje zwalidowany obiekt `Edition` z gotowej listy artykułów."""
    edition, _ = build_edition_with_stats(
        articles=articles,
        summarizer=summarizer,
        threshold=threshold,
        min_cards=min_cards,
        max_cards=max_cards,
        max_per_category=max_per_category,
        now=now,
    )
    return edition


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generator dziennego wydania Sedno z polskich kanałów RSS."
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
        "--min-cards",
        type=int,
        default=MIN_CARDS,
        help=f"Minimalna liczba kart (fallback na 1-źródłowe poniżej progu; domyślnie {MIN_CARDS})",
    )
    parser.add_argument(
        "--max-cards",
        type=int,
        default=MAX_CARDS,
        help=f"Maksymalna liczba kart w wydaniu (domyślnie {MAX_CARDS})",
    )
    parser.add_argument(
        "--max-per-category",
        type=int,
        default=MAX_CARDS_PER_CATEGORY,
        help=f"Maksymalna liczba kart z jednej kategorii (domyślnie {MAX_CARDS_PER_CATEGORY})",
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
    parser.add_argument(
        "--use-llm",
        action="store_true",
        help="Aktywuje OpenAICompatibleSummarizer (wymaga zmiennych LLM_*).",
    )
    return parser.parse_args()


def _print_summary(stats: BuildStats, threshold: float, output_path: Path) -> None:
    cats = ", ".join(f"{cat}: {cnt}" for cat, cnt in stats.cards_by_category.items())
    print("\n=== Podsumowanie generowania wydania Sedno ===")
    print(f"Kanały RSS (OK / wszystkie):  {stats.ok_feeds} / {stats.total_feeds}")
    print(f"Pobrane artykuły:             {stats.fetched_articles}")
    print(f"Odrzucone filtrem śmieci:     {stats.filtered_noise}")
    print(f"Próg podobieństwa (char_wb):  {threshold:.2f}")
    print(
        f"Powstałe klastry (wieloźr.):  {stats.total_clusters} ({stats.multi_source_clusters})"
    )
    print(f"Wybrane karty do wydania:     {stats.selected_cards} [{cats}]")
    print(
        f"LLM: {stats.llm_cards} kart | Fallback deterministyczny: {stats.deterministic_fallback_cards} kart"
    )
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

    summarizer = get_summarizer(use_llm=args.use_llm)
    logger.info("Tryb generowania: %s", summarizer.mode)

    report = fetch_all_articles_with_report(sources, lookback_hours=args.lookback_hours)
    if not report.articles:
        raise RuntimeError(
            "Nie pobrano żadnych artykułów z RSS — przerywam, aby nie nadpisać wydania pustym plikiem."
        )

    edition, stats = build_edition_with_stats(
        articles=report.articles,
        summarizer=summarizer,
        threshold=args.threshold,
        min_cards=args.min_cards,
        max_cards=args.max_cards,
        max_per_category=args.max_per_category,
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
