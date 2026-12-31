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
    _resolve_cluster_category,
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
    freshness_multiplier,
    is_tragedy_blotter_cluster,
    is_verbal_dispute_cluster,
    load_sources,
    load_state,
    refine_category,
    save_state,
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
    tier: int = 2,
    publisher_group: str = "",
) -> RawArticle:
    return RawArticle(
        source_name=source,
        category=category,  # type: ignore[arg-type]
        profile=profile,  # type: ignore[arg-type]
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

    zwsp = "Google ogłosiło, że \u200b\u200bhaker\u00ad wykradł kod."
    assert clean_text(zwsp, is_title=False) == "Google ogłosiło, że haker wykradł kod."

    suffix = "Putinowska teoria incydentu [GOWORIT MOSKWA]"
    assert clean_text(suffix, is_title=True) == "Putinowska teoria incydentu"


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
            tier=1,
            publisher_group="Grupa A",
            rss_url="https://disabled.example.pl/rss.xml",
            enabled=False,
        ),
        SourceConfig(
            name="Zablokowane 403",
            category="Gospodarka",
            profile="branzowe",
            tier=1,
            publisher_group="Grupa B",
            rss_url="https://blocked.example.pl/rss.xml",
        ),
        SourceConfig(
            name="Zepsuty XML",
            category="Tech",
            profile="branzowe",
            tier=2,
            publisher_group="Grupa C",
            rss_url="https://badxml.example.pl/rss.xml",
        ),
        SourceConfig(
            name="Działające",
            category="Gospodarka",
            profile="dziennik",
            tier=1,
            publisher_group="Grupa D",
            rss_url="https://ok.example.pl/rss.xml",
        ),
    ]

    report = fetch_all_articles_with_report(
        sources, lookback_hours=30, transport=httpx.MockTransport(handler)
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
        "Rp", "Polska", "dziennik", "Stary artykuł sprzed dwóch dni", "Lead.", "https://rp.pl/stale", hours_ago=40, tier=1
    )

    edition, stats, _ = build_edition_with_stats(
        articles=[
            fresh_news.model_copy(update={"published_at": now - timedelta(hours=10)}),
            stale_news.model_copy(update={"published_at": now - timedelta(hours=40)}),
        ],
        lookback_hours=30,
        now=now,
    )
    assert stats.filtered_stale == 1
    assert len(edition.cards) == 1
    assert edition.cards[0].title == "Świeży komunikat rządu"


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


def test_build_edition_with_stats_and_registry() -> None:
    articles = [
        _make_article(
            "Dziennik Gazeta Prawna",
            "Gospodarka",
            "dziennik",
            "GUS podał wstępny odczyt inflacji za grudzień 2026 roku",
            "Według szybkiego szacunku GUS ceny w grudniu wzrosły o 2,6 proc. rok do roku.",
            "https://www.gazetaprawna.pl/inflacja",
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
            tier=2,
            publisher_group="Bonnier Business Polska",
        ),
    ]
    sample_sources = [
        SourceConfig(
            name="Dziennik Gazeta Prawna",
            category="Gospodarka",
            profile="dziennik",
            tier=1,
            publisher_group="Grupa Infor PL",
            rss_url="https://www.gazetaprawna.pl/.feed",
        ),
        SourceConfig(
            name="Wyłączone źródło",
            category="Tech",
            profile="branzowe",
            tier=2,
            publisher_group="Test",
            rss_url="https://disabled.example.pl/rss",
            enabled=False,
        ),
        SourceConfig(
            name="Gazeta.pl — Wiadomości",
            category="Polska",
            profile="portal",
            tier=2,
            publisher_group="Grupa Agora",
            rss_url="https://rss.gazeta.pl/pub/rss/wiadomosci.xml",
            site_url="https://wiadomosci.gazeta.pl",
        ),
    ]

    edition, stats, _ = build_edition_with_stats(
        articles=articles,
        threshold=0.32,
        max_cards=10,
        min_per_category=2,
        max_per_category=4,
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
    assert stats.news_articles == 2
    assert stats.selected_cards == 1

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
    assert "analyses" not in dumped
    assert edition.cards[0].title == "GUS podał wstępny odczyt inflacji za grudzień 2026 roku"
    assert edition.cards[0].source_count == 2
    assert edition.cards[0].sources[0].publisher_group == "Grupa Infor PL"

    # Kompatybilny wrapper
    edition2 = build_edition_from_articles(
        articles=articles,
        threshold=0.32,
        now=datetime(2026, 12, 30, 6, 0, tzinfo=timezone(timedelta(hours=1))),
    )
    assert len(edition2.cards) == 1


def test_sources_yaml_and_latest_json_are_valid() -> None:
    sources = load_sources(SOURCES_PATH)
    assert 40 <= len(sources) <= 52
    assert {s.category for s in sources} == {"Polska", "Świat", "Gospodarka", "Tech"}
    assert {s.profile for s in sources} == {
        "dziennik",
        "nadawca",
        "portal",
        "branzowe",
    }
    assert all(s.publisher_group.strip() for s in sources)
    assert all("pap-mediaroom.pl" not in s.rss_url for s in sources)

    # Usunięte źródła publicystyczne/esejowe nie powinny wracać do listy.
    removed_names = {
        "OKO.press",
        "Klub Jagielloński",
        "Krytyka Polityczna",
        "OSW",
        "PISM",
    }
    assert removed_names.isdisjoint({s.name for s in sources})

    # Brak etykiet i preferencji ideologicznych w PROFILE_PRIORITY.
    assert set(PROFILE_PRIORITY.keys()) == {
        "dziennik",
        "nadawca",
        "portal",
        "branzowe",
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
    assert "analyses" not in mock_data
    assert len(edition.sources_registry) == sum(1 for s in sources if s.enabled)
    assert all(card.source_count == len(card.sources) for card in edition.cards)
    assert all(1 <= card.publisher_count <= card.source_count for card in edition.cards)
    assert all(len(card.what_happened) <= 265 for card in edition.cards)
    assert all(card.lead_source_name and card.lead_source_url for card in edition.cards)
    assert all("why_it_matters" not in c for c in mock_data["cards"])


def test_fetch_all_articles_continues_when_single_feed_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    failing_source = SourceConfig(
        name="Niedostępne źródło",
        category="Polska",
        profile="portal",
        tier=2,
        publisher_group="Grupa X",
        rss_url="https://broken.example.com/rss.xml",
    )
    working_source = SourceConfig(
        name="Działające źródło",
        category="Tech",
        profile="branzowe",
        tier=1,
        publisher_group="Grupa Y",
        rss_url="https://working.example.com/rss.xml",
    )
    expected_article = _make_article(
        "Działające źródło",
        "Tech",
        "branzowe",
        "Nowa wersja biblioteki Python wydana",
        "Wydano stabilną wersję poprawiającą wydajność parsera.",
        "https://working.example.com/article-1",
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
        articles=repeated_cluster.articles,
        threshold=0.32,
        now=datetime(2026, 12, 30, 6, 0, tzinfo=timezone(timedelta(hours=1))),
    )
    save_state(state_path, edition, [repeated_cluster])
    loaded = load_state(state_path)
    assert loaded is not None
    assert loaded.cluster_hashes == [compute_cluster_hash(repeated_cluster)]
    assert "https://gazetaprawna.pl/old" in loaded.canonical_urls
    assert len(loaded.card_fingerprints) == 1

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


def test_archive_retention_keeps_only_newest_n(tmp_path: Path) -> None:
    archive_dir = tmp_path / "editions"
    base_edition = Edition.model_validate(
        {
            "edition_date": "2026-12-28",
            "generated_at": "2026-12-28T06:00:00+01:00",
            "next_edition_at": "2026-12-29T07:00:00+01:00",
            "mode": "deterministic",
            "cards": [],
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
        SourceConfig(name="CI Skip", category="Polska", profile="portal", tier=2, publisher_group="G0", rss_url="https://skip.example.pl/rss", ci_enabled=False),
        SourceConfig(name="Timeout", category="Polska", profile="portal", tier=1, publisher_group="G1", rss_url="https://timeout.example.pl/rss"),
        SourceConfig(name="E403", category="Polska", profile="portal", tier=2, publisher_group="G2", rss_url="https://403.example.pl/rss"),
        SourceConfig(name="E503", category="Świat", profile="portal", tier=2, publisher_group="G3", rss_url="https://503.example.pl/rss"),
        SourceConfig(name="Empty", category="Tech", profile="branzowe", tier=1, publisher_group="G4", rss_url="https://empty.example.pl/rss"),
        SourceConfig(name="BadXML", category="Tech", profile="branzowe", tier=2, publisher_group="G5", rss_url="https://badxml.example.pl/rss"),
        SourceConfig(
            name="WithFallback",
            category="Gospodarka",
            profile="dziennik",
            tier=1,
            publisher_group="G6",
            rss_url="https://primary.example.pl/rss",
            fallback_rss_url="https://fb.example.pl/rss",
        ),
    ]

    report = fetch_all_articles_with_report(
        sources, lookback_hours=30, transport=httpx.MockTransport(handler), ci_mode=True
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


def test_evaluate_warnings_flags_tier1_drop_and_empty_edition() -> None:
    warnings = _evaluate_warnings(tier1_total=10, tier1_ok=6, selected_cards=0)
    assert len(warnings) == 2
    assert any("tier 1" in w.lower() for w in warnings)
    assert any("0 kart" in w.lower() for w in warnings)

    assert _evaluate_warnings(tier1_total=10, tier1_ok=9, selected_cards=10) == []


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
    }
    errors = validate_edition_data(bad_data, min_cards=6)
    assert any("za mało kart" in e.lower() for e in errors)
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
            "DGP",
            "Polska",
            "dziennik",
            "Rząd podał ceny paliwa na ostatni dzień roku. Tanieje olej napędowy",
            "Jest nowe obwieszczenie Ministra Energii ustalające ceny maksymalne paliw na czwartek.",
            "https://dgp.pl/paliwa-dzien",
        ),
        _make_article(
            "Bankier",
            "Gospodarka",
            "branzowe",
            "Kursy walut NBP na dziś",
            "Tabela średnich kursów.",
            "https://bankier.pl/waluty-dzis",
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
        _make_article(
            "Puls Biznesu",
            "Gospodarka",
            "dziennik",
            "Rząd przedłuża program CPN, ale zaczyna go wygaszać",
            "Wraca poprzednia stawka akcyzy na paliwa od lutego.",
            "https://pb.pl/cpn",
            tier=1,
        ),
    ]
    kept, _ = filter_noise_articles([*noisy, *real])
    assert {a.url for a in kept} == {a.url for a in real}


def test_cluster_merges_polish_domain_synonyms() -> None:
    articles = [
        _make_article(
            "Defence24",
            "Świat",
            "branzowe",
            "Rosja uderza w infrastrukturę Ukrainy przed rozejmem",
            "Ataki dronowe i rakietowe na Kijów tuż przed wejściem rozejmu.",
            "https://d24.pl/ukr-rozejm",
            tier=1,
            publisher_group="Defence24",
        ),
        _make_article(
            "Gazeta.pl",
            "Świat",
            "portal",
            "Atak Rosji na infrastrukturę Ukrainy w przeddzień zawieszenia broni",
            "Rakiety i drony uderzyły w Kijów przed zawieszeniem broni.",
            "https://gazeta.pl/ukr-zb",
            tier=2,
            publisher_group="Agora",
        ),
        _make_article(
            "Puls Biznesu",
            "Tech",
            "dziennik",
            "Google prezentuje nowy model sztucznej inteligencji dla biznesu",
            "Firma rozwija narzędzia oparte o sztuczną inteligencję.",
            "https://pb.pl/si-model",
            tier=1,
            publisher_group="Bonnier",
        ),
        _make_article(
            "Antyweb",
            "Tech",
            "branzowe",
            "Nowy model AI od Google dla firm",
            "Gigant ogłasza aktualizację narzędzi AI.",
            "https://antyweb.pl/ai-model",
            tier=2,
            publisher_group="Antyweb",
        ),
    ]
    clusters = cluster_articles(articles, threshold=0.32)
    assert len(clusters) == 2
    assert all(c.unique_publisher_count == 2 for c in clusters)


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
    edition = build_edition_from_articles(
        articles=day1_cluster.articles,
        threshold=0.32,
        now=datetime(2026, 12, 30, 6, 0, tzinfo=timezone(timedelta(hours=1))),
    )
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


def test_refine_category_handles_polish_declensions_and_world_signals() -> None:
    # Polska odmiana "w Polsce" i krajowe instytucje muszą zatrzymać depeszę w kategorii Polska.
    assert (
        refine_category(
            "Polska",
            "Rozbieżne relacje z posiedzenia rządu. Chodzi o amerykańską bazę w Polsce",
            "Szef BBN oraz rzecznik rządu komentują słowa Sikorskiego.",
        )
        == "Polska"
    )
    assert (
        refine_category(
            "Polska",
            "Premier reaguje na propozycję USA w sprawie wydatków na NATO",
            "Szef rządu zabrał głos po spotkaniu w KPRM.",
        )
        == "Polska"
    )
    assert (
        refine_category(
            "Polska",
            "Szef BBN zwołał naradę w sprawie współpracy z Waszyngtonem",
            "W posiedzeniu uczestniczyli przedstawiciele MON i MSZ.",
        )
        == "Polska"
    )
    # Autentyczne newsy zagraniczne i unijne bez polskiej kotwicy trafiają do Świat.
    assert (
        refine_category(
            "Polska",
            "Bruksela przedstawia nowy pakiet regulacji handlowych wobec Chin",
            "Komisja Europejska zapowiada działania w odpowiedzi na cła.",
        )
        == "Świat"
    )
    assert (
        refine_category(
            "Polska",
            "Niemcy zwiększają wydatki na obronność w przyszłorocznym budżecie",
            "Rząd w Berlinie zatwierdził projekt ustawy finansowej.",
        )
        == "Świat"
    )
    assert (
        refine_category(
            "Polska",
            "Nowe porozumienie pokojowe w Paryżu dotyczące Bliskiego Wschodu",
            "Dyplomaci UE i ONZ spotkali się we Francji.",
        )
        == "Świat"
    )
    # Sygnały technologiczne i naukowe w tytule (lub >=2 łącznie w tytule+leadzie) -> Tech.
    assert (
        refine_category(
            "Gospodarka",
            "Przełom w pracach nad fuzją jądrową w europejskim laboratorium",
            "Naukowcy utrzymali reakcję dłużej niż dotychczas.",
        )
        == "Tech"
    )
    assert (
        refine_category(
            "Świat",
            "Nowa misja badawcza wystartowała nad ranem",
            "Teleskop posłuży do obserwacji egzoplanet i badania ich atmosfer.",
        )
        == "Tech"
    )


def test_verbal_dispute_cluster_detection_and_concrete_action_safeguard() -> None:
    # 1. Czysty spór słowny „kto co powiedział” (Sikorski/Szłapka/BBN) -> True.
    dispute_cluster = ArticleCluster(
        cluster_id="dispute-base",
        category="Polska",
        articles=[
            _make_article(
                "Niezależna.pl",
                "Polska",
                "portal",
                "Rozbieżne relacje z posiedzenia rządu. Chodzi o amerykańską bazę w Polsce",
                "Rzecznik zaprzecza, żeby temat padł podczas obrad.",
                "https://niezalezna.pl/d1",
                publisher_group="Słowo Niezależne",
            ),
            _make_article(
                "Polsat News",
                "Polska",
                "nadawca",
                "\"Rozbieżne relacje\". Szef BBN komentuje słowa Sikorskiego",
                "Wymiana zdań w sprawie zapisu obrad rządu.",
                "https://polsatnews.pl/d2",
                publisher_group="Polsat",
            ),
            _make_article(
                "Do Rzeczy",
                "Polska",
                "portal",
                "Szef BBN reaguje na słowa Sikorskiego. Domaga się wyjaśnień",
                "Sikorski mówi jedno, rzecznik rządu twierdzi inaczej.",
                "https://dorzeczy.pl/d3",
                publisher_group="PMPG",
            ),
        ],
    )
    assert is_verbal_dispute_cluster(dispute_cluster) is True

    # 2. Jednoźródłowy artykuł z reakcją słowną w tytule -> True.
    single_dispute = ArticleCluster(
        cluster_id="single-dispute",
        category="Polska",
        articles=[
            _make_article(
                "Portal",
                "Polska",
                "portal",
                "Polityk odpowiada na zarzuty i domaga się wyjaśnień",
                "Krótki opis polemiki.",
                "https://portal.pl/s1",
            )
        ],
    )
    assert is_verbal_dispute_cluster(single_dispute) is True

    # 3. Twardy fakt (umorzenie/wyrok/dymisja/UOKiK) chroniony nawet przy słownych nagłówkach.
    obajtek_cluster = ArticleCluster(
        cluster_id="obajtek-concrete",
        category="Polska",
        articles=[
            _make_article(
                "Rzeczpospolita",
                "Polska",
                "dziennik",
                "Prokuratura umorzyła śledztwo w sprawie mieszkania Daniela Obajtka",
                "Śledczy nie dopatrzyli się znamion przestępstwa.",
                "https://rp.pl/ob1",
                tier=1,
            ),
            _make_article(
                "DGP",
                "Polska",
                "dziennik",
                "Prokuratura umorzyła śledztwo w sprawie lokalu Obajtka",
                "Decyzja kończy wielomiesięczne postępowanie.",
                "https://dgp.pl/ob2",
                tier=1,
            ),
            _make_article(
                "Portal",
                "Polska",
                "portal",
                "Polityk odpowiada na zarzuty i reaguje na słowa po decyzji",
                "Ostre słowa w komentarzu po informacji z prokuratury.",
                "https://portal.pl/ob3",
            ),
        ],
    )
    assert is_verbal_dispute_cluster(obajtek_cluster) is False

    # 4. Zwykły news bez cech sporu słownego -> False.
    plain_cluster = ArticleCluster(
        cluster_id="plain-news",
        category="Gospodarka",
        articles=[
            _make_article(
                "Bankier.pl",
                "Gospodarka",
                "branzowe",
                "Eksport polskich towarów wzrósł w IV kwartale",
                "Najnowsze dane handlowe wskazują na poprawę salda.",
                "https://bankier.pl/exp1",
            ),
            _make_article(
                "Puls Biznesu",
                "Gospodarka",
                "dziennik",
                "Wzrost eksportu w końcówce roku według analityków",
                "Największy udział miały branża spożywcza i maszynowa.",
                "https://pb.pl/exp2",
                tier=1,
            ),
        ],
    )
    assert is_verbal_dispute_cluster(plain_cluster) is False


def test_select_news_clusters_applies_soft_penalty_to_verbal_disputes_without_banning() -> None:
    # 5 wydawców sporu słownego: 5.0 * 0.65 = 3.25
    dispute = ArticleCluster(
        cluster_id="dispute-5",
        category="Polska",
        articles=[
            _make_article(
                f"D{i}",
                "Polska",
                "portal",
                f"Rozbieżne relacje z obrad. Polityk reaguje na słowa rywala",
                "Rzecznik zaprzecza, żeby temat padł na spotkaniu.",
                f"https://d{i}.pl/sp",
                tier=2,
                publisher_group=f"PubD{i}",
            )
            for i in range(5)
        ],
    )
    # 4 wydawców twardego faktu: 4.0
    factual = ArticleCluster(
        cluster_id="factual-4",
        category="Polska",
        articles=[
            _make_article(
                f"F{i}",
                "Polska",
                "portal",
                "Sejm przyjął nowelizację ustawy o cyfryzacji usług publicznych",
                "Nowe przepisy ułatwią składanie wniosków elektronicznych w urzędach.",
                f"https://f{i}.pl/ust",
                tier=2,
                publisher_group=f"PubF{i}",
            )
            for i in range(4)
        ],
    )

    assert is_verbal_dispute_cluster(dispute) is True
    assert is_verbal_dispute_cluster(factual) is False

    # Gdy mieszczą się oba, twardy fakt (4.0) wygrywa kolejność ze sporem (3.25), ale spór nie jest zbanowany.
    selected_both = select_news_clusters(
        [dispute, factual],
        max_cards=2,
        min_per_category=1,
        max_per_category=4,
    )
    assert [c.cluster_id for c in selected_both] == ["factual-4", "dispute-5"]

    # Gdy jest tylko 1 miejsce, twardy fakt (4.0) wypycha spór słowny (3.25).
    selected_one = select_news_clusters(
        [dispute, factual],
        max_cards=1,
        min_per_category=1,
        max_per_category=4,
    )
    assert [c.cluster_id for c in selected_one] == ["factual-4"]


def test_select_news_clusters_flexible_min_one_quota_avoids_weak_filler() -> None:
    def _mk_multi(cid: str, cat: str, pub_count: int, title: str, lead: str, tier: int = 2) -> ArticleCluster:
        return ArticleCluster(
            cluster_id=cid,
            category=cat,  # type: ignore[arg-type]
            articles=[
                _make_article(
                    f"Src{cid}{i}",
                    cat,
                    "portal",
                    title,
                    lead,
                    f"https://{cid}{i}.pl/news",
                    tier=tier,
                    publisher_group=f"Pub{cid}{i}",
                )
                for i in range(pub_count)
            ],
        )

    clusters = [
        _mk_multi("p1", "Polska", 8, "Sejm uchwalił reformę podatkową dla przedsiębiorców", "Ustawa wprowadza nowe progi od 2027 roku."),
        _mk_multi("p2", "Polska", 7, "Trybunał wydał orzeczenie w sprawie samorządów", "Wyrok dotyczy finansowania zadań zleconych."),
        _mk_multi("p3", "Polska", 6, "Rząd przyjął strategię modernizacji kolei", "Inwestycje obejmą linie regionalne i dalekobieżne."),
        _mk_multi("s1", "Świat", 7, "Szczyt NATO przyjął nowe plany obronne dla Europy", "Sojusznicy uzgodnili wspólne zakupy sprzętu."),
        _mk_multi("s2", "Świat", 6, "Porozumienie handlowe między UE a Japonią wchodzi w życie", "Obniżono cła na przemysł samochodowy."),
        _mk_multi("s3", "Świat", 5, "Parlament Niemiec zatwierdził budżet na kolejną dekadę", "Priorytetem są energetyka i infrastruktura."),
        _mk_multi("g1", "Gospodarka", 7, "RPP obniżyła stopy procentowe o 25 punktów bazowych", "Decyzja zaskoczyła część ekonomistów rynkowych."),
        _mk_multi("g2", "Gospodarka", 6, "UOKiK nałożył wysoką karę na operatora telekomunikacyjnego", "Powodem były niejasne zapisy w umowach."),
        _mk_multi("g3", "Gospodarka", 5, "Biedronka ogłasza wzrost wynagrodzeń dla 90 tys. osób", "Zmiany wejdą w życie wraz z nowym rokiem."),
        # Tech ma 1 mocny news i 1 słaby (tylko 2 wydawców).
        _mk_multi("t1", "Tech", 8, "Cyberatak na chmurę Google ujawnił kod modeli Gemini", "Firma potwierdziła naruszenie bezpieczeństwa."),
        _mk_multi("t2-weak", "Tech", 2, "Nowa aktualizacja komunikatora wprowadza ciemny motyw", "Niewielka zmiana interfejsu w aplikacji mobilnej."),
    ]

    selected = select_news_clusters(
        clusters, max_cards=10, min_per_category=1, max_per_category=4
    )
    selected_ids = {c.cluster_id for c in selected}
    assert len(selected) == 10
    assert "t1" in selected_ids
    assert "t2-weak" not in selected_ids
    assert {"p1", "p2", "p3", "s1", "s2", "s3", "g1", "g2", "g3"}.issubset(selected_ids)
    # Żadna kategoria nie przekracza max_per_category=4.
    for cat in ("Polska", "Świat", "Gospodarka", "Tech"):
        assert sum(1 for c in selected if c.category == cat) <= 4

    # Jeśli Tech ma drugi MOCNY news (6 wydawców), oba wchodzą do dziesiątki kosztem słabszego 5-wydawcowegog3.
    clusters_strong_tech = [
        c for c in clusters if c.cluster_id != "t2-weak"
    ] + [
        _mk_multi("t2-strong", "Tech", 6, "Awaria globalnej chmury sparaliżowała usługi bankowe", "Operator potwierdził problem z konfiguracją sieci."),
    ]
    selected_strong = select_news_clusters(
        clusters_strong_tech, max_cards=10, min_per_category=1, max_per_category=4
    )
    assert {"t1", "t2-strong"}.issubset({c.cluster_id for c in selected_strong})


def test_title_clickbait_penalty_distinguishes_concrete_verdict_from_curiosity_gap() -> None:
    # Konkretny tytuł zaczynający się od "Jest wyrok..." z pełną informacją w drugim zdaniu -> 0 kary.
    concrete = "Jest wyrok sądu w sprawie Władysława Teofila Bartoszewskiego. Wiceszef MSZ stracił stanowisko"
    assert title_clickbait_penalty(concrete) == 0

    # Typowe ucięte clickbait-gapy muszą dostać >= 3 kary.
    teasers = [
        "Śledztwo ws. Daniela Obajtka. Jest decyzja prokuratury",
        "Kara dla właściciela sklepów RTV Euro AGD. Jest decyzja UOKiK",
        "Sąd zdecydował w sprawie Bartoszewskiego",
        "Wiceszef MSZ ma zapłacić kilkanaście milionów złotych. Sąd apelacyjny podjął decyzję",
    ]
    for teaser in teasers:
        assert title_clickbait_penalty(teaser) >= 3, f"Za niska kara dla: {teaser}"


def test_summarizer_prefers_headline_naming_dominant_entity_over_anonymous_title() -> None:
    # Reprodukcja realnego klastra Bartoszewskiego: anonimowy DGP vs konkretny Puls Biznesu i Bankier.
    bartoszewski_cluster = ArticleCluster(
        cluster_id="bartoszewski-real",
        category="Polska",
        articles=[
            _make_article(
                "Dziennik Gazeta Prawna",
                "Polska",
                "dziennik",
                "Wiceszef MSZ ma zapłacić kilkanaście milionów złotych. Sąd apelacyjny podjął decyzję",
                "Sąd Apelacyjny w Warszawie utrzymał w mocy wyrok nakazujący Władysławowi Teofilowi Bartoszewskiemu zapłatę ponad 13 mln zł.",
                "https://gazetaprawna.pl/b1",
                tier=1,
                publisher_group="Grupa Infor PL",
            ),
            _make_article(
                "Puls Biznesu",
                "Polska",
                "dziennik",
                "Jest wyrok sądu w sprawie Władysława Teofila Bartoszewskiego. Wiceszef MSZ stracił stanowisko",
                "Sąd Apelacyjny w Warszawie podtrzymał wyrok. Władysław Teofil Bartoszewski musi zwrócić ponad 13 mln zł i odszedł z MSZ.",
                "https://pb.pl/b2",
                tier=1,
                publisher_group="Bonnier",
            ),
            _make_article(
                "Bankier.pl",
                "Polska",
                "branzowe",
                "Apelacja Bartoszewskiego odrzucona. Premier przyjął dymisję wiceszefa MSZ",
                "Donald Tusk przyjął dymisję Władysława Teofila Bartoszewskiego po wyroku sądu.",
                "https://bankier.pl/b3",
                tier=2,
                publisher_group="Bonnier",
            ),
            _make_article(
                "WP Wiadomości",
                "Polska",
                "portal",
                "Sąd podtrzymał wyrok ws. Bartoszewskiego. Chodzi o ponad 13 mln zł",
                "Prawomocny wyrok wobec wiceszefa MSZ Władysława Teofila Bartoszewskiego.",
                "https://wp.pl/b4",
                tier=2,
                publisher_group="WP",
            ),
        ],
    )
    summarizer = DeterministicSummarizer()
    rep = summarizer.select_representative(bartoszewski_cluster)
    assert rep.source_name == "Puls Biznesu"
    assert "Bartoszewskiego" in rep.cleaned_title
    assert "stracił stanowisko" in rep.cleaned_title

    # Anonimowy tytuł ("Poseł dołącza...") przegrywa z tytułem wymieniającym Berkowicza.
    berkowicz_cluster = ArticleCluster(
        cluster_id="berkowicz-entity",
        category="Polska",
        articles=[
            _make_article(
                "TVN24",
                "Polska",
                "nadawca",
                "Poseł dołącza do nowej partii i twierdzi, że z dotychczasowej nie rezygnuje",
                "Konrad Berkowicz ogłosił współpracę z nowym ugrupowaniem Janusza Korwin-Mikkego.",
                "https://tvn24.pl/bk1",
                tier=2,
                publisher_group="WBD",
            ),
            _make_article(
                "Bankier.pl",
                "Polska",
                "branzowe",
                "Zmiany w Konfederacji. Konrad Berkowicz opuszcza Mentzena",
                "Poseł Konrad Berkowicz opuszcza Nową Nadzieję i dołącza do ugrupowania Korwin-Mikkego.",
                "https://bankier.pl/bk2",
                tier=2,
                publisher_group="Bonnier",
            ),
            _make_article(
                "Do Rzeczy",
                "Polska",
                "portal",
                "Konfederacja traci posła. Berkowicz zmienia ugrupowanie",
                "Konrad Berkowicz ogłosił decyzję w nagraniu opublikowanym w sieci.",
                "https://dorzeczy.pl/bk3",
                tier=2,
                publisher_group="PMPG",
            ),
        ],
    )
    rep_bk = summarizer.select_representative(berkowicz_cluster)
    assert "Berkowicz" in rep_bk.cleaned_title


def test_summarizer_lead_fallback_ignores_outlier_and_duplicate_title_lead() -> None:
    cluster = ArticleCluster(
        cluster_id="lead-fb",
        category="Gospodarka",
        articles=[
            _make_article(
                "DGP",
                "Gospodarka",
                "dziennik",
                "UOKiK ukarał sieć Euro-net kwotą 10 mln zł za utrudnianie kontroli",
                "UOKiK ukarał sieć Euro-net kwotą 10 mln zł za utrudnianie kontroli",  # identyczny z tytułem
                "https://dgp.pl/u1",
                tier=1,
            ),
            _make_article(
                "Puls Biznesu",
                "Gospodarka",
                "dziennik",
                "Kara 10 mln zł od UOKiK dla właściciela RTV Euro AGD",
                "Prezes UOKiK nałożył 10 mln zł kary na spółkę Euro-net, właściciela sieci RTV Euro AGD, za utrudnianie przeszukania w siedzibie firmy.",
                "https://pb.pl/u2",
                tier=1,
            ),
            _make_article(
                "RMF24",
                "Gospodarka",
                "nadawca",
                "UOKiK nakłada 10 mln zł kary na właściciela RTV Euro AGD",
                "Spółka nie przekazała na czas służbowych telefonów kontrolerom urzędu.",
                "https://rmf24.pl/u3",
                tier=2,
            ),
            _make_article(
                "Outlier Dziennik",
                "Gospodarka",
                "dziennik",
                "Nowe taryfy energetyczne dla odbiorców przemysłowych od maja",
                "Bardzo długi lead o zupełnie innym temacie energetycznym, który jako outlier nie może być użyty jako fallback w klastrze UOKiK.",
                "https://outlier.pl/energy",
                tier=1,
            ),
        ],
    )
    content = DeterministicSummarizer().summarize_cluster(cluster)
    assert "Euro-net" in content.what_happened or "RTV Euro AGD" in content.what_happened
    assert "taryfy energetyczne" not in content.what_happened
    assert "zupełnie innym temacie" not in content.what_happened


def test_select_news_clusters_blocks_near_duplicate_cards_in_same_category() -> None:
    dup_a = ArticleCluster(
        cluster_id="dup-a",
        category="Gospodarka",
        articles=[
            _make_article("S1", "Gospodarka", "dziennik", "Podwyżki w Biedronce od stycznia 2027 roku dla pracowników", "Sieć Biedronka wyda 381 mln zł na wzrost wynagrodzeń i premii kasjerów.", "https://s1.pl/b", tier=1, publisher_group="G1"),
            _make_article("S2", "Gospodarka", "portal", "Biedronka podnosi pensje pracowników od stycznia 2027", "Zmiany obejmą blisko 90 tys. pracowników sklepów i magazynów.", "https://s2.pl/b", tier=2, publisher_group="G2"),
            _make_article("S3", "Gospodarka", "portal", "Nowe stawki wynagrodzeń w Biedronce od nowego roku", "Premie i podwyżki dla kasjerów oraz magazynierów sieci.", "https://s3.pl/b", tier=2, publisher_group="G3"),
        ],
    )
    dup_b = ArticleCluster(
        cluster_id="dup-b",
        category="Gospodarka",
        articles=[
            _make_article("S4", "Gospodarka", "portal", "Podwyżki w Biedronce od stycznia 2027 roku. Nowe premie", "Sieć Biedronka zwiększy wydatki na pensje pracowników o 381 mln zł.", "https://s4.pl/b", tier=2, publisher_group="G4"),
            _make_article("S5", "Gospodarka", "portal", "Biedronka podnosi wynagrodzenia pracowników od 2027 roku", "Blisko 90 tys. osób otrzyma wyższe pensje i premie w sklepach.", "https://s5.pl/b", tier=2, publisher_group="G5"),
        ],
    )
    distinct = ArticleCluster(
        cluster_id="distinct-uokik",
        category="Gospodarka",
        articles=[
            _make_article("U1", "Gospodarka", "dziennik", "UOKiK ukarał operatora telekomunikacyjnego karą 20 mln zł", "Urząd zakwestionował jednostronne zmiany w warunkach abonamentu.", "https://u1.pl/u", tier=1, publisher_group="G6"),
            _make_article("U2", "Gospodarka", "portal", "Kara UOKiK dla firmy telekomunikacyjnej za klauzule", "Decyzja dotyczy nieuczciwych opłat naliczanych klientom.", "https://u2.pl/u", tier=2, publisher_group="G7"),
        ],
    )

    selected = select_news_clusters(
        [dup_a, dup_b, distinct],
        max_cards=3,
        min_per_category=1,
        max_per_category=4,
    )
    ids = [c.cluster_id for c in selected]
    assert "dup-a" in ids
    assert "dup-b" not in ids
    assert "distinct-uokik" in ids


def test_resolve_cluster_category_tie_breaker_and_dedup_by_outlet() -> None:
    articles_tie = [
        _make_article(
            "Portal Polska",
            "Polska",
            "portal",
            "Nowe regulacje energetyczne dla przemysłu",
            "Zmiany w opłatach sieciowych dla przedsiębiorstw.",
            "https://portal.pl/en1",
            tier=2,
            publisher_group="P1",
        ),
        _make_article(
            "Dziennik Gospodarka",
            "Gospodarka",
            "dziennik",
            "Regulacje energetyczne dla przemysłu wchodzą w życie",
            "Nowe zasady rozliczeń obejmą największych odbiorców energii.",
            "https://dziennik.pl/en2",
            tier=1,
            publisher_group="P2",
        ),
    ]
    assert _resolve_cluster_category(articles_tie) == "Gospodarka"


def test_filter_noise_edge_cases_preserves_policy_and_drops_fillers() -> None:
    fillers = [
        _make_article("A", "Gospodarka", "portal", "Kalendarz dni wolnych od pracy w 2027 roku", "Kiedy wziąć urlop?", "https://a.pl/dni-wolne"),
        _make_article("A", "Gospodarka", "portal", "Niedziela handlowa: czy sklepy są otwarte w ten weekend?", "Sprawdź listę.", "https://a.pl/niedziela"),
        _make_article("A", "Gospodarka", "portal", "Ceny paliwa na piątek. Ile zapłacimy za tankowanie?", "Sprawdź stawki.", "https://a.pl/paliwa-pt"),
        _make_article("A", "Gospodarka", "portal", "Kurs walut NBP na poniedziałek", "Średnie kursy walut.", "https://a.pl/nbp-kursy"),
        _make_article("A", "Polska", "portal", "Poszukiwany 16-latek. Wyszedł z domu i nie wrócił", "Komunikat policji.", "https://a.pl/zaginiony"),
    ]
    keepers = [
        _make_article("PB", "Gospodarka", "dziennik", "Rząd zmienia stawki akcyzy na paliwa od nowego roku", "Projekt ustawy zakłada stopniowe wygaszanie tarczy cenowej.", "https://pb.pl/akcyza", tier=1),
        _make_article("Bankier", "Gospodarka", "branzowe", "RPP zdecydowała w sprawie stóp procentowych NBP", "Główna stopa referencyjna pozostała bez zmian.", "https://bankier.pl/stopy-nbp", tier=1),
        _make_article("DW", "Świat", "nadawca", "Unia Europejska wprowadza nowe sankcje energetyczne wobec Rosji", "Decyzja obejmuje kolejne spółki transportowe i banki.", "https://dw.com/sankcje", tier=2),
    ]
    kept, _ = filter_noise_articles([*fillers, *keepers])
    assert {a.url for a in kept} == {a.url for a in keepers}


def test_summarizer_caps_lead_to_short_excerpt_and_sets_attribution() -> None:
    summarizer = DeterministicSummarizer()

    # 1. Długi lead reprezentanta zostaje przycięty do <= 2 zdań i <= 260 znaków,
    #    a atrybucja wskazuje dokładnie reprezentanta.
    long_lead = (
        "Pierwsze zdanie opisuje główną decyzję regulatora rynku finansowego w Warszawie oraz jej bezpośredni wpływ na banki komercyjne i klientów indywidualnych. "
        "Drugie zdanie wyjaśnia harmonogram wdrażania nowych wymogów kapitałowych zaplanowany na najbliższe kwartały. "
        "Trzecie zdanie nie powinno się już zmieścić w krótkim fragmencie depeszy na karcie."
    )
    direct_cluster = ArticleCluster(
        cluster_id="short-lead-direct",
        category="Gospodarka",
        articles=[
            _make_article(
                "Puls Biznesu",
                "Gospodarka",
                "dziennik",
                "KNF wprowadza nowe wymogi kapitałowe dla banków komercyjnych",
                long_lead,
                "https://www.pb.pl/knf-wymogi",
                tier=1,
            ),
            _make_article(
                "Bankier.pl",
                "Gospodarka",
                "branzowe",
                "Nowe wymogi kapitałowe KNF dla banków od przyszłego roku",
                "Krótki opis decyzji nadzorcy.",
                "https://www.bankier.pl/knf-wymogi",
                tier=2,
            ),
        ],
    )
    direct_content = summarizer.summarize_cluster(direct_cluster)
    assert len(direct_content.what_happened) <= 260
    assert "Trzecie zdanie" not in direct_content.what_happened
    assert direct_content.lead_source_name == "Puls Biznesu"
    assert direct_content.lead_source_url == "https://www.pb.pl/knf-wymogi"

    # 2. Gdy reprezentant ma lead identyczny z tytułem i następuje fallback,
    #    atrybucja wskazuje faktyczne źródło cytowanego fragmentu.
    fallback_cluster = ArticleCluster(
        cluster_id="short-lead-fallback",
        category="Polska",
        articles=[
            _make_article(
                "Rzeczpospolita",
                "Polska",
                "dziennik",
                "Sejm przyjął nowelizację ustawy o usługach cyfrowych w Polsce",
                "Sejm przyjął nowelizację ustawy o usługach cyfrowych w Polsce",
                "https://www.rp.pl/cyfrowe-rep",
                tier=1,
            ),
            _make_article(
                "Dziennik Gazeta Prawna",
                "Polska",
                "dziennik",
                "Nowelizacja ustawy o usługach cyfrowych przyjęta przez Sejm",
                "Posłowie uchwalili nowe przepisy regulujące działanie platform internetowych oraz obowiązki usuwania nielegalnych treści w sieci.",
                "https://www.gazetaprawna.pl/cyfrowe-fb",
                tier=1,
            ),
        ],
    )
    fb_content = summarizer.summarize_cluster(fallback_cluster)
    assert fb_content.lead_source_name == "Dziennik Gazeta Prawna"
    assert fb_content.lead_source_url == "https://www.gazetaprawna.pl/cyfrowe-fb"
    assert "Posłowie uchwalili" in fb_content.what_happened
    assert len(fb_content.what_happened) <= 260


def test_filter_noise_drops_holiday_store_hours_but_keeps_retail_business_news() -> None:
    noisy_store_hours = [
        _make_article(
            "DGP",
            "Polska",
            "dziennik",
            "Biedronka i Lidl są dziś w sylwestra otwarte najdłużej – do której. Do jakich godzin 31.12.2026 i w jakich sklepach można zrobić zakupy",
            "Sprawdź godziny otwarcia sklepów przed końcem roku.",
            "https://dgp.pl/sklepy-sylwester",
        ),
        _make_article(
            "Portal",
            "Polska",
            "portal",
            "Godziny otwarcia sklepów w Nowy Rok. Czy Żabka i Dino są otwarte?",
            "Lista placówek.",
            "https://portal.pl/sklepy-nowy-rok",
        ),
        _make_article(
            "Portal",
            "Gospodarka",
            "portal",
            "Gdzie zrobić zakupy w święta? Sprawdź, do której otwarte są galerie",
            "Poradnik zakupowy.",
            "https://portal.pl/zakupy-swieta",
        ),
    ]
    real_retail_news = [
        _make_article(
            "DGP",
            "Gospodarka",
            "dziennik",
            "Podwyżki w Biedronce od 1 stycznia 2027 roku. Zmiany obejmą blisko 90 tys. osób",
            "Sieć wyda 381 mln zł na wzrost płac i nowy system premiowy.",
            "https://dgp.pl/biedronka-podwyzki",
            tier=1,
        ),
        _make_article(
            "PB",
            "Gospodarka",
            "dziennik",
            "UOKiK ukarał właściciela sklepów RTV Euro AGD kwotą 10 mln zł",
            "Kara dotyczy utrudniania przeszukania przez kontrolerów urzędu.",
            "https://pb.pl/uokik-rtv",
            tier=1,
        ),
    ]
    kept, _ = filter_noise_articles([*noisy_store_hours, *real_retail_news])
    assert {a.url for a in kept} == {a.url for a in real_retail_news}


def test_tragedy_blotter_detection_and_systemic_event_safeguard() -> None:
    bus_crash = ArticleCluster(
        cluster_id="bus-turkey",
        category="Świat",
        articles=[
            _make_article("RMF24", "Świat", "nadawca", "Tragedia w Turcji. Autokar z pasażerami stoczył się z nasypu", "W wypadku autokaru zginęło kilka osób.", "https://rmf.pl/t1"),
            _make_article("Onet", "Świat", "portal", "Wypadek autokaru w Turcji. Pojazd stoczył się ze skarpy", "Tragedia na drodze w prowincji Antalya.", "https://onet.pl/t2"),
        ],
    )
    assert is_tragedy_blotter_cluster(bus_crash) is True

    leverkusen = ArticleCluster(
        cluster_id="leverkusen-house",
        category="Świat",
        articles=[
            _make_article("DW", "Świat", "nadawca", "Tragedia w Leverkusen: Nie żyje osiem osób po wybuchu w domu", "Eksplozja w budynku mieszkalnym.", "https://dw.com/l1"),
            _make_article("TVN24", "Świat", "nadawca", "Rośnie liczba ofiar zawalenia domu w Leverkusen", "Pożar i wybuch w budynku mieszkalnym w Niemczech.", "https://tvn24.pl/l2"),
        ],
    )
    assert is_tragedy_blotter_cluster(leverkusen) is True

    domestic_tragedy = ArticleCluster(
        cluster_id="slask-tragedy",
        category="Polska",
        articles=[
            _make_article("Polsat", "Polska", "nadawca", "Są wstępne ustalenia śledczych po tragedii na Śląsku. Podano przypuszczalną przyczynę śmierci dzieci", "Prokuratura bada okoliczności śmierci dzieci.", "https://polsat.pl/s1"),
            _make_article("WP", "Polska", "portal", "Tragedia na Śląsku. Biegli wskazali przyczynę śmierci dzieci", "Ustalenia po sekcji zwłok.", "https://wp.pl/s2"),
        ],
    )
    assert is_tragedy_blotter_cluster(domestic_tragedy) is True

    avalanche = ArticleCluster(
        cluster_id="avalanche",
        category="Polska",
        articles=[
            _make_article("RMF24", "Polska", "nadawca", "Polscy wspinacze porwani przez lawinę. Akcja ratunkowa trwała całą noc", "Ratownicy dotarli do poszkodowanych nad ranem.", "https://rmf.pl/a1"),
            _make_article("TVN24", "Polska", "nadawca", "Lawina porwała polskich wspinaczy. Zakończyła się akcja ratunkowa", "Wszyscy wspinacze zostali ewakuowani.", "https://tvn24.pl/a2"),
        ],
    )
    assert is_tragedy_blotter_cluster(avalanche) is True

    # Zabezpieczenie systemowe: atak rakietowy / katastrofa lotnicza / gospodarka NIE mogą być karane.
    ukraine_strike = ArticleCluster(
        cluster_id="ukraine-missile",
        category="Świat",
        articles=[
            _make_article("Defence24", "Świat", "branzowe", "Tragedia w Kijowie po nocnym ataku rakietowym Rosji na Ukrainę", "Uderzenia objęły elektrownie i infrastrukturę krytyczną.", "https://d24.pl/u1", tier=1),
            _make_article("DW", "Świat", "nadawca", "Atak rakietowy Rosji na Ukrainę. Zniszczenia w budynkach mieszkalnych", "Są ofiary nocnego ostrzału.", "https://dw.com/u2"),
        ],
    )
    assert is_tragedy_blotter_cluster(ukraine_strike) is False

    inflation = ArticleCluster(
        cluster_id="gus-cpi",
        category="Gospodarka",
        articles=[
            _make_article("PB", "Gospodarka", "dziennik", "GUS podał wstępne dane o grudniowej inflacji", "Ceny wzrosły o 2,6 proc. rok do roku.", "https://pb.pl/cpi1", tier=1),
            _make_article("Bankier", "Gospodarka", "branzowe", "Szybki szacunek inflacji GUS za grudzień", "Odczyt okazał się wyższy od prognoz.", "https://bankier.pl/cpi2"),
        ],
    )
    assert is_tragedy_blotter_cluster(inflation) is False


def test_select_news_clusters_applies_tragedy_blotter_soft_penalty() -> None:
    # 8 wydawców kroniki wypadkowej: 8.0 * 0.55 = 4.4
    bus_crash = ArticleCluster(
        cluster_id="bus-8",
        category="Świat",
        articles=[
            _make_article(
                f"B{i}",
                "Świat",
                "portal",
                "Tragedia w Turcji. Autokar z pasażerami stoczył się z nasypu",
                "W wypadku autokaru są ofiary śmiertelne i ranni.",
                f"https://b{i}.pl/bus",
                tier=2,
                publisher_group=f"PubB{i}",
            )
            for i in range(8)
        ],
    )
    # 5 wydawców twardego faktu makro: 5.0
    macro = ArticleCluster(
        cluster_id="macro-5",
        category="Gospodarka",
        articles=[
            _make_article(
                f"M{i}",
                "Gospodarka",
                "portal",
                "GUS podał wstępne dane o grudniowej inflacji w Polsce",
                "Według szybkiego szacunku ceny wzrosły lekko w końcówce roku.",
                f"https://m{i}.pl/cpi",
                tier=2,
                publisher_group=f"PubM{i}",
            )
            for i in range(5)
        ],
    )
    selected = select_news_clusters(
        [bus_crash, macro],
        max_cards=2,
        min_per_category=1,
        max_per_category=4,
    )
    assert [c.cluster_id for c in selected] == ["macro-5", "bus-8"]


def test_select_news_clusters_stops_before_10_on_quiet_day_below_min_extra_score() -> None:
    def _mk(cid: str, cat: str, pubs: int, title: str, lead: str, tier: int = 2) -> ArticleCluster:
        return ArticleCluster(
            cluster_id=cid,
            category=cat,  # type: ignore[arg-type]
            articles=[
                _make_article(
                    f"S{cid}{i}",
                    cat,
                    "portal",
                    title,
                    lead,
                    f"https://{cid}{i}.pl/a",
                    tier=tier,
                    publisher_group=f"G{cid}{i}",
                )
                for i in range(pubs)
            ],
        )

    strong = [
        _mk("p1", "Polska", 5, "Sejm uchwalił reformę finansowania samorządów", "Nowe zasady podziału podatków wejdą od stycznia."),
        _mk("p2", "Polska", 4, "Trybunał wydał prawomocny wyrok w sprawie spółek", "Orzeczenie zmienia praktykę organów nadzoru."),
        _mk("s1", "Świat", 5, "UE zatwierdziła nowe cła na import pojazdów elektrycznych", "Decyzja Brukseli obowiązuje wszystkie państwa członkowskie."),
        _mk("s2", "Świat", 4, "USA przedłużyły zakaz oprogramowania z Chin w autach", "Regulacje mają obowiązywać co najmniej do 2042 roku."),
        _mk("g1", "Gospodarka", 5, "GUS opublikował wstępny odczyt inflacji za grudzień", "Dynamika cen przyspieszyła lekko w ujęciu rocznym."),
        _mk("g2", "Gospodarka", 4, "Co dziesiąta hipoteka trafia do cudzoziemców w Polsce", "Dane bankowe pokazują rosnący udział obcokrajowców."),
        _mk("t1", "Tech", 4, "Anthropic zablokował próbę cyberataku na infrastrukturę AI", "Firma opublikowała raport o wektorze włamania."),
    ]
    weak_fillers = [
        _mk("w1", "Polska", 2, "Nowy rozkład jazdy autobusów podmiejskich w powiecie", "Samorząd lokalny uruchamia dwie dodatkowe linie."),
        _mk("w2", "Gospodarka", 2, "Sieć kawiarni otwiera pięć nowych lokali w galeriach", "Spółka zapowiada dalszą ekspansję w przyszłym roku."),
        _mk("w3", "Tech", 2, "Aktualizacja komunikatora poprawia kolor ikon w menu", "Drobna zmiana wizualna w aplikacji mobilnej."),
    ]

    # W cichy dzień: 7 mocnych tematów (>= 3.0) wchodzi, a 3 słabe (< 3.0) NIE dopychają do 10.
    selected_quiet = select_news_clusters(
        [*strong, *weak_fillers],
        max_cards=10,
        min_cards=6,
        min_extra_score=3.0,
        min_per_category=1,
        max_per_category=4,
    )
    assert len(selected_quiet) == 7
    assert {c.cluster_id for c in selected_quiet} == {c.cluster_id for c in strong}

    # Gdy mocnych jest tylko 4, a słabych 3 -> dobiera do min_cards=6 (nie spada poniżej 6).
    selected_floor = select_news_clusters(
        [*strong[:4], *weak_fillers],
        max_cards=10,
        min_cards=6,
        min_extra_score=3.0,
        min_per_category=1,
        max_per_category=4,
    )
    assert len(selected_floor) == 6


def test_state_rolling_three_day_history_catches_day_three_repeat_and_prunes_day_four(
    tmp_path: Path,
) -> None:
    state_path = tmp_path / "state.json"

    def _cluster_for_day(cid: str, title: str, lead: str, url: str) -> ArticleCluster:
        return ArticleCluster(
            cluster_id=cid,
            category="Świat",
            articles=[
                _make_article("DW", "Świat", "nadawca", title, lead, url, tier=2, publisher_group="DW"),
                _make_article("TVN24", "Świat", "nadawca", title, lead, f"{url}-2", tier=2, publisher_group="WBD"),
            ],
        )

    c_day1 = _cluster_for_day(
        "d1-lev",
        "Wybuch w budynku mieszkalnym w Leverkusen w Niemczech",
        "Służby prowadzą akcję ratunkową pod gruzami kamienicy.",
        "https://dw.com/lev-d1",
    )
    c_day2 = _cluster_for_day(
        "d2-nato",
        "Szczyt ministrów obrony NATO przyjął nowe plany dla wschodniej flanki",
        "Sojusznicy zwiększają wspólne zakupy systemów przeciwlotniczych.",
        "https://dw.com/nato-d2",
    )
    c_day3 = _cluster_for_day(
        "d3-trade",
        "Komisja Europejska ogłosiła pakiet umów handlowych z Azją",
        "Porozumienie znosi bariery celne dla europejskich eksporterów.",
        "https://dw.com/trade-d3",
    )
    c_day4 = _cluster_for_day(
        "d4-energy",
        "Niemcy uruchamiają nową linię przesyłową energii z Morza Północnego",
        "Inwestycja zwiększy stabilność dostaw prądu na południu kraju.",
        "https://dw.com/energy-d4",
    )

    base_ed = build_edition_from_articles(
        articles=c_day1.articles,
        threshold=0.32,
        now=datetime(2026, 12, 30, 6, 0, tzinfo=timezone(timedelta(hours=1))),
    )
    s1 = save_state(state_path, base_ed.model_copy(update={"edition_date": "2026-12-28"}), [c_day1])
    s2 = save_state(state_path, base_ed.model_copy(update={"edition_date": "2026-12-29"}), [c_day2], prev_state=s1)
    s3 = save_state(state_path, base_ed.model_copy(update={"edition_date": "2026-12-30"}), [c_day3], prev_state=s2)

    assert [h.edition_date for h in s3.history] == ["2026-12-30", "2026-12-29", "2026-12-28"]
    assert "https://dw.com/lev-d1" in s3.canonical_urls

    # Dzień 3.5: powracające Leverkusen (z 28.12) jest nadal wykrywane w 3-dniowym oknie stanu!
    c_lev_again = _cluster_for_day(
        "d4-lev-repeat",
        "Zawalony budynek w Leverkusen. Liczba ofiar po wybuchu w Niemczech",
        "Prokuratura bada przyczyny wybuchu w kamienicy w Leverkusen.",
        "https://dw.com/lev-d4",
    )
    c_fresh = _cluster_for_day(
        "d4-fresh",
        "Bank Centralny Japonii podniósł główną stopę procentową",
        "Decyzja ma na celu ustabilizowanie kursu jena i inflacji.",
        "https://dw.com/boj-d4",
    )
    selected = select_news_clusters(
        [c_lev_again, c_fresh],
        max_cards=2,
        min_per_category=1,
        max_per_category=4,
        prev_state=s3,
    )
    assert [c.cluster_id for c in selected] == ["d4-fresh", "d4-lev-repeat"]

    # Zapis 4. dnia odcina najstarszy dzień (28.12), zostawiając 3 najnowsze dni.
    s4 = save_state(state_path, base_ed.model_copy(update={"edition_date": "2026-12-31"}), [c_day4], prev_state=s3)
    assert [h.edition_date for h in s4.history] == ["2026-12-31", "2026-12-30", "2026-12-29"]
    assert "https://dw.com/lev-d1" not in s4.canonical_urls

    # Migracja starego state.json bez pola `history`.
    legacy_state = EditionState(
        updated_at="2026-12-30T06:00:00+01:00",
        edition_date="2026-12-30",
        cluster_hashes=[compute_cluster_hash(c_day3)],
        canonical_urls=["https://dw.com/trade-d3"],
        card_fingerprints=["Komisja Europejska ogłosiła pakiet umów handlowych z Azją"],
    )
    migrated = save_state(
        state_path,
        base_ed.model_copy(update={"edition_date": "2026-12-31"}),
        [c_day4],
        prev_state=legacy_state,
    )
    assert [h.edition_date for h in migrated.history] == ["2026-12-31", "2026-12-30"]
    assert "https://dw.com/trade-d3" in migrated.canonical_urls


def test_freshness_multiplier_decays_older_stories_gently() -> None:
    now = datetime(2026, 12, 31, 6, 0, tzinfo=timezone.utc)
    assert freshness_multiplier(now - timedelta(hours=6), now) == pytest.approx(1.0)
    assert freshness_multiplier(now - timedelta(hours=18), now) == pytest.approx(1.0)
    assert freshness_multiplier(now - timedelta(hours=20), now) == pytest.approx(0.92)
    assert freshness_multiplier(now - timedelta(hours=25), now) == pytest.approx(0.80)
    assert freshness_multiplier(now - timedelta(hours=25), None) == pytest.approx(1.0)

    def _aged_cluster(cid: str, pubs: int, age_h: int, title: str, lead: str) -> ArticleCluster:
        return ArticleCluster(
            cluster_id=cid,
            category="Gospodarka",
            articles=[
                _make_article(
                    f"S{cid}{i}",
                    "Gospodarka",
                    "portal",
                    title,
                    lead,
                    f"https://{cid}{i}.pl/x",
                    tier=2,
                    publisher_group=f"P{cid}{i}",
                ).model_copy(update={"published_at": now - timedelta(hours=age_h)})
                for i in range(pubs)
            ],
        )

    # Przy równej liczbie wydawców (4 vs 4), świeży wygrywa z 25-godzinnym (4.0 vs 3.2).
    old_4 = _aged_cluster("old-4", 4, 25, "Stary komunikat o eksporcie przemysłowym", "Dane z przedwczorajszego wieczora o handlu.")
    fresh_4 = _aged_cluster("fresh-4", 4, 4, "GUS opublikował wstępny odczyt inflacji", "Ceny konsumpcyjne wzrosły lekko w grudniu.")
    # Duży temat sprzed 22h (8 * 0.92 = 7.36) nadal pewnie wygrywa z mniejszym świeżym (4.0).
    big_22h = _aged_cluster("big-22h", 8, 22, "RPP ogłosiła decyzję w sprawie stóp procentowych", "Rada Polityki Pieniężnej zmieniła parametry polityki.")

    selected = select_news_clusters(
        [old_4, fresh_4, big_22h],
        max_cards=3,
        min_per_category=1,
        max_per_category=4,
        now_utc=now,
    )
    assert [c.cluster_id for c in selected] == ["big-22h", "fresh-4", "old-4"]




