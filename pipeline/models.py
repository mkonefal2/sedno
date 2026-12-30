"""Modele danych Pydantic v2 dla pipeline'u Sedno."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal, Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from config import TIER_WEIGHTS

Category = Literal["Polska", "Świat", "Gospodarka", "Tech"]
EditorialProfile = Literal[
    "dziennik", "nadawca", "portal", "branzowe", "think_tank"
]
SourceKind = Literal["news", "analysis"]
SourceTier = Literal[1, 2, 3]

_MULTI_PART_TLDS = frozenset(
    {
        "com.pl",
        "org.pl",
        "net.pl",
        "edu.pl",
        "gov.pl",
        "waw.pl",
        "info.pl",
        "biz.pl",
        "co.uk",
        "org.uk",
    }
)


_TRACKING_QUERY_PARAMS = frozenset(
    {
        "fbclid",
        "gclid",
        "dclid",
        "msclkid",
        "mc_cid",
        "mc_eid",
        "ref",
        "ref_src",
    }
)


def canonicalize_url(url: str) -> str:
    """Usuwa parametry śledzące i fragmenty, aby wykrywać te same artykuły między wydaniami."""
    raw = url.strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    scheme = (parsed.scheme or "https").lower()
    host = (parsed.hostname or "").lower().strip(".")
    if host.startswith("www."):
        host = host[4:]
    path = parsed.path.rstrip("/") or "/"
    filtered_query = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_QUERY_PARAMS
    ]
    query = urlencode(sorted(filtered_query))
    return urlunparse((scheme, host, path, "", query, ""))


def extract_outlet_domain(url: str) -> str:
    """Normalizuje URL do głównej domeny redakcji (bez subdomen działowych)."""
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower().strip(".")
    if host.startswith("www."):
        host = host[4:]
    if not host:
        return ""

    parts = host.split(".")
    if len(parts) <= 2:
        return host

    last_two = ".".join(parts[-2:])
    if last_two in _MULTI_PART_TLDS and len(parts) >= 3:
        return ".".join(parts[-3:])
    return last_two


class SourceConfig(BaseModel):
    """Pojedynczy kanał RSS wczytany z sources.yaml."""

    name: str = Field(min_length=1)
    category: Category
    profile: EditorialProfile
    kind: SourceKind
    tier: SourceTier
    publisher_group: str = Field(min_length=1)
    rss_url: str = Field(min_length=1)
    site_url: Optional[str] = None
    enabled: bool = True
    ci_enabled: bool = True
    fallback_rss_url: Optional[str] = None

    @field_validator("rss_url")
    @classmethod
    def validate_rss_url(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("rss_url musi zaczynać się od http:// lub https://")
        return value

    @field_validator("site_url", "fallback_rss_url")
    @classmethod
    def validate_optional_url(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and not value.startswith(("http://", "https://")):
            raise ValueError("URL musi zaczynać się od http:// lub https://")
        return value


class RawArticle(BaseModel):
    """Pojedynczy artykuł pobrany z kanału RSS (wyłącznie metadane i lead)."""

    model_config = ConfigDict(frozen=True)

    source_name: str
    category: Category
    profile: EditorialProfile
    kind: SourceKind = "news"
    tier: SourceTier = 2
    publisher_group: str = ""
    original_title: str
    cleaned_title: str
    cleaned_lead: str
    url: str
    published_at: datetime

    @property
    def outlet_domain(self) -> str:
        return extract_outlet_domain(self.url) or self.source_name.lower()

    @property
    def effective_publisher_group(self) -> str:
        return self.publisher_group.strip().lower() or self.outlet_domain


class ArticleCluster(BaseModel):
    """Grupa artykułów z różnych redakcji opisujących to samo wydarzenie."""

    cluster_id: str
    category: Category
    articles: list[RawArticle] = Field(min_length=1)

    @property
    def unique_source_count(self) -> int:
        return len({article.outlet_domain for article in self.articles})

    @property
    def unique_publisher_count(self) -> int:
        return len({article.effective_publisher_group for article in self.articles})

    @property
    def weighted_score(self) -> float:
        """Suma wag unikalnych grup wydawniczych w klastrze (najlepszy tier grupy)."""
        best_tier_by_group: dict[str, int] = {}
        for article in self.articles:
            group = article.effective_publisher_group
            if (
                group not in best_tier_by_group
                or article.tier < best_tier_by_group[group]
            ):
                best_tier_by_group[group] = article.tier
        return sum(
            TIER_WEIGHTS.get(tier, 1.0) for tier in best_tier_by_group.values()
        )

    @property
    def best_tier(self) -> int:
        return min(article.tier for article in self.articles)

    @property
    def profile_diversity(self) -> int:
        return len({article.profile for article in self.articles})

    @property
    def newest_published_at(self) -> datetime:
        return max(article.published_at for article in self.articles)


class CardContent(BaseModel):
    """Deterministyczna treść karty (bez linków źródłowych)."""

    title: str = Field(min_length=1)
    what_happened: str = Field(min_length=1)


class SourceItem(BaseModel):
    """Źródło dołączane deterministycznie do karty w latest.json."""

    name: str = Field(min_length=1)
    profile: EditorialProfile
    publisher_group: str = ""
    original_title: str = Field(min_length=1)
    url: str = Field(min_length=1)

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("url musi zaczynać się od http:// lub https://")
        return value


class Card(BaseModel):
    """Pojedyncza karta informacyjna w Torze 1 (Najważniejsze wydarzenia)."""

    id: str = Field(min_length=1)
    category: Category
    title: str = Field(min_length=1)
    what_happened: str = Field(min_length=1)
    source_count: int = Field(ge=1)
    publisher_count: int = Field(default=1, ge=1)
    sources: list[SourceItem] = Field(min_length=1)

    @model_validator(mode="after")
    def verify_source_count(self) -> "Card":
        if self.source_count != len(self.sources):
            raise ValueError(
                f"source_count ({self.source_count}) musi być równe len(sources) ({len(self.sources)})"
            )
        if self.publisher_count > self.source_count:
            raise ValueError(
                f"publisher_count ({self.publisher_count}) nie może być większe niż source_count ({self.source_count})"
            )
        return self


class AnalysisItem(BaseModel):
    """Pojedyncza analiza lub raport w Torze 2 (kind == 'analysis')."""

    id: str = Field(min_length=1)
    category: Category
    title: str = Field(min_length=1)
    what_happened: str = Field(min_length=1)
    source_name: str = Field(min_length=1)
    profile: EditorialProfile
    publisher_group: str = ""
    tier: SourceTier
    url: str = Field(min_length=1)
    published_at: str

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("url musi zaczynać się od http:// lub https://")
        return value

    @field_validator("published_at")
    @classmethod
    def validate_published_at(cls, value: str) -> str:
        datetime.fromisoformat(value)
        return value


class RegisteredSource(BaseModel):
    """Wpis rejestru monitorowanych źródeł publikowany w latest.json (źródło prawdy dla UI)."""

    name: str = Field(min_length=1)
    category: Category
    profile: EditorialProfile
    kind: SourceKind
    tier: SourceTier
    publisher_group: str = Field(min_length=1)
    url: str = Field(min_length=1)

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("url musi zaczynać się od http:// lub https://")
        return value


class Edition(BaseModel):
    """Pełny kontrakt danych zapisywany do web/public/data/latest.json."""

    edition_date: str
    generated_at: str
    next_edition_at: str
    mode: Literal["deterministic"] = "deterministic"
    cards: list[Card] = Field(max_length=10)
    analyses: list[AnalysisItem] = Field(default_factory=list, max_length=4)
    sources_registry: list[RegisteredSource] = Field(default_factory=list)

    @field_validator("edition_date")
    @classmethod
    def validate_edition_date(cls, value: str) -> str:
        date.fromisoformat(value)
        return value

    @field_validator("generated_at", "next_edition_at")
    @classmethod
    def validate_iso_datetime(cls, value: str) -> str:
        datetime.fromisoformat(value)
        return value


class EditionState(BaseModel):
    """Lekki stan zapisywany między kolejnymi wydaniami (deduplikacja / retencja topu)."""

    updated_at: str
    edition_date: str
    cluster_hashes: list[str] = Field(default_factory=list)
    canonical_urls: list[str] = Field(default_factory=list)
    analysis_ids: list[str] = Field(default_factory=list)
    analysis_urls: list[str] = Field(default_factory=list)
    card_fingerprints: list[str] = Field(default_factory=list)

    @field_validator("edition_date")
    @classmethod
    def validate_state_edition_date(cls, value: str) -> str:
        date.fromisoformat(value)
        return value

    @field_validator("updated_at")
    @classmethod
    def validate_state_updated_at(cls, value: str) -> str:
        datetime.fromisoformat(value)
        return value
