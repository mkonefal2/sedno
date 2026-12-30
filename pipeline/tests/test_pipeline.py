"""Testy jednostkowe pipeline'u Sedno."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

PIPELINE_DIR = Path(__file__).resolve().parent.parent
if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))

from build_edition import (  # noqa: E402
    build_edition_from_articles,
    clean_text,
    cluster_articles,
    fetch_all_articles,
    load_sources,
    select_top_clusters,
)
from config import DEFAULT_OUTPUT_PATH, SOURCES_PATH  # noqa: E402
from models import ArticleCluster, Edition, RawArticle, SourceConfig  # noqa: E402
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
    assert clean_text(lead, is_title=False) == "Rząd przyjął projekt ustawy o sieciach energetycznych."


def test_truncate_sentences_caps_at_three_sentences() -> None:
    text = (
        "Pierwsze zdanie o faktach. Drugie zdanie dodaje kontekst. "
        "Trzecie zdanie podsumowuje dane. Czwarte zdanie nie powinno się zmieścić."
    )
    result = truncate_sentences(text, max_sentences=3, max_chars=420)
    assert "Trzecie zdanie" in result
    assert "Czwarte zdanie" not in result


def test_cluster_articles_groups_same_story_and_deduplicates_source() -> None:
    articles = [
        _make_article(
            "PAP",
            "Polska",
            "agencja",
            "Ustawa budżetowa na 2027 rok trafiła do podpisu prezydenta",
            "Kancelaria Sejmu przekazała ustawę budżetową na 2027 rok do Pałacu Prezydenckiego.",
            "https://www.pap.pl/1",
        ),
        _make_article(
            "RMF24",
            "Polska",
            "centrum",
            "Ustawa budżetowa na 2027 rok na biurku prezydenta",
            "Ustawa budżetowa została wysłana przez Kancelarię Sejmu do Pałacu Prezydenckiego.",
            "https://www.rmf24.pl/1",
        ),
        # Duplikat z tego samego źródła (RMF24) — powinien zostać zdeduplikowany w klastrze.
        _make_article(
            "RMF24",
            "Polska",
            "centrum",
            "Ustawa budżetowa na 2027 rok w Pałacu Prezydenckim",
            "Krótki wpis.",
            "https://www.rmf24.pl/2",
            hours_ago=2,
        ),
        # Niezwiązany temat z Tech.
        _make_article(
            "Niebezpiecznik",
            "Tech",
            "branzowe",
            "Krytyczna podatność w routerach biurowych wymaga aktualizacji firmware",
            "CERT Polska ostrzega przed luką umożliwiającą zdalne przejęcie urządzeń sieciowych.",
            "https://niebezpiecznik.pl/1",
        ),
    ]

    clusters = cluster_articles(articles, threshold=0.25)
    assert len(clusters) == 2

    budget_cluster = next(c for c in clusters if c.category == "Polska")
    assert budget_cluster.unique_source_count == 2
    assert len(budget_cluster.articles) == 2
    rmf_article = next(a for a in budget_cluster.articles if a.source_name == "RMF24")
    assert rmf_article.url == "https://www.rmf24.pl/1"  # dłuższy lead wygrywa


def test_select_top_clusters_uses_single_source_fallback() -> None:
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
                    f"https://example.com/{i}",
                    hours_ago=i,
                )
            ],
        )
        for i, cat in enumerate(["Świat", "Gospodarka", "Tech", "Polska", "Świat"], start=1)
    ]

    selected = select_top_clusters([multi, *singles], max_cards=4)
    assert len(selected) == 4
    assert selected[0].cluster_id == "multi-1"
    # Fallback powinien uzupełnić brakujące kategorie (Świat, Gospodarka, Tech).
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
        threshold=0.25,
        max_cards=10,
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


def test_sources_yaml_and_mock_latest_json_are_valid() -> None:
    sources = load_sources(SOURCES_PATH)
    assert 15 <= len(sources) <= 20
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
    assert 1 <= len(edition.cards) <= 10
    assert all(card.why_it_matters is None for card in edition.cards)
    assert all(card.source_count == len(card.sources) for card in edition.cards)


def test_fetch_all_articles_continues_when_single_feed_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    import build_edition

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
