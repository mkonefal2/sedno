"""Testy jednostkowe deterministycznego, dwutorowego pipeline'u Sedno."""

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
    _evaluate_warnings,
    _parse_entry_timestamp,
    build_edition_from_articles,
    build_edition_with_stats,
    classify_noise_reason,
    clean_text,
    cluster_articles,
    compute_cluster_hash,
    fetch_all_articles,
    fetch_all_articles_with_report,
    filter_noise_articles,
    load_sources,
    load_state,
    save_state,
    select_analyses,
    select_news_clusters,
    write_archive_with_retention,
)
from config import DEFAULT_OUTPUT_PATH, SOURCES_PATH  # noqa: E402
from models import (  # noqa: E402
    ArticleCluster,
    Edition,
    EditionState,
    RawArticle,
    SourceConfig,
    canonicalize_url,
    extract_outlet_domain,
)
from summarizer import DeterministicSummarizer, truncate_sentences  # noqa: E402
from validate_edition import validate_edition_data, validate_edition_file  # noqa: E402


def _make_article(
    source: str,
    category: str,
    profile: str,
    title: str,
    lead: str,
    url: str,
    hours_ago: int = 1,
    kind: str = "news",
    tier: int = 2,
) -> RawArticle:
    return RawArticle(
        source_name=source,
        category=category,  # type: ignore[arg-type]
        profile=profile,  # type: ignore[arg-type]
        kind=kind,  # type: ignore[arg-type]
        tier=tier,  # type: ignore[arg-type]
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
            tier=1,
        ),
        _make_article(
            "RMF24",
            "Polska",
            "centrum",
            "Ustawa budżetowa na 2027 rok czeka na podpis prezydenta",
            "Posłowie zakończyli prace nad budżetem państwa na 2027 rok.",
            "https://www.rmf24.pl/budzet",
            tier=2,
        ),
        _make_article(
            "CyberDefence24",
            "Tech",
            "branzowe",
            "Krytyczna podatność w routerach biurowych wymaga aktualizacji firmware",
            "CERT Polska ostrzega przed luką umożliwiającą zdalne przejęcie urządzeń sieciowych.",
            "https://cyberdefence24.pl/luka-router",
            tier=1,
        ),
    ]

    clusters = cluster_articles(articles, threshold=0.32)
    assert len(clusters) == 2

    budget_cluster = next(c for c in clusters if c.category == "Polska")
    assert budget_cluster.unique_source_count == 2
    assert budget_cluster.weighted_score == pytest.approx(2.5)  # 1.5 + 1.0


def test_cluster_articles_deduplicates_same_outlet_domain() -> None:
    articles = [
        _make_article(
            "Onet — Wiadomości",
            "Polska",
            "centrum",
            "Nowy program mieszkaniowy rządu trafił do konsultacji",
            "Ministerstwo przedstawiło szczegóły programu dopłat do kredytów i budownictwa.",
            "https://wiadomosci.onet.pl/program-1",
            tier=2,
        ),
        _make_article(
            "Onet — Biznes",
            "Gospodarka",
            "centrum",
            "Nowy program mieszkaniowy rządu w konsultacjach",
            "Krótki opis.",
            "https://biznes.onet.pl/program-2",
            hours_ago=2,
            tier=2,
        ),
        _make_article(
            "Rzeczpospolita",
            "Polska",
            "centrum",
            "Rządowy program mieszkaniowy skierowany do konsultacji",
            "Projekt nowego programu mieszkaniowego opublikowano w Rządowym Centrum Legislacji.",
            "https://www.rp.pl/program-3",
            tier=1,
        ),
    ]

    clusters = cluster_articles(articles, threshold=0.32)
    assert len(clusters) == 1
    cluster = clusters[0]
    assert cluster.unique_source_count == 2
    assert len(cluster.articles) == 2
    assert cluster.weighted_score == pytest.approx(2.5)  # rp.pl (1.5) + onet.pl (1.0)
    onet = next(a for a in cluster.articles if a.outlet_domain == "onet.pl")
    assert onet.url == "https://wiadomosci.onet.pl/program-1"


def test_tier_weights_rank_quality_sources_higher() -> None:
    two_tier1 = ArticleCluster(
        cluster_id="quality",
        category="Polska",
        articles=[
            _make_article("PAP", "Polska", "agencja", "A", "Lead A.", "https://pap.pl/1", tier=1),
            _make_article("Rp", "Polska", "centrum", "A", "Lead A.", "https://rp.pl/1", tier=1),
        ],
    )
    three_tier3 = ArticleCluster(
        cluster_id="tabloid",
        category="Polska",
        articles=[
            _make_article("T1", "Polska", "konserwatywne", "B", "Lead B.", "https://t1.pl/1", tier=3),
            _make_article("T2", "Polska", "konserwatywne", "B", "Lead B.", "https://t2.pl/1", tier=3),
            _make_article("T3", "Polska", "konserwatywne", "B", "Lead B.", "https://t3.pl/1", tier=3),
        ],
    )

    assert two_tier1.weighted_score == pytest.approx(3.0)  # 1.5 + 1.5
    assert three_tier3.weighted_score == pytest.approx(1.8)  # 0.6 * 3

    selected = select_news_clusters(
        [three_tier3, two_tier1],
        max_cards=2,
        min_per_category=2,
        max_per_category=4,
    )
    assert [c.cluster_id for c in selected] == ["quality", "tabloid"]


def test_deterministic_summarizer_picks_representative_by_tier_then_lead_length() -> None:
    cluster = ArticleCluster(
        cluster_id="rep-test",
        category="Gospodarka",
        articles=[
            _make_article(
                "Tabloid",
                "Gospodarka",
                "konserwatywne",
                "PILNE: Szokująca decyzja w sprawie stóp!!!",
                "Bardzo długi lead z portalu tier 3, który nie powinien wygrać z tier 1.",
                "https://tabloid.pl/1",
                tier=3,
            ),
            _make_article(
                "Puls Biznesu",
                "Gospodarka",
                "branzowe",
                "RPP pozostawiła stopy procentowe bez zmian",
                "Krótki lead z tier 1.",
                "https://pb.pl/1",
                tier=1,
            ),
            _make_article(
                "Rzeczpospolita",
                "Gospodarka",
                "centrum",
                "Decyzja RPP: stopy procentowe bez zmian w grudniu",
                "Rada Polityki Pieniężnej utrzymała główną stopę referencyjną NBP na dotychczasowym poziomie. Decyzja była zgodna z prognozami ekonomistów.",
                "https://rp.pl/1",
                tier=1,
            ),
        ],
    )

    summarizer = DeterministicSummarizer()
    rep = summarizer.select_representative(cluster)
    assert rep.source_name == "Rzeczpospolita"

    content = summarizer.summarize_cluster(cluster)
    assert content.title == "Decyzja RPP: stopy procentowe bez zmian w grudniu"
    assert "Rada Polityki Pieniężnej utrzymała" in content.what_happened


def test_filter_noise_articles_drops_trash_and_keeps_news() -> None:
    noisy_keywords = [
        _make_article("A", "Polska", "centrum", "Horoskop dzienny dla wszystkich znaków zodiaku", "Co czeka Cię dziś?", "https://a.pl/1"),
        _make_article("A", "Polska", "centrum", "Prognoza pogody na weekend. Gdzie przejdą burze?", "Lokalne opady.", "https://a.pl/2"),
        _make_article("A", "Polska", "centrum", "Promocje w Biedronce i Lidlu. Gazetka pełna okazji za grosze", "Taniej w dyskoncie.", "https://a.pl/3"),
        _make_article("A", "Polska", "centrum", "Quiz: czy rozpoznasz te filmy z PRL?", "Sprawdź swoją wiedzę.", "https://a.pl/4"),
        _make_article("A", "Polska", "centrum", "Aktorka na ściance nie do poznania. Internauci komentują", "Zobacz zdjęcia.", "https://a.pl/5"),
        _make_article("A", "Polska", "centrum", "Wynik meczu w III lidze. Gdzie obejrzeć transmisję?", "Mecz już dziś.", "https://a.pl/6"),
        _make_article("A", "Gospodarka", "centrum", "Artykuł sponsorowany: nowa oferta lokat bankowych", "Materiał partnera.", "https://a.pl/7"),
        _make_article("A", "Tech", "centrum", "Prosty trik na przyspieszenie telefonu. Nie uwierzysz!", "Sprawdź.", "https://a.pl/8"),
    ]
    noisy_urls = [
        _make_article("A", "Polska", "centrum", "Nowa kolekcja jesienna w sklepie", "Opis.", "https://a.pl/sponsorowane/kolekcja"),
        _make_article("A", "Gospodarka", "centrum", "Sprawdź ofertę na koniec roku", "Opis.", "https://a.pl/artykul-sponsorowany/oferta"),
        _make_article("A", "Gospodarka", "centrum", "Oferta specjalna w sklepach", "Opis.", "https://a.pl/promocje/oferta"),
        _make_article("A", "Polska", "centrum", "Jak urządzić małe mieszkanie", "Opis.", "https://a.pl/lifestyle/mieszkanie"),
        _make_article("A", "Polska", "centrum", "Co czeka Barana w tym tygodniu", "Opis.", "https://a.pl/horoskop/baran"),
        _make_article("A", "Polska", "centrum", "Temperatura spadnie w nocy", "Opis.", "https://a.pl/pogoda/warszawa"),
    ]
    empty_title = [
        _make_article("A", "Polska", "centrum", "   ", "Lead bez tytułu.", "https://a.pl/empty"),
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

    kept, reasons = filter_noise_articles([*noisy_keywords, *noisy_urls, *empty_title, *real_news])
    assert reasons["keyword"] == len(noisy_keywords)
    assert reasons["url_pattern"] == len(noisy_urls)
    assert reasons["empty_title"] == 1
    assert len(kept) == len(real_news)
    assert {a.url for a in kept} == {a.url for a in real_news}


def test_filter_noise_articles_does_not_overfilter_analysis_leads() -> None:
    analysis_ok = _make_article(
        "OSW",
        "Świat",
        "branzowe",
        "Raport o bezpieczeństwie energetycznym Europy Środkowej",
        "Artykuł sponsorowany nie powinien tego odfiltrować, bo to tylko wzmianka w leadzie analizy.",
        "https://www.osw.waw.pl/analiza-energetyka",
        kind="analysis",
        tier=1,
    )
    analysis_bad_url = _make_article(
        "Portal",
        "Gospodarka",
        "branzowe",
        "Neutralny tytuł analizy",
        "Normalny lead.",
        "https://portal.pl/sponsorowane/raport",
        kind="analysis",
        tier=1,
    )
    analysis_bad_title = _make_article(
        "Portal",
        "Gospodarka",
        "branzowe",
        "Materiał partnera: ranking funduszy",
        "Normalny lead.",
        "https://portal.pl/ranking",
        kind="analysis",
        tier=1,
    )

    assert classify_noise_reason(analysis_ok) is None
    assert classify_noise_reason(analysis_bad_url) == "url_pattern"
    assert classify_noise_reason(analysis_bad_title) == "keyword"


def test_fetch_all_articles_skips_disabled_and_reports_403_and_bad_xml() -> None:
    requested_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        requested_urls.append(url)
        if "blocked.example.pl" in url:
            return httpx.Response(403, text="Forbidden")
        if "badxml.example.pl" in url:
            return httpx.Response(
                200,
                headers={"content-type": "application/xml"},
                text="<rss><channel><broken",
            )
        rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><title>OK</title>
        <item>
          <title>Nowe dane o eksporcie</title>
          <link>https://ok.example.pl/eksport</link>
          <description>Eksport wzrósł w IV kwartale.</description>
        </item>
        </channel></rss>"""
        return httpx.Response(
            200, headers={"content-type": "application/rss+xml"}, text=rss_xml
        )

    sources = [
        SourceConfig(
            name="Wyłączone",
            category="Tech",
            profile="branzowe",
            kind="analysis",
            tier=1,
            rss_url="https://disabled.example.pl/rss.xml",
            enabled=False,
        ),
        SourceConfig(
            name="Zablokowane 403",
            category="Gospodarka",
            profile="branzowe",
            kind="analysis",
            tier=1,
            rss_url="https://blocked.example.pl/rss.xml",
        ),
        SourceConfig(
            name="Zepsuty XML",
            category="Tech",
            profile="branzowe",
            kind="news",
            tier=2,
            rss_url="https://badxml.example.pl/rss.xml",
        ),
        SourceConfig(
            name="Działające",
            category="Gospodarka",
            profile="centrum",
            kind="news",
            tier=1,
            rss_url="https://ok.example.pl/rss.xml",
        ),
    ]

    report = fetch_all_articles_with_report(
        sources, lookback_hours=48, transport=httpx.MockTransport(handler)
    )
    assert "https://disabled.example.pl/rss.xml" not in requested_urls
    assert report.disabled_feeds == ["Wyłączone"]
    assert report.ok_feeds == 1
    assert len(report.failed_feeds) == 2
    assert any("HTTP 403" in reason for _, reason in report.failed_feeds)
    assert any("XML" in reason for _, reason in report.failed_feeds)
    assert len(report.articles) == 1
    assert report.articles[0].source_name == "Działające"


def test_parse_entry_timestamp_handles_iso_rfc2822_and_missing_date() -> None:
    fallback = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)

    dt_iso, used_fb = _parse_entry_timestamp(
        {"published": "2026-12-29T18:30:00Z"}, fallback_utc=fallback
    )
    assert used_fb is False
    assert dt_iso == datetime(2026, 12, 29, 18, 30, tzinfo=timezone.utc)

    dt_rfc, used_fb2 = _parse_entry_timestamp(
        {"published": "Mon, 28 Dec 2026 13:00:00 +0100"}, fallback_utc=fallback
    )
    assert used_fb2 is False
    assert dt_rfc == datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)

    dt_missing, used_fb3 = _parse_entry_timestamp({}, fallback_utc=fallback)
    assert used_fb3 is True
    assert dt_missing == fallback


def test_build_edition_enforces_freshness_window() -> None:
    now = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
    fresh_news = _make_article(
        "PAP", "Polska", "agencja", "Świeży komunikat rządu", "Lead.", "https://pap.pl/fresh", hours_ago=10, tier=1
    )
    stale_news = _make_article(
        "Rp", "Polska", "centrum", "Stary artykuł sprzed trzech dni", "Lead.", "https://rp.pl/stale", hours_ago=80, tier=1
    )
    fresh_analysis = _make_article(
        "OSW", "Świat", "branzowe", "Świeża analiza OSW", "Lead.", "https://www.osw.waw.pl/fresh", hours_ago=40, kind="analysis", tier=1
    )
    stale_analysis = _make_article(
        "PISM", "Świat", "branzowe", "Stara analiza PISM", "Lead.", "https://pism.pl/stale", hours_ago=96, kind="analysis", tier=1
    )

    edition, stats, _ = build_edition_with_stats(
        articles=[
            fresh_news.model_copy(update={"published_at": now - timedelta(hours=10)}),
            stale_news.model_copy(update={"published_at": now - timedelta(hours=80)}),
            fresh_analysis.model_copy(update={"published_at": now - timedelta(hours=40)}),
            stale_analysis.model_copy(update={"published_at": now - timedelta(hours=96)}),
        ],
        lookback_hours=48,
        now=now,
    )
    assert stats.filtered_stale == 2
    assert len(edition.cards) == 1
    assert edition.cards[0].title == "Świeży komunikat rządu"
    assert len(edition.analyses) == 1
    assert edition.analyses[0].title == "Świeża analiza OSW"


def test_select_news_clusters_guarantees_category_quotas_including_tech_and_caps_at_4() -> None:
    def _multi(idx: int, category: str, tier: int = 1) -> ArticleCluster:
        return ArticleCluster(
            cluster_id=f"m-{category}-{idx}",
            category=category,  # type: ignore[arg-type]
            articles=[
                _make_article(
                    f"Red {s}",
                    category,
                    "centrum",
                    f"News {category} {idx}",
                    f"Opis {idx}.",
                    f"https://red{s}.pl/{idx}",
                    hours_ago=idx,
                    tier=tier,
                )
                for s in range(3)
            ],
        )

    def _single(idx: int, category: str, tier: int) -> ArticleCluster:
        return ArticleCluster(
            cluster_id=f"s-{category}-{idx}-t{tier}",
            category=category,  # type: ignore[arg-type]
            articles=[
                _make_article(
                    f"Solo {idx}",
                    category,
                    "branzowe",
                    f"Solo {category} {idx}",
                    f"Opis solo {idx}.",
                    f"https://solo{idx}{tier}.pl/1",
                    hours_ago=idx,
                    tier=tier,
                )
            ],
        )

    clusters = [
        *[_multi(i, "Polska", tier=1) for i in range(6)],
        *[_multi(i, "Świat", tier=1) for i in range(5)],
        *[_multi(i, "Gospodarka", tier=1) for i in range(5)],
        # W Tech tylko 1 klaster wieloźródłowy + 1 jakościowy tier=2 + 1 tabloidowy tier=3.
        _multi(0, "Tech", tier=2),
        _single(1, "Tech", tier=2),
        _single(2, "Tech", tier=3),
    ]

    selected = select_news_clusters(
        clusters, max_cards=12, min_per_category=2, max_per_category=4
    )
    assert len(selected) == 12

    counts = {cat: sum(1 for c in selected if c.category == cat) for cat in ("Polska", "Świat", "Gospodarka", "Tech")}
    assert counts["Tech"] == 2
    assert all(2 <= cnt <= 4 for cnt in counts.values())
    # Jednoźródłowy tier=3 w Tech nie może wejść.
    assert "s-Tech-2-t3" not in {c.cluster_id for c in selected}
    assert "s-Tech-1-t2" in {c.cluster_id for c in selected}


def test_select_analyses_sorts_by_tier_then_recency_and_limits_one_per_source() -> None:
    articles = [
        _make_article("OSW", "Świat", "branzowe", "OSW starsza", "Lead.", "https://www.osw.waw.pl/1", hours_ago=4, kind="analysis", tier=1),
        _make_article("OSW", "Świat", "branzowe", "OSW nowsza", "Lead.", "https://www.osw.waw.pl/2", hours_ago=1, kind="analysis", tier=1),
        _make_article("PISM", "Świat", "branzowe", "PISM", "Lead.", "https://pism.pl/1", hours_ago=2, kind="analysis", tier=1),
        _make_article("Sekurak", "Tech", "branzowe", "Sekurak", "Lead.", "https://sekurak.pl/1", hours_ago=3, kind="analysis", tier=1),
        _make_article("OKO.press", "Polska", "liberalne", "OKO", "Lead.", "https://oko.press/1", hours_ago=5, kind="analysis", tier=1),
        _make_article("300Gospodarka", "Gospodarka", "branzowe", "300G", "Lead.", "https://300gospodarka.pl/1", hours_ago=6, kind="analysis", tier=1),
        _make_article("Blog T2", "Tech", "branzowe", "T2 najnowszy", "Lead.", "https://blogt2.pl/1", hours_ago=0, kind="analysis", tier=2),
    ]

    selected = select_analyses(articles, max_items=4)
    assert len(selected) == 4
    # Najpierw tier 1 po świeżości; OSW pojawia się tylko raz (nowszy wpis).
    assert [a.url for a in selected] == [
        "https://www.osw.waw.pl/2",
        "https://pism.pl/1",
        "https://sekurak.pl/1",
        "https://oko.press/1",
    ]


def test_build_edition_with_stats_produces_two_tracks_without_why_it_matters() -> None:
    articles = [
        _make_article(
            "PAP",
            "Gospodarka",
            "agencja",
            "GUS podał wstępny odczyt inflacji za grudzień 2026 roku",
            "Według szybkiego szacunku GUS ceny w grudniu wzrosły o 2,6 proc. rok do roku.",
            "https://www.pap.pl/inflacja",
            kind="news",
            tier=1,
        ),
        _make_article(
            "Bankier.pl",
            "Gospodarka",
            "branzowe",
            "Szybki odczyt inflacji GUS za grudzień 2026 roku",
            "Główny Urząd Statystyczny opublikował wstępny odczyt inflacji CPI za grudzień.",
            "https://www.bankier.pl/inflacja",
            kind="news",
            tier=2,
        ),
        _make_article(
            "OSW",
            "Świat",
            "branzowe",
            "Analiza sytuacji energetycznej w regionie",
            "Ośrodek Studiów Wschodnich podsumowuje zmiany na rynku przesyłu gazu.",
            "https://www.osw.waw.pl/analiza-1",
            kind="analysis",
            tier=1,
        ),
    ]

    edition, stats, _ = build_edition_with_stats(
        articles=articles,
        threshold=0.32,
        max_cards=12,
        min_per_category=2,
        max_per_category=4,
        max_analyses=4,
        now=datetime(2026, 12, 30, 6, 0, tzinfo=timezone(timedelta(hours=1))),
        total_feeds=2,
        ok_feeds=2,
    )

    assert edition.edition_date == "2026-12-30"
    assert edition.next_edition_at.startswith("2026-12-31T07:00:00")
    assert edition.mode == "deterministic"
    assert len(edition.cards) == 1
    assert len(edition.analyses) == 1
    assert stats.news_articles == 2
    assert stats.analysis_articles == 1
    assert stats.selected_cards == 1
    assert stats.selected_analyses == 1

    dumped = edition.model_dump()
    assert "why_it_matters" not in dumped["cards"][0]
    assert edition.cards[0].title == "GUS podał wstępny odczyt inflacji za grudzień 2026 roku"
    assert edition.cards[0].source_count == 2
    assert edition.analyses[0].source_name == "OSW"

    # Kompatybilny wrapper
    edition2 = build_edition_from_articles(articles=articles, threshold=0.32)
    assert len(edition2.cards) == 1
    assert len(edition2.analyses) == 1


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
    assert {s.kind for s in sources} == {"news", "analysis"}
    assert {s.tier for s in sources} == {1, 2, 3}

    mock_data = json.loads(DEFAULT_OUTPUT_PATH.read_text(encoding="utf-8"))
    edition = Edition.model_validate(mock_data)
    assert edition.mode == "deterministic"
    assert 1 <= len(edition.cards) <= 12
    assert len(edition.analyses) <= 4
    assert all(card.source_count == len(card.sources) for card in edition.cards)
    assert all("why_it_matters" not in c for c in mock_data["cards"])


def test_fetch_all_articles_continues_when_single_feed_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    failing_source = SourceConfig(
        name="Niedostępne źródło",
        category="Polska",
        profile="centrum",
        kind="news",
        tier=2,
        rss_url="https://broken.example.com/rss.xml",
    )
    working_source = SourceConfig(
        name="Działające źródło",
        category="Tech",
        profile="branzowe",
        kind="analysis",
        tier=1,
        rss_url="https://working.example.com/rss.xml",
    )
    expected_article = _make_article(
        "Działające źródło",
        "Tech",
        "branzowe",
        "Nowa wersja biblioteki Python wydana",
        "Wydano stabilną wersję poprawiającą wydajność parsera.",
        "https://working.example.com/article-1",
        kind="analysis",
        tier=1,
    )

    def fake_fetch(source: SourceConfig, cutoff_utc, client, now_utc=None):
        if source.name == failing_source.name:
            raise httpx.ConnectError("Connection refused")
        return [expected_article]

    monkeypatch.setattr(build_edition, "fetch_feed_articles", fake_fetch)

    result = fetch_all_articles([failing_source, working_source], lookback_hours=24)
    assert len(result) == 1
    assert result[0].source_name == "Działające źródło"
    assert result[0].kind == "analysis"
    assert result[0].tier == 1


def test_state_persistence_and_repeat_penalty(tmp_path: Path) -> None:
    assert (
        canonicalize_url("https://www.RP.pl/kraj/art?utm_source=rss&fbclid=123#top")
        == "https://rp.pl/kraj/art"
    )

    repeated_cluster = ArticleCluster(
        cluster_id="powtorka",
        category="Polska",
        articles=[
            _make_article("PAP", "Polska", "agencja", "Stary temat", "Lead.", "https://pap.pl/old?utm_source=rss", tier=1),
            _make_article("Rp", "Polska", "centrum", "Stary temat", "Lead.", "https://rp.pl/old", tier=1),
        ],
    )
    fresh_cluster = ArticleCluster(
        cluster_id="swiezy",
        category="Polska",
        articles=[
            _make_article("RMF24", "Polska", "centrum", "Nowy temat", "Lead.", "https://rmf24.pl/new", tier=2),
            _make_article("TVN24", "Polska", "liberalne", "Nowy temat", "Lead.", "https://tvn24.pl/new", tier=2),
        ],
    )

    # Zapis i odczyt state.json
    state_path = tmp_path / "state.json"
    edition = build_edition_from_articles(
        articles=[
            _make_article("OSW", "Świat", "branzowe", "Analiza dnia pierwsza", "Opis analizy energetycznej dla Europy.", "https://osw.waw.pl/a1", kind="analysis", tier=1),
            *repeated_cluster.articles,
        ],
        threshold=0.32,
    )
    saved = save_state(state_path, edition, [repeated_cluster])
    loaded = load_state(state_path)
    assert loaded is not None
    assert loaded.cluster_hashes == [compute_cluster_hash(repeated_cluster)]
    assert "https://pap.pl/old" in loaded.canonical_urls
    assert saved.analysis_urls == ["https://osw.waw.pl/a1"]

    # Świeży klaster (2.0) wygrywa z powtórką (3.0 * 0.45 = 1.35)
    selected = select_news_clusters(
        [repeated_cluster, fresh_cluster],
        max_cards=2,
        min_per_category=2,
        max_per_category=4,
        prev_state=loaded,
        repeat_penalty=0.45,
    )
    assert [c.cluster_id for c in selected] == ["swiezy", "powtorka"]

    # W analizach świeży artykuł wyprzedza powtórkę nawet z tego samego tieru.
    old_analysis = _make_article("OSW", "Świat", "branzowe", "Stara analiza", "Lead.", "https://osw.waw.pl/a1", hours_ago=0, kind="analysis", tier=1)
    new_analysis = _make_article("PISM", "Świat", "branzowe", "Nowa analiza", "Lead.", "https://pism.pl/a2", hours_ago=5, kind="analysis", tier=1)
    picked_analyses = select_analyses([old_analysis, new_analysis], max_items=2, prev_state=loaded)
    assert [a.url for a in picked_analyses] == ["https://pism.pl/a2", "https://osw.waw.pl/a1"]


def test_archive_retention_keeps_only_newest_n(tmp_path: Path) -> None:
    archive_dir = tmp_path / "editions"
    base_edition = Edition.model_validate(
        {
            "edition_date": "2026-12-28",
            "generated_at": "2026-12-28T06:00:00+01:00",
            "next_edition_at": "2026-12-29T07:00:00+01:00",
            "mode": "deterministic",
            "cards": [],
            "analyses": [],
        }
    )

    for day in ("2026-12-27", "2026-12-28", "2026-12-29", "2026-12-30"):
        ed = base_edition.model_copy(update={"edition_date": day})
        _, removed = write_archive_with_retention(ed, archive_dir, retention=2)

    remaining = sorted(p.name for p in archive_dir.glob("*.json"))
    assert remaining == ["2026-12-29.json", "2026-12-30.json"]
    assert len(removed) == 1
    assert removed[0].name == "2026-12-28.json"


def test_ci_mode_error_classification_and_fallback_url() -> None:
    calls: list[str] = []
    ok_rss = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>OK</title>
    <item>
      <title>Komunikat z fallbacku</title>
      <link>https://fb.example.pl/news</link>
      <description>Treść komunikatu z kanału zapasowego.</description>
    </item></channel></rss>"""

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls.append(url)
        if "timeout.example.pl" in url:
            raise httpx.ReadTimeout("timeout")
        if "403.example.pl" in url:
            return httpx.Response(403)
        if "503.example.pl" in url:
            return httpx.Response(503)
        if "empty.example.pl" in url:
            return httpx.Response(200, text="<rss version='2.0'><channel><title>Empty</title></channel></rss>")
        if "badxml.example.pl" in url:
            return httpx.Response(200, text="<rss><broken")
        if "primary.example.pl" in url:
            return httpx.Response(500)
        return httpx.Response(200, text=ok_rss)

    sources = [
        SourceConfig(name="CI Skip", category="Polska", profile="centrum", kind="news", tier=2, rss_url="https://skip.example.pl/rss", ci_enabled=False),
        SourceConfig(name="Timeout", category="Polska", profile="centrum", kind="news", tier=1, rss_url="https://timeout.example.pl/rss"),
        SourceConfig(name="E403", category="Polska", profile="centrum", kind="news", tier=2, rss_url="https://403.example.pl/rss"),
        SourceConfig(name="E503", category="Świat", profile="centrum", kind="news", tier=2, rss_url="https://503.example.pl/rss"),
        SourceConfig(name="Empty", category="Tech", profile="branzowe", kind="analysis", tier=1, rss_url="https://empty.example.pl/rss"),
        SourceConfig(name="BadXML", category="Tech", profile="branzowe", kind="news", tier=2, rss_url="https://badxml.example.pl/rss"),
        SourceConfig(
            name="WithFallback",
            category="Gospodarka",
            profile="agencja",
            kind="news",
            tier=1,
            rss_url="https://primary.example.pl/rss",
            fallback_rss_url="https://fb.example.pl/rss",
        ),
    ]

    report = fetch_all_articles_with_report(
        sources, lookback_hours=48, transport=httpx.MockTransport(handler), ci_mode=True
    )
    assert "https://skip.example.pl/rss" not in calls
    assert report.disabled_feeds == ["CI Skip"]
    assert report.ok_feeds == 1
    assert report.tier1_total == 3
    assert report.tier1_ok == 1
    assert report.failed_by_type["timeout"] == 1
    assert report.failed_by_type["http_4xx"] == 1
    assert report.failed_by_type["http_5xx"] == 1
    assert report.failed_by_type["empty_feed"] == 1
    assert report.failed_by_type["invalid_xml"] == 1
    assert len(report.articles) == 1
    assert report.articles[0].source_name == "WithFallback"


def test_evaluate_warnings_flags_tier1_drop_and_empty_tracks() -> None:
    warnings = _evaluate_warnings(
        tier1_total=10, tier1_ok=6, selected_cards=0, selected_analyses=0
    )
    assert len(warnings) == 3
    assert any("tier 1" in w.lower() for w in warnings)
    assert any("tor 1" in w.lower() for w in warnings)
    assert any("tor 2" in w.lower() for w in warnings)

    assert _evaluate_warnings(tier1_total=10, tier1_ok=9, selected_cards=12, selected_analyses=4) == []


def test_validate_edition_quality_gate() -> None:
    assert validate_edition_file(DEFAULT_OUTPUT_PATH) == []

    bad_data = {
        "edition_date": "2026-12-30",
        "generated_at": "2026-12-30T10:00:00+01:00",
        "next_edition_at": "2026-12-31T07:00:00+01:00",
        "mode": "deterministic",
        "cards": [
            {
                "id": "card-1",
                "category": "Polska",
                "title": "Tytuł z encją &quot;test&quot;",
                "what_happened": "Za krótki",
                "why_it_matters": "Stare pole",
                "source_count": 1,
                "sources": [
                    {
                        "name": "PAP",
                        "profile": "agencja",
                        "original_title": "Nagłówek &#8222;cytat&#8221;",
                        "url": "https://pap.pl/1",
                    }
                ],
            }
        ],
        "analyses": [],
    }
    errors = validate_edition_data(bad_data, min_cards=6, min_analyses=1)
    assert any("za mało kart" in e for e in errors)
    assert any("za mało analiz" in e for e in errors)
    assert any("why_it_matters" in e for e in errors)
    assert any("encję HTML" in e for e in errors)
    assert any("zbyt krótki" in e for e in errors)
