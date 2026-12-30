"""Deterministyczny generator dziennego wydania Sedno z kanałów RSS."""

from __future__ import annotations

import argparse
import calendar
import html
import logging
import re
import unicodedata
from collections import Counter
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
    NEXT_EDITION_HOUR,
    POLISH_STOPWORDS,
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
        # Jeśli nagłówek kończy się samotnym wykrzyknikiem po spacji lub myślnikiem.
        value = value.rstrip(" -–—|").strip()

    value = _WHITESPACE_RE.sub(" ", value).strip()
    return value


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


def fetch_all_articles(
    sources: list[SourceConfig], lookback_hours: int = LOOKBACK_HOURS
) -> list[RawArticle]:
    """Pobiera artykuły z ostatnich `lookback_hours` godzin ze wszystkich kanałów."""
    now_utc = datetime.now(timezone.utc)
    cutoff_utc = now_utc - timedelta(hours=lookback_hours)
    collected: list[RawArticle] = []

    headers = {"User-Agent": USER_AGENT}
    with httpx.Client(
        headers=headers, timeout=HTTP_TIMEOUT_SECONDS, follow_redirects=True
    ) as client:
        for source in sources:
            try:
                items = fetch_feed_articles(source, cutoff_utc, client, now_utc=now_utc)
                logger.info("Źródło %-24s -> %d artykułów", source.name, len(items))
                collected.extend(items)
            except Exception as exc:
                logger.warning("Pominięto źródło %s (%s)", source.name, exc)

    return collected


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
    """Zostawia po jednym, najnowszym/najpełniejszym artykule z każdego źródła."""
    best_by_source: dict[str, RawArticle] = {}
    for article in articles:
        existing = best_by_source.get(article.source_name)
        if existing is None:
            best_by_source[article.source_name] = article
            continue
        # Wybieramy wpis z dłuższym leadem; przy remisie nowszy.
        if (len(article.cleaned_lead), article.published_at) > (
            len(existing.cleaned_lead),
            existing.published_at,
        ):
            best_by_source[article.source_name] = article

    return sorted(
        best_by_source.values(),
        key=lambda a: (PROFILE_PRIORITY.get(a.profile, 99), a.source_name.lower()),
    )


def cluster_articles(
    articles: list[RawArticle], threshold: float = SIMILARITY_THRESHOLD
) -> list[ArticleCluster]:
    """Grupuje artykuły tematycznie używając TF-IDF + cosine similarity."""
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

    vectorizer = TfidfVectorizer(
        stop_words=POLISH_STOPWORDS,
        ngram_range=(1, 2),
        sublinear_tf=True,
        min_df=1,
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
    clusters: list[ArticleCluster], max_cards: int = MAX_CARDS
) -> list[ArticleCluster]:
    """Wybiera maks. `max_cards` klastrów z największą liczbą niezależnych źródeł.

    Jeśli klastrów z >=2 źródłami jest mniej niż `max_cards`, dopełnia wydanie
    pojedynczymi artykułami preferując brakujące kategorie, neutralne profile i świeżość.
    """
    if len(clusters) <= max_cards:
        return sorted(
            clusters,
            key=lambda c: (
                -c.unique_source_count,
                -c.profile_diversity,
                -c.newest_published_at.timestamp(),
            ),
        )

    multi_source = sorted(
        [c for c in clusters if c.unique_source_count >= 2],
        key=lambda c: (
            -c.unique_source_count,
            -c.profile_diversity,
            -c.newest_published_at.timestamp(),
        ),
    )

    selected = multi_source[:max_cards]
    if len(selected) >= max_cards:
        return selected

    remaining_slots = max_cards - len(selected)
    single_source = [c for c in clusters if c.unique_source_count == 1]

    # Zliczamy reprezentację kategorii, aby dopełnienie było zrównoważone.
    cat_counts = Counter(c.category for c in selected)
    cat_order = {cat: idx for idx, cat in enumerate(CATEGORIES_ORDER)}

    pool = list(single_source)
    while remaining_slots > 0 and pool:
        pool.sort(
            key=lambda c: (
                cat_counts[c.category],
                PROFILE_PRIORITY.get(c.articles[0].profile, 99),
                cat_order.get(c.category, 99),
                -c.newest_published_at.timestamp(),
            )
        )
        chosen = pool.pop(0)
        selected.append(chosen)
        cat_counts[chosen.category] += 1
        remaining_slots -= 1

    return selected


def build_edition_from_articles(
    articles: list[RawArticle],
    summarizer: BaseSummarizer,
    threshold: float = SIMILARITY_THRESHOLD,
    max_cards: int = MAX_CARDS,
    now: Optional[datetime] = None,
) -> Edition:
    """Buduje zwalidowany obiekt `Edition` z gotowej listy artykułów."""
    tz = ZoneInfo(TIMEZONE)
    current_local = (now or datetime.now(tz)).astimezone(tz)
    next_morning = (current_local + timedelta(days=1)).replace(
        hour=NEXT_EDITION_HOUR, minute=0, second=0, microsecond=0
    )

    clusters = cluster_articles(articles, threshold=threshold)
    chosen_clusters = select_top_clusters(clusters, max_cards=max_cards)

    cards_payload: list[dict] = []
    used_ids: set[str] = set()

    for idx, cluster in enumerate(chosen_clusters, start=1):
        content = summarizer.summarize_cluster(cluster)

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

    return Edition.model_validate(
        {
            "edition_date": current_local.date().isoformat(),
            "generated_at": current_local.isoformat(timespec="seconds"),
            "next_edition_at": next_morning.isoformat(timespec="seconds"),
            "mode": summarizer.mode,
            "cards": cards_payload,
        }
    )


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
        help=f"Próg podobieństwa kosinusowego (domyślnie {SIMILARITY_THRESHOLD})",
    )
    parser.add_argument(
        "--max-cards",
        type=int,
        default=MAX_CARDS,
        help=f"Maksymalna liczba kart w wydaniu (domyślnie {MAX_CARDS})",
    )
    parser.add_argument(
        "--lookback-hours",
        type=int,
        default=LOOKBACK_HOURS,
        help=f"Okno czasowe RSS w godzinach (domyślnie {LOOKBACK_HOURS})",
    )
    parser.add_argument(
        "--use-llm",
        action="store_true",
        help="Aktywuje OpenAICompatibleSummarizer (wymaga zmiennych LLM_*).",
    )
    return parser.parse_args()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
    )
    args = parse_args()

    sources = load_sources(args.sources)
    logger.info("Załadowano %d kanałów RSS z %s", len(sources), args.sources)

    summarizer = get_summarizer(use_llm=args.use_llm)
    logger.info("Tryb generowania: %s", summarizer.mode)

    articles = fetch_all_articles(sources, lookback_hours=args.lookback_hours)
    logger.info("Łącznie pobrano %d artykułów z ostatnich %dh", len(articles), args.lookback_hours)

    if not articles:
        raise RuntimeError(
            "Nie pobrano żadnych artykułów z RSS — przerywam, aby nie nadpisać wydania pustym plikiem."
        )

    edition = build_edition_from_articles(
        articles=articles,
        summarizer=summarizer,
        threshold=args.threshold,
        max_cards=args.max_cards,
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        edition.model_dump_json(indent=2),
        encoding="utf-8",
    )
    logger.info(
        "Zapisano wydanie %s (%d kart) do %s",
        edition.edition_date,
        len(edition.cards),
        args.output,
    )


if __name__ == "__main__":
    main()
