"""Testy jednostkowe pipeline'u Sedno."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

PIPELINE_DIR = Path(__file__).resolve().parent.parent
if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))

import build_edition  # noqa: E402
from build_edition import (  # noqa: E402
    build_edition_from_articles,
    clean_text,
    cluster_articles,
    fetch_all_articles,
    filter_noise_articles,
    load_sources,
    select_top_clusters,
)
from config import DEFAULT_OUTPUT_PATH, SOURCES_PATH  # noqa: E402
from models import (  # noqa: E402
    ArticleCluster,
    Edition,
    RawArticle,
    SourceConfig,
    extract_outlet_domain,
)
from summarizer import (  # noqa: E402
    DeterministicSummarizer,
    OpenAICompatibleSummarizer,
    get_summarizer,
    truncate_sentences,
)


def _make_article(
    source: str,
    category: str,
    profile: str,
    title: str,
    lead: str,
    url: str,
    hours_ago: int = 1,
) -> RawArticle:
    return RawArticle(
        source_name=source,
        category=category,  # type: ignore[arg-type]
        profile=profile,  # type: ignore[arg-type]
        original_title=title,
        cleaned_title=clean_text(title, is_title=True),
        cleaned_lead=clean_text(lead, is_title=False),
        url=url,
        published_at=datetime(2026, 12, 30, 5, 0, tzinfo=timezone.utc)
        - timedelta(hours=hours_ago),
    )


def test_clean_text_removes_html_entities_and_clickbait() -> None:
    raw = "<b>PILNE:</b> ZOBACZ: Nowa ustawa w Sejmie!!! &amp; komentarze&nbsp;"
    cleaned = clean_text(raw, is_title=True)
    assert cleaned == "Nowa ustawa w Sejmie & komentarze"

    lead = "<p>Rząd przyjął projekt ustawy o sieciach energetycznych. Czytaj więcej na portalu.</p>"
    assert (
        clean_text(lead, is_title=False)
        == "Rząd przyjął projekt ustawy o sieciach energetycznych."
    )


def test_truncate_sentences_caps_at_three_sentences() -> None:
    text = (
        "Pierwsze zdanie o faktach. Drugie zdanie dodaje kontekst. "
        "Trzecie zdanie podsumowuje dane. Czwarte zdanie nie powinno się zmieścić."
    )
    result = truncate_sentences(text, max_sentences=3, max_chars=420)
    assert "Trzecie zdanie" in result
    assert "Czwarte zdanie" not in result


def test_extract_outlet_domain_normalizes_subdomains_and_pl_tlds() -> None:
    assert extract_outlet_domain("https://wiadomosci.onet.pl/kraj/artykul") == "onet.pl"
    assert extract_outlet_domain("https://biznes.onet.pl/gospodarka/news") == "onet.pl"
    assert (
        extract_outlet_domain("https://www.businessinsider.com.pl/wiadomosci/1")
        == "businessinsider.com.pl"
    )
    assert extract_outlet_domain("https://www.osw.waw.pl/pl/publikacje") == "osw.waw.pl"
    assert extract_outlet_domain("https://wydarzenia.interia.pl/kraj/1") == "interia.pl"


def test_cluster_articles_handles_polish_inflection_with_char_ngrams() -> None:
    articles = [
        _make_article(
            "PAP",
            "Polska",
            "agencja",
            "Sejm uchwalił budżet na 2027 rok. Ustawa trafi do prezydenta",
            "Projekt budżetu państwa został przyjęty przez posłów i czeka na decyzję prezydenta.",
            "https://www.pap.pl/budzet",
        ),
        _make_article(
            "RMF24",
            "Polska",
            "centrum",
            "Ustawa budżetowa na 2027 rok czeka na podpis prezydenta",
            "Posłowie zakończyli prace nad budżetem państwa na 2027 rok.",
            "https://www.rmf24.pl/budzet",
        ),
        _make_article(
            "Niebezpiecznik",
            "Tech",
            "branzowe",
            "Krytyczna podatność w routerach biurowych wymaga aktualizacji firmware",
            "CERT Polska ostrzega przed luką umożliwiającą zdalne przejęcie urządzeń sieciowych.",
            "https://niebezpiecznik.pl/luka-router",
        ),
    ]

    clusters = cluster_articles(articles, threshold=0.32)
    assert len(clusters) == 2

    budget_cluster = next(c for c in clusters if c.category == "Polska")
    assert budget_cluster.unique_source_count == 2
    assert len(budget_cluster.articles) == 2


def test_cluster_articles_deduplicates_same_outlet_domain() -> None:
    articles = [
        _make_article(
            "Onet — Wiadomości",
            "Polska",
            "centrum",
            "Nowy program mieszkaniowy rządu trafił do konsultacji",
            "Ministerstwo przedstawiło szczegóły programu dopłat do kredytów i budownictwa.",
            "https://wiadomosci.onet.pl/program-1",
        ),
        _make_article(
            "Onet — Biznes",
            "Gospodarka",
            "centrum",
            "Nowy program mieszkaniowy rządu w konsultacjach",
            "Krótki opis.",
            "https://biznes.onet.pl/program-2",
            hours_ago=2,
        ),
        _make_article(
            "Rzeczpospolita",
            "Polska",
            "centrum",
            "Rządowy program mieszkaniowy skierowany do konsultacji",
            "Projekt nowego programu mieszkaniowego opublikowano w Rządowym Centrum Legislacji.",
            "https://www.rp.pl/program-3",
        ),
    ]

    clusters = cluster_articles(articles, threshold=0.32)
    assert len(clusters) == 1
    cluster = clusters[0]
    # Dwa artykuły z różnych subdomen onet.pl liczą się jako jedno źródło.
    assert cluster.unique_source_count == 2
    assert len(cluster.articles) == 2
    onet = next(a for a in cluster.articles if a.outlet_domain == "onet.pl")
    assert onet.url == "https://wiadomosci.onet.pl/program-1"


def test_filter_noise_articles_drops_trash_and_keeps_news() -> None:
    noisy = [
        _make_article(
            "A", "Polska", "centrum", "Horoskop dzienny dla wszystkich znaków zodiaku", "Co czeka Cię dziś?", "https://a.pl/1"
        ),
        _make_article(
            "A", "Polska", "centrum", "Prognoza pogody na weekend. Gdzie przejdą burze?", "Lokalne opady.", "https://a.pl/2"
        ),
        _make_article(
            "A", "Polska", "centrum", "Promocje w Biedronce i Lidlu. Gazetka pełna okazji za grosze", "Taniej w dyskoncie.", "https://a.pl/3"
        ),
        _make_article(
            "A", "Polska", "centrum", "Quiz: czy rozpoznasz te filmy z PRL?", "Sprawdź swoją wiedzę.", "https://a.pl/4"
        ),
        _make_article(
            "A", "Polska", "centrum", "Aktorka na ściance nie do poznania. Internauci komentują", "Zobacz zdjęcia.", "https://a.pl/5"
        ),
        _make_article(
            "A", "Polska", "centrum", "Wynik meczu w III lidze. Gdzie obejrzeć transmisję?", "Mecz już dziś.", "https://a.pl/6"
        ),
    ]
    real_news = [
        _make_article(
            "Bankier.pl",
            "Gospodarka",
            "branzowe",
            "RPP utrzymała stopy procentowe bez zmian w grudniu",
            "Stopa referencyjna NBP nadal wynosi 5,75 proc.",
            "https://www.bankier.pl/rpp",
        ),
        _make_article(
            "Rzeczpospolita",
            "Gospodarka",
            "centrum",
            "Inflacja cen żywności w sklepach sieciowych spada według danych GUS",
            "Koszyk produktów w dyskontach i marketach potaniał o 1,2 proc. rok do roku.",
            "https://www.rp.pl/inflacja-zywnosc",
        ),
    ]

    kept, rejected = filter_noise_articles([*noisy, *real_news])
    assert rejected == len(noisy)
    assert len(kept) == len(real_news)
    assert {a.url for a in kept} == {a.url for a in real_news}


def test_select_top_clusters_enforces_category_cap_and_no_padding_above_min() -> None:
    def _multi(idx: int, category: str, sources_count: int = 2) -> ArticleCluster:
        return ArticleCluster(
            cluster_id=f"m-{category}-{idx}",
            category=category,  # type: ignore[arg-type]
            articles=[
                _make_article(
                    f"Redakcja {s}",
                    category,
                    "centrum",
                    f"Wydarzenie {category} {idx}",
                    f"Opis {idx}.",
                    f"https://redakcja{s}.pl/{idx}",
                    hours_ago=idx,
                )
                for s in range(sources_count)
            ],
        )

    def _single(idx: int, category: str) -> ArticleCluster:
        return ArticleCluster(
            cluster_id=f"s-{category}-{idx}",
            category=category,  # type: ignore[arg-type]
            articles=[
                _make_article(
                    f"Single {idx}",
                    category,
                    "branzowe",
                    f"Solo {idx}",
                    f"Opis solo {idx}.",
                    f"https://solo{idx}.pl/1",
                )
            ],
        )

    # 7 klastrów z Polska (limit = 4) + po 2 z Świat i Gospodarka = 8 wybranych wieloźródłowych (>= min_cards=6).
    polska_clusters = [_multi(i, "Polska", sources_count=5) for i in range(7)]
    swiat_clusters = [_multi(i, "Świat", sources_count=3) for i in range(2)]
    gosp_clusters = [_multi(i, "Gospodarka", sources_count=2) for i in range(2)]
    solo_clusters = [_single(i, "Tech") for i in range(3)]

    selected = select_top_clusters(
        [*polska_clusters, *swiat_clusters, *gosp_clusters, *solo_clusters],
        min_cards=6,
        max_cards=12,
        max_per_category=4,
    )
    assert len(selected) == 8
    assert sum(1 for c in selected if c.category == "Polska") == 4
    # Brak dopychania 1-źródłowymi, bo wieloźródłowych jest >= 6.
    assert all(c.unique_source_count >= 2 for c in selected)


def test_select_top_clusters_uses_single_source_fallback_below_min() -> None:
    multi = ArticleCluster(
        cluster_id="multi-1",
        category="Polska",
        articles=[
            _make_article("PAP", "Polska", "agencja", "Temat A", "Lead A", "https://a.pl/1"),
            _make_article("RMF24", "Polska", "centrum", "Temat A", "Lead A", "https://b.pl/1"),
        ],
    )
    singles = [
        ArticleCluster(
            cluster_id=f"single-{i}",
            category=cat,  # type: ignore[arg-type]
            articles=[
                _make_article(
                    f"Źródło {i}",
                    cat,
                    "centrum",
                    f"Wydarzenie {i}",
                    f"Opis {i}.",
                    f"https://example{i}.pl/{i}",
                    hours_ago=i,
                )
            ],
        )
        for i, cat in enumerate(["Świat", "Gospodarka", "Tech", "Polska", "Świat"], start=1)
    ]

    selected = select_top_clusters([multi, *singles], min_cards=6, max_cards=4)
    assert len(selected) == 4
    assert selected[0].cluster_id == "multi-1"
    assert {c.category for c in selected} == {"Polska", "Świat", "Gospodarka", "Tech"}


def test_deterministic_summarizer_prefers_agency_and_fullest_lead() -> None:
    cluster = ArticleCluster(
        cluster_id="budzet",
        category="Polska",
        articles=[
            _make_article(
                "Portal X",
                "Polska",
                "liberalne",
                "PILNE: Awantura o budżet 2027!!! Czy prezydent zawetuje?",
                "Krótki opis.",
                "https://portalx.pl/1",
            ),
            _make_article(
                "PAP",
                "Polska",
                "agencja",
                "Sejm przyjął ustawę budżetową na 2027 rok",
                "Posłowie uchwalili budżet na kolejny rok. Dokument trafi teraz do Senatu, gdzie odbędzie się debata nad poprawkami.",
                "https://pap.pl/1",
            ),
        ],
    )

    summarizer = DeterministicSummarizer()
    content = summarizer.summarize_cluster(cluster)
    assert content.title == "Sejm przyjął ustawę budżetową na 2027 rok"
    assert "Posłowie uchwalili budżet" in content.what_happened
    assert content.why_it_matters is None


def test_get_summarizer_activation_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(var, raising=False)

    assert isinstance(get_summarizer(use_llm=False), DeterministicSummarizer)

    with pytest.raises(ValueError):
        get_summarizer(use_llm=True)

    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    assert isinstance(get_summarizer(use_llm=False), OpenAICompatibleSummarizer)


def test_build_edition_from_articles_validates_pydantic_contract() -> None:
    articles = [
        _make_article(
            "PAP",
            "Gospodarka",
            "agencja",
            "GUS podał wstępny odczyt inflacji za grudzień 2026 roku",
            "Według szybkiego szacunku GUS ceny w grudniu wzrosły o 2,6 proc. rok do roku.",
            "https://www.pap.pl/inflacja",
        ),
        _make_article(
            "Bankier.pl",
            "Gospodarka",
            "branzowe",
            "Szybki odczyt inflacji GUS za grudzień 2026 roku",
            "Główny Urząd Statystyczny opublikował wstępny odczyt inflacji CPI za grudzień.",
            "https://www.bankier.pl/inflacja",
        ),
    ]

    edition = build_edition_from_articles(
        articles=articles,
        summarizer=DeterministicSummarizer(),
        threshold=0.32,
        min_cards=6,
        max_cards=12,
        now=datetime(2026, 12, 30, 6, 0, tzinfo=timezone(timedelta(hours=1))),
    )

    assert edition.edition_date == "2026-12-30"
    assert edition.next_edition_at.startswith("2026-12-31T07:00:00")
    assert edition.mode == "deterministic"
    assert len(edition.cards) == 1
    card = edition.cards[0]
    assert card.source_count == 2
    assert card.why_it_matters is None
    assert {s.url for s in card.sources} == {
        "https://www.pap.pl/inflacja",
        "https://www.bankier.pl/inflacja",
    }


def test_sources_yaml_and_latest_json_are_valid() -> None:
    sources = load_sources(SOURCES_PATH)
    assert 35 <= len(sources) <= 42
    assert {s.category for s in sources} == {"Polska", "Świat", "Gospodarka", "Tech"}
    assert {s.profile for s in sources} == {
        "agencja",
        "centrum",
        "liberalne",
        "konserwatywne",
        "branzowe",
    }

    mock_data = json.loads(DEFAULT_OUTPUT_PATH.read_text(encoding="utf-8"))
    edition = Edition.model_validate(mock_data)
    assert edition.mode == "deterministic"
    assert 1 <= len(edition.cards) <= 12
    assert all(card.why_it_matters is None for card in edition.cards)
    assert all(card.source_count == len(card.sources) for card in edition.cards)


def test_fetch_all_articles_continues_when_single_feed_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    failing_source = SourceConfig(
        name="Niedostępne źródło",
        category="Polska",
        profile="centrum",
        rss_url="https://broken.example.com/rss.xml",
    )
    working_source = SourceConfig(
        name="Działające źródło",
        category="Tech",
        profile="branzowe",
        rss_url="https://working.example.com/rss.xml",
    )
    expected_article = _make_article(
        "Działające źródło",
        "Tech",
        "branzowe",
        "Nowa wersja biblioteki Python wydana",
        "Wydano stabilną wersję poprawiającą wydajność parsera.",
        "https://working.example.com/article-1",
    )

    def fake_fetch(source: SourceConfig, cutoff_utc, client, now_utc=None):
        if source.name == failing_source.name:
            raise httpx.ConnectError("Connection refused")
        return [expected_article]

    monkeypatch.setattr(build_edition, "fetch_feed_articles", fake_fetch)

    result = fetch_all_articles([failing_source, working_source], lookback_hours=24)
    assert len(result) == 1
    assert result[0].source_name == "Działające źródło"
    assert result[0].url == "https://working.example.com/article-1"
