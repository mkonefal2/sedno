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
    build_sources_registry,
    classify_noise_reason,
    clean_text,
    cluster_articles,
    compute_cluster_hash,
    fetch_all_articles,
    fetch_all_articles_with_report,
    filter_noise_articles,
    load_sources,
    load_state,
    refine_category,
    save_state,
    select_analyses,
    select_news_clusters,
    write_archive_with_retention,
)
from config import DEFAULT_OUTPUT_PATH, PROFILE_PRIORITY, SOURCES_PATH  # noqa: E402
from models import (  # noqa: E402
    ArticleCluster,
    Edition,
    EditionState,
    RawArticle,
    SourceConfig,
    canonicalize_url,
    extract_outlet_domain,
)
from summarizer import (  # noqa: E402
    DeterministicSummarizer,
    title_clickbait_penalty,
    truncate_sentences,
)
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
    publisher_group: str = "",
) -> RawArticle:
    return RawArticle(
        source_name=source,
        category=category,  # type: ignore[arg-type]
        profile=profile,  # type: ignore[arg-type]
        kind=kind,  # type: ignore[arg-type]
        tier=tier,  # type: ignore[arg-type]
        publisher_group=publisher_group,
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
            "Rzeczpospolita",
            "Polska",
            "dziennik",
            "Sejm uchwalił budżet na 2027 rok. Ustawa trafi do prezydenta",
            "Projekt budżetu państwa został przyjęty przez posłów i czeka na decyzję prezydenta.",
            "https://www.rp.pl/budzet",
            tier=1,
            publisher_group="Gremi Media",
        ),
        _make_article(
            "RMF24",
            "Polska",
            "nadawca",
            "Ustawa budżetowa na 2027 rok czeka na podpis prezydenta",
            "Posłowie zakończyli prace nad budżetem państwa na 2027 rok.",
            "https://www.rmf24.pl/budzet",
            tier=2,
            publisher_group="Grupa RMF",
        ),
        _make_article(
            "CyberDefence24",
            "Tech",
            "branzowe",
            "Krytyczna podatność w routerach biurowych wymaga aktualizacji firmware",
            "CERT Polska ostrzega przed luką umożliwiającą zdalne przejęcie urządzeń sieciowych.",
            "https://cyberdefence24.pl/luka-router",
            tier=1,
            publisher_group="Grupa Defence24",
        ),
    ]

    clusters = cluster_articles(articles, threshold=0.32)
    assert len(clusters) == 2

    budget_cluster = next(c for c in clusters if c.category == "Polska")
    assert budget_cluster.unique_source_count == 2
    assert budget_cluster.unique_publisher_count == 2
    assert budget_cluster.weighted_score == pytest.approx(2.5)  # 1.5 + 1.0


def test_cluster_articles_deduplicates_same_outlet_domain() -> None:
    articles = [
        _make_article(
            "Onet — Wiadomości",
            "Polska",
            "portal",
            "Nowy program mieszkaniowy rządu trafił do konsultacji",
            "Ministerstwo przedstawiło szczegóły programu dopłat do kredytów i budownictwa.",
            "https://wiadomosci.onet.pl/program-1",
            tier=2,
            publisher_group="Ringier Axel Springer Polska",
        ),
        _make_article(
            "Onet — Biznes",
            "Gospodarka",
            "portal",
            "Nowy program mieszkaniowy rządu w konsultacjach",
            "Krótki opis.",
            "https://biznes.onet.pl/program-2",
            hours_ago=2,
            tier=2,
            publisher_group="Ringier Axel Springer Polska",
        ),
        _make_article(
            "Rzeczpospolita",
            "Polska",
            "dziennik",
            "Rządowy program mieszkaniowy skierowany do konsultacji",
            "Projekt nowego programu mieszkaniowego opublikowano w Rządowym Centrum Legislacji.",
            "https://www.rp.pl/program-3",
            tier=1,
            publisher_group="Gremi Media",
        ),
    ]

    clusters = cluster_articles(articles, threshold=0.32)
    assert len(clusters) == 1
    cluster = clusters[0]
    assert cluster.unique_source_count == 2
    assert cluster.unique_publisher_count == 2
    assert len(cluster.articles) == 2
    assert cluster.weighted_score == pytest.approx(2.5)  # rp.pl (1.5) + onet.pl (1.0)
    onet = next(a for a in cluster.articles if a.outlet_domain == "onet.pl")
    assert onet.url == "https://wiadomosci.onet.pl/program-1"


def test_publisher_group_deduplication_in_scoring_and_selection() -> None:
    same_group_cluster = ArticleCluster(
        cluster_id="rasp-only",
        category="Polska",
        articles=[
            _make_article(
                "Onet — Wiadomości",
                "Polska",
                "portal",
                "Temat tylko z jednej grupy",
                "Lead z Onetu.",
                "https://wiadomosci.onet.pl/rasp-1",
                tier=2,
                publisher_group="Ringier Axel Springer Polska",
            ),
            _make_article(
                "Business Insider Polska",
                "Gospodarka",
                "portal",
                "Temat tylko z jednej grupy",
                "Lead z Business Insider.",
                "https://businessinsider.com.pl/rasp-2",
                tier=2,
                publisher_group="Ringier Axel Springer Polska",
            ),
        ],
    )
    assert same_group_cluster.unique_source_count == 2
    assert same_group_cluster.unique_publisher_count == 1
    assert same_group_cluster.weighted_score == pytest.approx(1.0)

    bonnier_cluster = ArticleCluster(
        cluster_id="bonnier-only",
        category="Gospodarka",
        articles=[
            _make_article(
                "Puls Biznesu",
                "Gospodarka",
                "dziennik",
                "Wyniki spółki",
                "Lead z PB.",
                "https://www.pb.pl/bonnier-1",
                tier=1,
                publisher_group="Bonnier Business Polska",
            ),
            _make_article(
                "Bankier.pl",
                "Gospodarka",
                "branzowe",
                "Wyniki spółki",
                "Lead z Bankiera.",
                "https://www.bankier.pl/bonnier-2",
                tier=2,
                publisher_group="Bonnier Business Polska",
            ),
        ],
    )
    assert bonnier_cluster.unique_source_count == 2
    assert bonnier_cluster.unique_publisher_count == 1
    assert bonnier_cluster.weighted_score == pytest.approx(1.5)  # najlepszy tier grupy

    independent_cluster = ArticleCluster(
        cluster_id="two-publishers",
        category="Polska",
        articles=[
            _make_article(
                "RMF24",
                "Polska",
                "nadawca",
                "Niezależnie potwierdzony temat",
                "Lead 1.",
                "https://www.rmf24.pl/ind-1",
                tier=2,
                publisher_group="Grupa RMF",
            ),
            _make_article(
                "Do Rzeczy",
                "Polska",
                "portal",
                "Niezależnie potwierdzony temat",
                "Lead 2.",
                "https://dorzeczy.pl/ind-2",
                tier=2,
                publisher_group="PMPG Polskie Media",
            ),
        ],
    )
    # max_single_source_tier=1 wyklucza klaster o unique_publisher_count==1 i tier=2,
    # więc same_group_cluster nie może przejść jako wieloźródłowy.
    selected = select_news_clusters(
        [same_group_cluster, independent_cluster],
        max_cards=2,
        min_per_category=2,
        max_per_category=4,
        max_single_source_tier=1,
    )
    assert [c.cluster_id for c in selected] == ["two-publishers"]


def test_tier_weights_rank_quality_sources_higher() -> None:
    two_tier1 = ArticleCluster(
        cluster_id="quality",
        category="Polska",
        articles=[
            _make_article("DGP", "Polska", "dziennik", "Sejm uchwalił ustawę budżetową na przyszły rok", "Projekt przeszedł większością głosów koalicji rządowej.", "https://gazetaprawna.pl/1", tier=1, publisher_group="Grupa Infor PL"),
            _make_article("Rp", "Polska", "dziennik", "Ustawa budżetowa przyjęta przez posłów", "Teraz dokument trafi do dalszych prac w Senacie.", "https://rp.pl/1", tier=1, publisher_group="Gremi Media"),
        ],
    )
    three_tier3 = ArticleCluster(
        cluster_id="tabloid",
        category="Polska",
        articles=[
            _make_article("T1", "Polska", "portal", "Gminne inwestycje drogowe ruszają wiosną", "Samorządy podpisały umowy z wykonawcami asfaltu.", "https://t1.pl/1", tier=3, publisher_group="G1"),
            _make_article("T2", "Polska", "portal", "Nowe inwestycje drogowe w powiatach od kwietnia", "Zaplanowano modernizację kilkunastu kilometrów tras.", "https://t2.pl/1", tier=3, publisher_group="G2"),
            _make_article("T3", "Polska", "portal", "Modernizacja dróg lokalnych uzyskała finansowanie", "Pierwsze przetargi zakończą się jeszcze w marcu.", "https://t3.pl/1", tier=3, publisher_group="G3"),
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
                "portal",
                "PILNE: Szokująca decyzja w sprawie stóp!!!",
                "Bardzo długi lead z portalu tier 3, który nie powinien wygrać z tier 1.",
                "https://tabloid.pl/1",
                tier=3,
            ),
            _make_article(
                "Puls Biznesu",
                "Gospodarka",
                "dziennik",
                "RPP pozostawiła stopy procentowe bez zmian",
                "Krótki lead z tier 1.",
                "https://pb.pl/1",
                tier=1,
            ),
            _make_article(
                "Rzeczpospolita",
                "Gospodarka",
                "dziennik",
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
        _make_article("A", "Polska", "portal", "Horoskop dzienny dla wszystkich znaków zodiaku", "Co czeka Cię dziś?", "https://a.pl/1"),
        _make_article("A", "Polska", "portal", "Prognoza pogody na weekend. Gdzie przejdą burze?", "Lokalne opady.", "https://a.pl/2"),
        _make_article("A", "Polska", "portal", "Promocje w Biedronce i Lidlu. Gazetka pełna okazji za grosze", "Taniej w dyskoncie.", "https://a.pl/3"),
        _make_article("A", "Polska", "portal", "Quiz: czy rozpoznasz te filmy z PRL?", "Sprawdź swoją wiedzę.", "https://a.pl/4"),
        _make_article("A", "Polska", "portal", "Aktorka na ściance nie do poznania. Internauci komentują", "Zobacz zdjęcia.", "https://a.pl/5"),
        _make_article("A", "Polska", "portal", "Wynik meczu w III lidze. Gdzie obejrzeć transmisję?", "Mecz już dziś.", "https://a.pl/6"),
        _make_article("A", "Gospodarka", "portal", "Artykuł sponsorowany: nowa oferta lokat bankowych", "Materiał partnera.", "https://a.pl/7"),
        _make_article("A", "Tech", "portal", "Prosty trik na przyspieszenie telefonu. Nie uwierzysz!", "Sprawdź.", "https://a.pl/8"),
    ]
    noisy_urls = [
        _make_article("A", "Polska", "portal", "Nowa kolekcja jesienna w sklepie", "Opis.", "https://a.pl/sponsorowane/kolekcja"),
        _make_article("A", "Gospodarka", "portal", "Sprawdź ofertę na koniec roku", "Opis.", "https://a.pl/artykul-sponsorowany/oferta"),
        _make_article("A", "Gospodarka", "portal", "Oferta specjalna w sklepach", "Opis.", "https://a.pl/promocje/oferta"),
        _make_article("A", "Polska", "portal", "Jak urządzić małe mieszkanie", "Opis.", "https://a.pl/lifestyle/mieszkanie"),
        _make_article("A", "Polska", "portal", "Co czeka Barana w tym tygodniu", "Opis.", "https://a.pl/horoskop/baran"),
        _make_article("A", "Polska", "portal", "Temperatura spadnie w nocy", "Opis.", "https://a.pl/pogoda/warszawa"),
    ]
    empty_title = [
        _make_article("A", "Polska", "portal", "   ", "Lead bez tytułu.", "https://a.pl/empty"),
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
            "dziennik",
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
        "think_tank",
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
            profile="think_tank",
            kind="analysis",
            tier=1,
            publisher_group="Grupa A",
            rss_url="https://disabled.example.pl/rss.xml",
            enabled=False,
        ),
        SourceConfig(
            name="Zablokowane 403",
            category="Gospodarka",
            profile="think_tank",
            kind="analysis",
            tier=1,
            publisher_group="Grupa B",
            rss_url="https://blocked.example.pl/rss.xml",
        ),
        SourceConfig(
            name="Zepsuty XML",
            category="Tech",
            profile="branzowe",
            kind="news",
            tier=2,
            publisher_group="Grupa C",
            rss_url="https://badxml.example.pl/rss.xml",
        ),
        SourceConfig(
            name="Działające",
            category="Gospodarka",
            profile="dziennik",
            kind="news",
            tier=1,
            publisher_group="Grupa D",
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
    assert report.articles[0].publisher_group == "Grupa D"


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
        "DGP", "Polska", "dziennik", "Świeży komunikat rządu", "Lead.", "https://gazetaprawna.pl/fresh", hours_ago=10, tier=1
    )
    stale_news = _make_article(
        "Rp", "Polska", "dziennik", "Stary artykuł sprzed trzech dni", "Lead.", "https://rp.pl/stale", hours_ago=80, tier=1
    )
    fresh_analysis = _make_article(
        "OSW", "Świat", "think_tank", "Świeża analiza OSW", "Lead.", "https://www.osw.waw.pl/fresh", hours_ago=40, kind="analysis", tier=1
    )
    stale_analysis = _make_article(
        "PISM", "Świat", "think_tank", "Stara analiza PISM", "Lead.", "https://pism.pl/stale", hours_ago=96, kind="analysis", tier=1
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
    distinct_topics = [
        ("Parlament przyjął nowelizację ordynacji wyborczej", "Zmiany mają obowiązywać od kolejnych wyborów."),
        ("Trybunał wydał orzeczenie w sprawie podatków lokalnych", "Samorządy analizują skutki finansowe wyroku."),
        ("Rząd ogłosił reformę finansowania szpitali powiatowych", "Nowe kontrakty wejdą w życie w trzecim kwartale."),
        ("Ministerstwo edukacji zmienia podstawę programową", "Konsultacje społeczne potrwają do końca miesiąca."),
        ("Kolej uruchamia dodatkowe połączenia regionalne", "Rozkład jazdy obejmuje nowe trasy aglomeracyjne."),
        ("Polska straż graniczna wzmacnia monitoring elektroniczny", "Zainstalowano kolejne kamery termowizyjne."),
    ]

    def _multi(idx: int, category: str, tier: int = 1) -> ArticleCluster:
        topic_title, topic_lead = distinct_topics[idx % len(distinct_topics)]
        return ArticleCluster(
            cluster_id=f"m-{category}-{idx}",
            category=category,  # type: ignore[arg-type]
            articles=[
                _make_article(
                    f"Red {s}",
                    category,
                    "portal",
                    topic_title,
                    topic_lead,
                    f"https://red{s}.pl/{category}/{idx}",
                    hours_ago=idx,
                    tier=tier,
                    publisher_group=f"Pub {s}",
                )
                for s in range(3)
            ],
        )

    def _single(idx: int, category: str, tier: int) -> ArticleCluster:
        solo_topics = [
            ("Laboratorium testuje ogniwa sodowo-jonowe nowej generacji", "Pierwsze wyniki wskazują na wyższą żywotność."),
            ("Start satelity telekomunikacyjnego opóźniony o tydzień", "Inżynierowie sprawdzają moduł zasilania rakiety."),
            ("Nowy układ graficzny trafia na rynek konsumencki", "Producent deklaruje niższą temperaturę pracy."),
        ]
        topic_title, topic_lead = solo_topics[idx % len(solo_topics)]
        return ArticleCluster(
            cluster_id=f"s-{category}-{idx}-t{tier}",
            category=category,  # type: ignore[arg-type]
            articles=[
                _make_article(
                    f"Solo {idx}",
                    category,
                    "branzowe",
                    topic_title,
                    topic_lead,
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


def test_select_analyses_sorts_by_tier_then_recency_and_limits_one_per_publisher() -> None:
    articles = [
        _make_article("OSW", "Świat", "think_tank", "OSW starsza", "Lead.", "https://www.osw.waw.pl/1", hours_ago=4, kind="analysis", tier=1, publisher_group="OSW"),
        _make_article("OSW", "Świat", "think_tank", "OSW nowsza", "Lead.", "https://www.osw.waw.pl/2", hours_ago=1, kind="analysis", tier=1, publisher_group="OSW"),
        _make_article("OSW Bis", "Świat", "think_tank", "OSW ta sama grupa", "Lead.", "https://oswbis.pl/1", hours_ago=1, kind="analysis", tier=1, publisher_group="OSW"),
        _make_article("PISM", "Świat", "think_tank", "PISM", "Lead.", "https://pism.pl/1", hours_ago=2, kind="analysis", tier=1, publisher_group="PISM"),
        _make_article("Sekurak", "Tech", "think_tank", "Sekurak", "Lead.", "https://sekurak.pl/1", hours_ago=3, kind="analysis", tier=1, publisher_group="Securitum"),
        _make_article("OKO.press", "Polska", "think_tank", "OKO", "Lead.", "https://oko.press/1", hours_ago=5, kind="analysis", tier=1, publisher_group="Fundacja OKO"),
        _make_article("300Gospodarka", "Gospodarka", "think_tank", "300G", "Lead.", "https://300gospodarka.pl/1", hours_ago=6, kind="analysis", tier=1, publisher_group="300Media"),
        _make_article("Blog T2", "Tech", "branzowe", "T2 najnowszy", "Lead.", "https://blogt2.pl/1", hours_ago=0, kind="analysis", tier=2, publisher_group="Blog T2"),
    ]

    selected = select_analyses(articles, max_items=4)
    assert len(selected) == 4
    # Najpierw tier 1 po świeżości; OSW i "OSW Bis" (ta sama grupa) nie zajmują dwóch slotów.
    assert [a.url for a in selected] == [
        "https://www.osw.waw.pl/2",
        "https://pism.pl/1",
        "https://sekurak.pl/1",
        "https://oko.press/1",
    ]


def test_build_edition_with_stats_produces_two_tracks_and_registry() -> None:
    articles = [
        _make_article(
            "Dziennik Gazeta Prawna",
            "Gospodarka",
            "dziennik",
            "GUS podał wstępny odczyt inflacji za grudzień 2026 roku",
            "Według szybkiego szacunku GUS ceny w grudniu wzrosły o 2,6 proc. rok do roku.",
            "https://www.gazetaprawna.pl/inflacja",
            kind="news",
            tier=1,
            publisher_group="Grupa Infor PL",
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
            publisher_group="Bonnier Business Polska",
        ),
        _make_article(
            "OSW",
            "Świat",
            "think_tank",
            "Analiza sytuacji energetycznej w regionie",
            "Ośrodek Studiów Wschodnich podsumowuje zmiany na rynku przesyłu gazu.",
            "https://www.osw.waw.pl/analiza-1",
            kind="analysis",
            tier=1,
            publisher_group="Ośrodek Studiów Wschodnich",
        ),
    ]
    sample_sources = [
        SourceConfig(
            name="Dziennik Gazeta Prawna",
            category="Gospodarka",
            profile="dziennik",
            kind="news",
            tier=1,
            publisher_group="Grupa Infor PL",
            rss_url="https://www.gazetaprawna.pl/.feed",
        ),
        SourceConfig(
            name="Wyłączone źródło",
            category="Tech",
            profile="branzowe",
            kind="news",
            tier=2,
            publisher_group="Test",
            rss_url="https://disabled.example.pl/rss",
            enabled=False,
        ),
        SourceConfig(
            name="Gazeta.pl — Wiadomości",
            category="Polska",
            profile="portal",
            kind="news",
            tier=2,
            publisher_group="Grupa Agora",
            rss_url="https://rss.gazeta.pl/pub/rss/wiadomosci.xml",
            site_url="https://wiadomosci.gazeta.pl",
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
        sources=sample_sources,
    )

    assert edition.edition_date == "2026-12-30"
    assert edition.next_edition_at.startswith("2026-12-31T07:00:00")
    assert edition.mode == "deterministic"
    assert len(edition.cards) == 1
    assert edition.cards[0].publisher_count == 2
    assert len(edition.analyses) == 1
    assert stats.news_articles == 2
    assert stats.analysis_articles == 1
    assert stats.selected_cards == 1
    assert stats.selected_analyses == 1

    registry = build_sources_registry(sample_sources)
    assert [r.name for r in registry] == [
        "Gazeta.pl — Wiadomości",
        "Dziennik Gazeta Prawna",
    ]
    assert registry[0].url == "https://wiadomosci.gazeta.pl"
    assert registry[1].url == "https://www.gazetaprawna.pl"
    assert len(edition.sources_registry) == 2

    dumped = edition.model_dump()
    assert "why_it_matters" not in dumped["cards"][0]
    assert edition.cards[0].title == "GUS podał wstępny odczyt inflacji za grudzień 2026 roku"
    assert edition.cards[0].source_count == 2
    assert edition.cards[0].sources[0].publisher_group == "Grupa Infor PL"
    assert edition.analyses[0].source_name == "OSW"

    # Kompatybilny wrapper
    edition2 = build_edition_from_articles(articles=articles, threshold=0.32)
    assert len(edition2.cards) == 1
    assert len(edition2.analyses) == 1


def test_sources_yaml_and_latest_json_are_valid() -> None:
    sources = load_sources(SOURCES_PATH)
    assert 40 <= len(sources) <= 50
    assert {s.category for s in sources} == {"Polska", "Świat", "Gospodarka", "Tech"}
    assert {s.profile for s in sources} == {
        "dziennik",
        "nadawca",
        "portal",
        "branzowe",
        "think_tank",
    }
    assert {s.kind for s in sources} == {"news", "analysis"}
    assert all(s.publisher_group.strip() for s in sources)
    assert all("pap-mediaroom.pl" not in s.rss_url for s in sources)

    # Brak etykiet i preferencji ideologicznych w PROFILE_PRIORITY.
    assert set(PROFILE_PRIORITY.keys()) == {
        "dziennik",
        "nadawca",
        "portal",
        "branzowe",
        "think_tank",
    }
    assert PROFILE_PRIORITY["nadawca"] == PROFILE_PRIORITY["portal"]

    # Symetria tierów dla wszystkich portali ogólnoinformacyjnych.
    by_name = {s.name: s for s in sources}
    for portal_name in (
        "Do Rzeczy",
        "Niezależna.pl",
        "Onet — Wiadomości",
        "WP Wiadomości",
        "Gazeta.pl — Wiadomości",
        "Interia — Kraj",
    ):
        assert by_name[portal_name].tier == 2, f"{portal_name} powinien mieć tier=2"

    # Deutsche Welle nie może być oznaczone jako neutralna agencja prasowa.
    assert by_name["Deutsche Welle"].profile == "nadawca"

    mock_data = json.loads(DEFAULT_OUTPUT_PATH.read_text(encoding="utf-8"))
    edition = Edition.model_validate(mock_data)
    assert edition.mode == "deterministic"
    assert 1 <= len(edition.cards) <= 10
    assert len(edition.analyses) <= 4
    assert len(edition.sources_registry) == sum(1 for s in sources if s.enabled)
    assert all(card.source_count == len(card.sources) for card in edition.cards)
    assert all(1 <= card.publisher_count <= card.source_count for card in edition.cards)
    assert all("why_it_matters" not in c for c in mock_data["cards"])


def test_fetch_all_articles_continues_when_single_feed_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    failing_source = SourceConfig(
        name="Niedostępne źródło",
        category="Polska",
        profile="portal",
        kind="news",
        tier=2,
        publisher_group="Grupa X",
        rss_url="https://broken.example.com/rss.xml",
    )
    working_source = SourceConfig(
        name="Działające źródło",
        category="Tech",
        profile="think_tank",
        kind="analysis",
        tier=1,
        publisher_group="Grupa Y",
        rss_url="https://working.example.com/rss.xml",
    )
    expected_article = _make_article(
        "Działające źródło",
        "Tech",
        "think_tank",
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
            _make_article("DGP", "Polska", "dziennik", "Nowelizacja ustawy o finansowaniu samorządów podpisana", "Prezydent złożył podpis pod regulacją zmieniającą podział subwencji.", "https://gazetaprawna.pl/old?utm_source=rss", tier=1, publisher_group="Grupa Infor PL"),
            _make_article("Rp", "Polska", "dziennik", "Nowelizacja ustawy o finansowaniu samorządów podpisana", "Samorządy otrzymają wyższe udziały w podatkach dochodowych.", "https://rp.pl/old", tier=1, publisher_group="Gremi Media"),
        ],
    )
    fresh_cluster = ArticleCluster(
        cluster_id="swiezy",
        category="Polska",
        articles=[
            _make_article("RMF24", "Polska", "nadawca", "Komisja Europejska zaakceptowała polski plan energetyczny", "Bruksela pozytywnie oceniła strategię budowy elektrowni wiatrowych.", "https://rmf24.pl/new", tier=2, publisher_group="Grupa RMF"),
            _make_article("TVN24", "Polska", "nadawca", "Komisja Europejska zaakceptowała polski plan energetyczny", "Decyzja otwiera drogę do wypłaty kolejnej transzy funduszy.", "https://tvn24.pl/new", tier=2, publisher_group="Warner Bros. Discovery"),
        ],
    )

    # Zapis i odczyt state.json
    state_path = tmp_path / "state.json"
    edition = build_edition_from_articles(
        articles=[
            _make_article("OSW", "Świat", "think_tank", "Analiza dnia pierwsza", "Opis analizy energetycznej dla Europy.", "https://osw.waw.pl/a1", kind="analysis", tier=1),
            *repeated_cluster.articles,
        ],
        threshold=0.32,
    )
    saved = save_state(state_path, edition, [repeated_cluster])
    loaded = load_state(state_path)
    assert loaded is not None
    assert loaded.cluster_hashes == [compute_cluster_hash(repeated_cluster)]
    assert "https://gazetaprawna.pl/old" in loaded.canonical_urls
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
    old_analysis = _make_article("OSW", "Świat", "think_tank", "Stara analiza", "Lead.", "https://osw.waw.pl/a1", hours_ago=0, kind="analysis", tier=1)
    new_analysis = _make_article("PISM", "Świat", "think_tank", "Nowa analiza", "Lead.", "https://pism.pl/a2", hours_ago=5, kind="analysis", tier=1)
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
        SourceConfig(name="CI Skip", category="Polska", profile="portal", kind="news", tier=2, publisher_group="G0", rss_url="https://skip.example.pl/rss", ci_enabled=False),
        SourceConfig(name="Timeout", category="Polska", profile="portal", kind="news", tier=1, publisher_group="G1", rss_url="https://timeout.example.pl/rss"),
        SourceConfig(name="E403", category="Polska", profile="portal", kind="news", tier=2, publisher_group="G2", rss_url="https://403.example.pl/rss"),
        SourceConfig(name="E503", category="Świat", profile="portal", kind="news", tier=2, publisher_group="G3", rss_url="https://503.example.pl/rss"),
        SourceConfig(name="Empty", category="Tech", profile="think_tank", kind="analysis", tier=1, publisher_group="G4", rss_url="https://empty.example.pl/rss"),
        SourceConfig(name="BadXML", category="Tech", profile="branzowe", kind="news", tier=2, publisher_group="G5", rss_url="https://badxml.example.pl/rss"),
        SourceConfig(
            name="WithFallback",
            category="Gospodarka",
            profile="dziennik",
            kind="news",
            tier=1,
            publisher_group="G6",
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
                "publisher_count": 1,
                "sources": [
                    {
                        "name": "DGP",
                        "profile": "dziennik",
                        "publisher_group": "Grupa Infor PL",
                        "original_title": "Nagłówek &#8222;cytat&#8221;",
                        "url": "https://gazetaprawna.pl/1",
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


def test_truncate_sentences_preserves_polish_abbreviations_and_initials() -> None:
    text = (
        "Ataki na infrastrukturę objęły m.in. budynki firmy Paymove Sp. z o.o. w Wieluniu. "
        "Taką ocenę przedstawił w środę gen. Baltrenas oraz prof. Władysław T. Bartoszewski. "
        "Raport z 24 listopada 2026 r. trafił do rządu. Czwarte zdanie nie powinno się zmieścić."
    )
    result = truncate_sentences(text, max_sentences=3, max_chars=420)
    assert "m.in. budynki firmy Paymove Sp. z o.o. w Wieluniu." in result
    assert "gen. Baltrenas oraz prof. Władysław T. Bartoszewski." in result
    assert "24 listopada 2026 r. trafił do rządu." in result
    assert "Czwarte zdanie" not in result


def test_clean_text_removes_embedded_headings_and_separates_blocks() -> None:
    raw = (
        "<p>Uderzenie w Kubę to próba wykorzystania słabości reżimu w Hawanie</p>"
        "<h2>Cierń w boku Ameryki</h2>"
        "<p>Amerykańskie uderzenie wpisuje się w logikę Białego Domu.</p>"
    )
    cleaned = clean_text(raw, is_title=False)
    assert "Cierń w boku Ameryki" not in cleaned
    assert "Hawanie. Amerykańskie uderzenie" in cleaned

    # Gdy po usunięciu nagłówka nic nie zostaje, zachowujemy treść (nie zwracamy pustego leada).
    only_heading = "<h2>Samodzielny śródtytuł</h2>"
    assert clean_text(only_heading, is_title=False) == "Samodzielny śródtytuł"


def test_clickbait_penalty_prefers_factual_headline_and_avoids_outlier() -> None:
    assert title_clickbait_penalty("RPP pozostawiła stopy procentowe bez zmian w grudniu") == 0
    assert title_clickbait_penalty("Maksymalne ceny paliw w środę. Ile zapłacimy na stacjach?") >= 2
    assert title_clickbait_penalty("Makabryczne odkrycie na zapleczu sklepu. Są pierwsze ustalenia") >= 6
    assert title_clickbait_penalty("Ukraińcy odbili trzy wsie. Ujawnili, kto brał udział w szturmie") >= 3

    cluster = ArticleCluster(
        cluster_id="cb-test",
        category="Gospodarka",
        articles=[
            _make_article(
                "Portal A",
                "Gospodarka",
                "portal",
                "Biedronka podnosi pensje. Wiadomo, ile zarobią kasjerzy!",
                "Bardzo długi lead portalu z clickbaitowym tytułem, który powinien zostać ukarany za zawieszenie informacji i wykrzyknik.",
                "https://pa.pl/1",
                tier=2,
                publisher_group="PA",
            ),
            _make_article(
                "Portal B",
                "Gospodarka",
                "portal",
                "Biedronka podnosi wynagrodzenia pracowników od stycznia 2027 roku",
                "Sieć handlowa zwiększa pensje i wprowadza nowy system premiowania dla pracowników sklepów.",
                "https://pb2.pl/1",
                tier=2,
                publisher_group="PB",
            ),
            _make_article(
                "Portal C",
                "Gospodarka",
                "portal",
                "Podwyżki wynagrodzeń w Biedronce obejmą blisko 90 tys. osób",
                "Zmiany w wynagrodzeniach i premiach w Biedronce wejdą w życie od nowego roku.",
                "https://pc.pl/1",
                tier=2,
                publisher_group="PC",
            ),
            _make_article(
                "Dziennik Outlier",
                "Gospodarka",
                "dziennik",
                "Lidl podnosi pensje w centrach dystrybucji od stycznia",
                "Lidl ogłosił osobne podwyżki dla swoich pracowników magazynów.",
                "https://outlier.pl/1",
                tier=1,
                publisher_group="Outlier",
            ),
        ],
    )
    rep = DeterministicSummarizer().select_representative(cluster)
    # Outlier (Lidl) przegrywa z artykułami o Biedronce, a clickbait (Portal A) przegrywa z rzeczowym tytułem.
    assert "Lidl" not in rep.cleaned_title
    assert "Wiadomo, ile" not in rep.cleaned_title
    assert "Biedron" in rep.cleaned_title


def test_filter_noise_drops_crime_blotter_and_daily_fuel_but_keeps_real_news() -> None:
    noisy = [
        _make_article(
            "Polsat News",
            "Polska",
            "nadawca",
            "Makabryczne odkrycie na zapleczu sklepu w Zamościu. Są pierwsze ustalenia",
            "We wtorek znaleziono zwłoki kobiety.",
            "https://polsat.pl/zamosc",
        ),
        _make_article(
            "RMF24",
            "Polska",
            "nadawca",
            "W sklepie w Zamościu znaleziono ciało kobiety z ranami kłutymi",
            "Policja zatrzymała 46-latka.",
            "https://rmf24.pl/zamosc",
        ),
        _make_article(
            "Portal",
            "Polska",
            "portal",
            "Pijany kierowca spowodował śmiertelny wypadek pod Krakowem",
            "Policja bada okoliczności.",
            "https://portal.pl/wypadek",
        ),
        _make_article(
            "Energetyka24",
            "Gospodarka",
            "branzowe",
            "Maksymalne ceny paliw w środę. Ile zapłacimy na stacjach?",
            "Obwieszczenie ministra energii.",
            "https://e24.pl/paliwa",
        ),
        _make_article(
            "Niezależna",
            "Gospodarka",
            "portal",
            "Ile dziś zapłacimy za paliwo? Nowe ceny maksymalne",
            "Ceny nie zmieniły się.",
            "https://niezalezna.pl/paliwa",
        ),
        _make_article(
            "Portal",
            "Polska",
            "portal",
            "Wyniki Lotto i Eurojackpot z wtorku",
            "Sprawdź wylosowane liczby.",
            "https://portal.pl/lotto",
        ),
        _make_article(
            "Portal",
            "Polska",
            "portal",
            "Policja zatrzymała sprawcę",
            "Kronika.",
            "https://portal.pl/kryminalne/sprawca",
        ),
    ]
    real = [
        _make_article(
            "DGP",
            "Polska",
            "dziennik",
            "Sąd apelacyjny podtrzymał wyrok w sprawie wiceszefa MSZ. Dymisja w rządzie",
            "Wiceminister stracił stanowisko po prawomocnym wyroku sądu.",
            "https://dgp.pl/msz",
            tier=1,
        ),
        _make_article(
            "Defence24",
            "Świat",
            "branzowe",
            "Atak rakietowy na infrastrukturę energetyczną w Ukrainie. Są ofiary",
            "W wyniku nocnych uderzeń część miast została bez prądu.",
            "https://d24.pl/ukraina",
            tier=1,
        ),
        _make_article(
            "CyberDefence24",
            "Tech",
            "branzowe",
            "Stan wyjątkowy w Wyoming po serii cyberataków na administrację",
            "Władze zaangażowały Gwardię Narodową.",
            "https://cd24.pl/wyoming",
            tier=1,
        ),
    ]
    kept, _ = filter_noise_articles([*noisy, *real])
    assert {a.url for a in kept} == {a.url for a in real}


def test_cluster_separates_lidl_and_biedronka_and_refines_categories() -> None:
    articles = [
        _make_article(
            "Rp",
            "Gospodarka",
            "dziennik",
            "Lidl podnosi pensje od 1 stycznia. Nowe stawki w 2027 roku",
            "Lidl Polska ogłosił podwyżki wynagrodzeń dla pracowników sklepów.",
            "https://rp.pl/lidl",
            tier=1,
            publisher_group="Gremi Media",
        ),
        _make_article(
            "DGP",
            "Gospodarka",
            "dziennik",
            "Podwyżki w Biedronce od 1 stycznia 2027 roku. Zmiany dla 90 tys. osób",
            "Biedronka zwiększa pensje kasjerów i magazynierów w całej Polsce.",
            "https://dgp.pl/biedronka",
            tier=1,
            publisher_group="Grupa Infor PL",
        ),
        _make_article(
            "BI",
            "Gospodarka",
            "portal",
            "Biedronka podnosi pensje. Nowe stawki dla kasjerów i magazynierów",
            "Sieć Biedronka wyda ponad 380 mln zł na podwyżki i premie.",
            "https://bi.pl/biedronka",
            tier=2,
            publisher_group="RASP",
        ),
        _make_article(
            "PB",
            "Gospodarka",
            "dziennik",
            "Google wykryło kradzież kodu modeli AI Gemini w chmurze",
            "Cyberatak na infrastrukturę chmurową Google Cloud.",
            "https://pb.pl/gemini",
            tier=1,
            publisher_group="Bonnier",
        ),
    ]

    clusters = cluster_articles(articles, threshold=0.32)
    lidl_clusters = [c for c in clusters if any("Lidl" in a.cleaned_title for a in c.articles)]
    biedronka_clusters = [c for c in clusters if any("Biedron" in a.cleaned_title for a in c.articles)]
    gemini_clusters = [c for c in clusters if any("Gemini" in a.cleaned_title for a in c.articles)]

    assert len(lidl_clusters) == 1
    assert len(biedronka_clusters) == 1
    assert lidl_clusters[0].cluster_id != biedronka_clusters[0].cluster_id
    assert biedronka_clusters[0].unique_publisher_count == 2
    assert gemini_clusters[0].category == "Tech"

    assert (
        refine_category(
            "Polska",
            "Amerykańska trauma i koniec marchewki. Dlaczego Waszyngton wraca na Kubę?",
            "Uderzenie w Kubę to próba wykorzystania słabości reżimu w Hawanie.",
        )
        == "Świat"
    )
    assert (
        refine_category(
            "Polska",
            "Polska reaguje na decyzję Waszyngtonu ws. ceł",
            "Szef MSZ przedstawił stanowisko rządu w Warszawie.",
        )
        == "Polska"
    )


def test_select_analyses_skips_items_overlapping_track1_cards() -> None:
    bartoszewski_cluster = ArticleCluster(
        cluster_id="polska-bartoszewski",
        category="Polska",
        articles=[
            _make_article(
                "Puls Biznesu",
                "Polska",
                "dziennik",
                "Jest wyrok sądu w sprawie Władysława Teofila Bartoszewskiego. Wiceszef MSZ stracił stanowisko",
                "Sąd Apelacyjny w Warszawie podtrzymał wyrok zasądzający kilkanaście mln zł od Bartoszewskiego. Premier przyjął dymisję wiceministra spraw zagranicznych.",
                "https://pb.pl/bart",
                tier=1,
                publisher_group="Bonnier",
            ),
            _make_article(
                "DGP",
                "Polska",
                "dziennik",
                "Wiceszef MSZ ma zapłacić kilkanaście milionów złotych po wyroku sądu",
                "Sąd apelacyjny podjął prawomocną decyzję w sprawie Bartoszewskiego.",
                "https://dgp.pl/bart",
                tier=1,
                publisher_group="Infor",
            ),
        ],
    )
    dup_analysis = _make_article(
        "OKO.press",
        "Polska",
        "think_tank",
        "Dymisja wiceszefa MSZ Teofila Bartoszewskiego. Sąd orzekł, że przywłaszczył miliony złotych",
        "Niekorzystny dla Teofila Bartoszewskiego prawomocny wyrok wydał Sąd Apelacyjny w Warszawie. Premier odwołał go ze stanowiska.",
        "https://oko.press/bart",
        hours_ago=0,
        kind="analysis",
        tier=1,
        publisher_group="Fundacja OKO",
    )
    distinct_analysis = _make_article(
        "PISM",
        "Świat",
        "think_tank",
        "Ukraina demonstruje możliwości produkcji własnych systemów rakietowych",
        "Analiza potencjału przemysłu obronnego Ukrainy i niezależności technologicznej.",
        "https://pism.pl/rakiety",
        hours_ago=2,
        kind="analysis",
        tier=1,
        publisher_group="PISM",
    )

    selected = select_analyses(
        [dup_analysis, distinct_analysis],
        max_items=4,
        selected_clusters=[bartoszewski_cluster],
    )
    assert [a.url for a in selected] == ["https://pism.pl/rakiety"]


def test_state_repeat_detection_catches_rephrased_story_via_fingerprints(
    tmp_path: Path,
) -> None:
    day1_cluster = ArticleCluster(
        cluster_id="day1-cyber",
        category="Tech",
        articles=[
            _make_article(
                "CyberDefence24",
                "Tech",
                "branzowe",
                "Stan wyjątkowy w Wyoming. Powodem seria cyberataków",
                "Władze amerykańskiego stanu Wyoming wprowadziły stan wyjątkowy po cyberatakach na infrastrukturę publiczną.",
                "https://cd24.pl/wyoming-d1",
                tier=1,
                publisher_group="Grupa Defence24",
            ),
            _make_article(
                "TVN24",
                "Tech",
                "nadawca",
                "Wyoming wprowadza stan wyjątkowy po cyberataku",
                "Gubernator zmobilizował Gwardię Narodową.",
                "https://tvn24.pl/wyoming-d1",
                tier=2,
                publisher_group="WBD",
            ),
        ],
    )
    state_path = tmp_path / "state.json"
    edition = build_edition_from_articles(articles=day1_cluster.articles, threshold=0.32)
    save_state(state_path, edition, [day1_cluster])
    loaded = load_state(state_path)
    assert loaded is not None
    assert len(loaded.card_fingerprints) == 1

    # Dzień 2: inny URL i przeformułowany tytuł (inny hash), ale ten sam temat.
    day2_repeated = ArticleCluster(
        cluster_id="day2-cyber-rephrased",
        category="Tech",
        articles=[
            _make_article(
                "RMF24",
                "Tech",
                "nadawca",
                "Cyberataki sparaliżowały systemy stanu Wyoming. Stan wyjątkowy utrzymany",
                "Władze stanu Wyoming nadal usuwają skutki serii cyberataków na infrastrukturę administracji.",
                "https://rmf24.pl/wyoming-d2",
                tier=2,
                publisher_group="Grupa RMF",
            ),
            _make_article(
                "Bankier",
                "Tech",
                "branzowe",
                "Wyoming po serii cyberataków: stan wyjątkowy nadal obowiązuje",
                "Służby informują o trwających pracach nad przywróceniem usług.",
                "https://bankier.pl/wyoming-d2",
                tier=2,
                publisher_group="Bonnier",
            ),
        ],
    )
    day2_fresh = ArticleCluster(
        cluster_id="day2-fresh",
        category="Tech",
        articles=[
            _make_article(
                "Nauka w Polsce",
                "Tech",
                "branzowe",
                "Nowy teleskop kosmiczny rozpoczął obserwacje egzoplanet",
                "Międzynarodowy zespół astronomów uruchomił pierwszą fazę pomiarów spektroskopowych.",
                "https://naukawpolsce.pl/teleskop",
                tier=1,
                publisher_group="PAP",
            ),
            _make_article(
                "PurePC",
                "Tech",
                "branzowe",
                "Teleskop kosmiczny rozpoczyna badanie atmosfer egzoplanet",
                "Instrument przesłał pierwsze dane kalibracyjne na Ziemię.",
                "https://purepc.pl/teleskop",
                tier=2,
                publisher_group="PurePC",
            ),
        ],
    )

    # Bez kary day2_repeated (2.0) vs day2_fresh (2.5); z karą 0.45 day2_repeated = 0.9.
    selected = select_news_clusters(
        [day2_repeated, day2_fresh],
        max_cards=2,
        min_per_category=2,
        max_per_category=4,
        prev_state=loaded,
        repeat_penalty=0.45,
    )
    assert [c.cluster_id for c in selected] == ["day2-fresh", "day2-cyber-rephrased"]
    # Sprawdź, że fingerprint realnie zadziałał nawet dla klastrów o równej wadze.
    equal_fresh = ArticleCluster(
        cluster_id="day2-equal-fresh",
        category="Tech",
        articles=[
            _make_article(
                "PurePC",
                "Tech",
                "branzowe",
                "Premiera nowych procesorów serwerowych dla centrów danych",
                "Producent zaprezentował architekturę zmniejszającą pobór energii o 20 proc.",
                "https://purepc.pl/cpu",
                tier=2,
                publisher_group="PurePC",
            ),
            _make_article(
                "Chip",
                "Tech",
                "branzowe",
                "Nowe układy serwerowe trafiają do sprzedaży",
                "Pierwsze dostawy planowane są na drugi kwartał roku.",
                "https://chip.pl/cpu",
                tier=2,
                publisher_group="Chip",
            ),
        ],
    )
    selected_equal = select_news_clusters(
        [day2_repeated, equal_fresh],
        max_cards=2,
        min_per_category=2,
        max_per_category=4,
        prev_state=loaded,
        repeat_penalty=0.45,
    )
    assert [c.cluster_id for c in selected_equal] == ["day2-equal-fresh", "day2-cyber-rephrased"]


def test_separate_lookback_windows_for_news_and_analyses() -> None:
    now = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
    fresh_news = _make_article(
        "DGP", "Polska", "dziennik", "Świeży komunikat ministerstwa", "Ministerstwo ogłosiło projekt zmian.", "https://dgp.pl/fresh", hours_ago=12, tier=1
    ).model_copy(update={"published_at": now - timedelta(hours=12)})
    stale_news = _make_article(
        "Rp", "Polska", "dziennik", "Starszy komunikat sprzed półtorej doby", "Wczorajsza decyzja urzędu.", "https://rp.pl/stale", hours_ago=36, tier=1
    ).model_copy(update={"published_at": now - timedelta(hours=36)})
    older_analysis = _make_article(
        "OSW", "Świat", "think_tank", "Pogłębiona analiza bezpieczeństwa energetycznego", "Opracowanie z przedwczoraj nadal aktualne.", "https://osw.waw.pl/analiza-60h", hours_ago=60, kind="analysis", tier=1
    ).model_copy(update={"published_at": now - timedelta(hours=60)})
    very_old_analysis = _make_article(
        "PISM", "Świat", "think_tank", "Zbyt stara analiza sprzed czterech dni", "Poza oknem 72 godzin.", "https://pism.pl/analiza-90h", hours_ago=90, kind="analysis", tier=1
    ).model_copy(update={"published_at": now - timedelta(hours=90)})

    edition, stats, _ = build_edition_with_stats(
        articles=[fresh_news, stale_news, older_analysis, very_old_analysis],
        lookback_hours=30,
        analysis_lookback_hours=72,
        now=now,
    )
    assert stats.filtered_stale == 2
    assert [c.title for c in edition.cards] == ["Świeży komunikat ministerstwa"]
    assert [a.title for a in edition.analyses] == ["Pogłębiona analiza bezpieczeństwa energetycznego"]


