"""Warstwa abstrakcji podsumowań (wzorzec Strategy) dla pipeline'u Sedno."""

from __future__ import annotations

import json
import logging
import os
import re
import time
from abc import ABC, abstractmethod
from typing import Optional
from urllib.parse import urlparse

import httpx

from config import (
    LLM_DEFAULT_DELAY_SECONDS,
    LLM_MIN_SUMMARY_CHARS,
    LLM_RETRY_DELAY_SECONDS,
    LLM_TEMPERATURE,
    LLM_TIMEOUT_SECONDS,
    PROFILE_PRIORITY,
)
from models import ArticleCluster, CardContent, EditionMode, RawArticle

logger = logging.getLogger(__name__)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+")
_CODE_FENCE_START_RE = re.compile(r"^```(?:json)?\s*", flags=re.IGNORECASE)
_CODE_FENCE_END_RE = re.compile(r"\s*```$")
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})

LLM_SYSTEM_PROMPT = """Jesteś neutralnym redaktorem polskiej depeszy agencyjnej „Sedno”.
Twoim zadaniem jest opracowanie suchego, bezstronnego streszczenia jednego wydarzenia na podstawie wyłącznie przekazanych nagłówków i leadów RSS.

Zasady bezwzględne:
1. Zwróć WYŁĄCZNIE poprawny obiekt JSON — bez żadnego komentarza przed/po ani bloków markdown.
2. Wymagane pola JSON:
   - "headline": suchy, bezstronny nagłówek agencyjny po polsku (maks. 90 znaków, bez clickbaitu, bez wykrzykników, bez pytajników retorycznych).
   - "summary": dokładnie 2–3 krótkie zdania samych zweryfikowanych faktów w stylu depeszy PAP (zero przymiotników oceniających i komentarzy).
   - "why_it_matters": 1 krótkie, konkretne zdanie wyjaśniające praktyczne znaczenie lub kontekst (np. wpływ na portfel, prawo, bezpieczeństwo, gospodarkę) ALBO null, jeśli temat jest oczywisty lub ma charakter wyłącznie informacyjny/zdarzeniowy (nie wymyślaj znaczenia na siłę).
3. Zasada anty-halucynacyjna: możesz korzystać WYŁĄCZNIE z faktów obecnych w dostarczonych źródłach. Zakaz dopowiadania liczb, dat, nazwisk i cytatów spoza wejścia.
4. Nie dodawaj linków ani nazw źródeł — są one dołączane oddzielnie przez system.
"""


def is_local_llm_url(base_url: str) -> bool:
    """Sprawdza, czy endpoint LLM wskazuje na lokalny serwer (np. Ollama)."""
    parsed = urlparse(base_url.strip())
    host = (parsed.hostname or "").lower()
    return host in _LOCAL_HOSTS


def _parse_delay_seconds(raw_value: Optional[str], default: float) -> float:
    if raw_value is None or not raw_value.strip():
        return default
    try:
        return max(0.0, float(raw_value.strip()))
    except ValueError:
        logger.warning(
            "Nieprawidłowa wartość LLM_DELAY_SECONDS=%r — używam domyślnej %.1f s.",
            raw_value,
            default,
        )
        return default


def truncate_sentences(
    text: str, max_sentences: int = 3, max_chars: int = 420
) -> str:
    """Przycina lead do maksymalnie 2–3 pełnych zdań bez urywania wyrazów."""
    cleaned = " ".join(text.split()).strip()
    if not cleaned:
        return ""

    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(cleaned) if s.strip()]
    selected: list[str] = []
    total_len = 0

    for sentence in sentences:
        if len(selected) >= max_sentences:
            break
        projected = total_len + len(sentence) + (1 if selected else 0)
        if selected and projected > max_chars:
            break
        selected.append(sentence)
        total_len = projected

    result = " ".join(selected) if selected else cleaned
    if len(result) > max_chars:
        cut = result[: max_chars - 1].rsplit(" ", 1)[0].rstrip(",;:-")
        result = f"{cut}…"

    if result and result[-1] not in ".!?…":
        result += "."

    return result


class BaseSummarizer(ABC):
    """Bazowy interfejs strategii streszczania klastra artykułów."""

    mode: EditionMode

    @property
    def request_delay_seconds(self) -> float:
        return 0.0

    @abstractmethod
    def summarize_cluster(self, cluster: ArticleCluster) -> CardContent:
        """Zwraca zwięzłą, neutralną treść karty bez linków źródłowych."""


class DeterministicSummarizer(BaseSummarizer):
    """Domyślna strategia 100% deterministyczna (0 zależności od AI)."""

    mode: EditionMode = "deterministic"

    def _title_score(self, article: RawArticle) -> tuple[int, int, int, int]:
        title = article.cleaned_title
        profile_rank = PROFILE_PRIORITY.get(article.profile, 99)
        punctuation_penalty = title.count("!") * 2 + title.count("?")
        ideal_len_distance = abs(len(title) - 62)
        return (profile_rank, punctuation_penalty, ideal_len_distance, len(title))

    def _select_best_title(self, cluster: ArticleCluster) -> str:
        candidates = [a for a in cluster.articles if a.cleaned_title]
        if not candidates:
            return cluster.articles[0].original_title
        best = min(candidates, key=self._title_score)
        return best.cleaned_title

    def _select_best_lead(self, cluster: ArticleCluster, chosen_title: str) -> str:
        title_norm = chosen_title.lower().strip(" .!?")
        candidates: list[tuple[int, int, str]] = []

        for article in cluster.articles:
            lead = article.cleaned_lead.strip()
            if not lead:
                continue
            lead_norm = lead.lower().strip(" .!?")
            if lead_norm == title_norm:
                continue
            truncated = truncate_sentences(lead, max_sentences=3, max_chars=420)
            profile_rank = PROFILE_PRIORITY.get(article.profile, 99)
            candidates.append((-len(truncated), profile_rank, truncated))

        if candidates:
            candidates.sort()
            return candidates[0][2]

        return truncate_sentences(chosen_title, max_sentences=2, max_chars=240)

    def summarize_cluster(self, cluster: ArticleCluster) -> CardContent:
        title = self._select_best_title(cluster)
        what_happened = self._select_best_lead(cluster, title)
        return CardContent(
            title=title,
            what_happened=what_happened,
            why_it_matters=None,
            generated_by="deterministic",
        )


class OpenAICompatibleSummarizer(BaseSummarizer):
    """Strategia LLM zgodna z API OpenAI (`/chat/completions`).

    Obsługuje dostawców chmurowych (np. Gemini OpenAI endpoint, Groq, OpenRouter)
    oraz lokalną Ollamę. Zapewnia pauzę między kartami, 1 ponowienie przy HTTP 429/5xx
    oraz automatyczny fallback na `DeterministicSummarizer` przy dowolnym błędzie.
    """

    mode: EditionMode = "llm"

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        timeout_seconds: float = LLM_TIMEOUT_SECONDS,
        temperature: float = LLM_TEMPERATURE,
        delay_seconds: Optional[float] = None,
        retry_delay_seconds: float = LLM_RETRY_DELAY_SECONDS,
        transport: Optional[httpx.BaseTransport] = None,
    ) -> None:
        self.api_key = (
            os.getenv("LLM_API_KEY", "") if api_key is None else api_key
        ).strip()
        self.base_url = (
            (os.getenv("LLM_BASE_URL", "") if base_url is None else base_url)
            .strip()
            .rstrip("/")
        )
        self.model = (os.getenv("LLM_MODEL", "") if model is None else model).strip()
        self.timeout_seconds = timeout_seconds
        self.temperature = temperature
        self._delay_seconds = (
            _parse_delay_seconds(
                os.getenv("LLM_DELAY_SECONDS"), LLM_DEFAULT_DELAY_SECONDS
            )
            if delay_seconds is None
            else max(0.0, delay_seconds)
        )
        self.retry_delay_seconds = max(0.0, retry_delay_seconds)
        self._transport = transport
        self._fallback = DeterministicSummarizer()
        self._disabled_reason: Optional[str] = self._validate_config()

        if self._disabled_reason:
            logger.warning(
                "LLM wyłączony (%s) — wszystkie karty powstaną w trybie deterministycznym.",
                self._disabled_reason,
            )

    def _validate_config(self) -> Optional[str]:
        if not self.base_url:
            return "brak LLM_BASE_URL"
        if not self.model:
            return "brak LLM_MODEL"
        if not self.api_key and not is_local_llm_url(self.base_url):
            return "brak LLM_API_KEY dla zewnętrznego endpointu"
        return None

    @property
    def request_delay_seconds(self) -> float:
        if self._disabled_reason:
            return 0.0
        return self._delay_seconds

    def _build_user_prompt(self, cluster: ArticleCluster) -> str:
        lines = [f"Kategoria: {cluster.category}", "Materiały ze źródeł RSS:"]
        for idx, article in enumerate(cluster.articles, start=1):
            lines.append(
                f"{idx}. [{article.source_name}]\n"
                f"   Tytuł: {article.cleaned_title}\n"
                f"   Lead: {article.cleaned_lead or '(brak opisu)'}"
            )
        return "\n".join(lines)

    def _extract_json_object(self, raw_content: str) -> dict:
        text = raw_content.strip()
        if text.startswith("```"):
            text = _CODE_FENCE_START_RE.sub("", text)
            text = _CODE_FENCE_END_RE.sub("", text).strip()
        parsed = json.loads(text)
        if not isinstance(parsed, dict):
            raise ValueError("Odpowiedź LLM nie jest obiektem JSON.")
        return parsed

    def _parse_card_content(self, raw_content: str) -> CardContent:
        parsed = self._extract_json_object(raw_content)

        headline_raw = parsed.get("headline")
        summary_raw = parsed.get("summary")
        if not isinstance(headline_raw, str) or not headline_raw.strip():
            raise ValueError("Brak wymaganego pola 'headline' w odpowiedzi JSON.")
        if not isinstance(summary_raw, str) or not summary_raw.strip():
            raise ValueError("Brak wymaganego pola 'summary' w odpowiedzi JSON.")

        headline = " ".join(headline_raw.split()).strip()
        summary = " ".join(summary_raw.split()).strip()
        if len(summary) < LLM_MIN_SUMMARY_CHARS:
            raise ValueError(
                f"Pole 'summary' jest zbyt krótkie ({len(summary)} < {LLM_MIN_SUMMARY_CHARS} znaków)."
            )

        why_raw = parsed.get("why_it_matters")
        why_it_matters: Optional[str] = None
        if isinstance(why_raw, str):
            cleaned_why = " ".join(why_raw.split()).strip()
            if cleaned_why and cleaned_why.lower() != "null":
                why_it_matters = cleaned_why

        return CardContent(
            title=headline,
            what_happened=summary,
            why_it_matters=why_it_matters,
            generated_by="llm",
        )

    def _post_with_retry(
        self, client: httpx.Client, endpoint: str, headers: dict[str, str], payload: dict
    ) -> httpx.Response:
        max_attempts = 2  # 1 żądanie + maks. 1 ponowienie przy 429 / 5xx
        for attempt in range(1, max_attempts + 1):
            response = client.post(endpoint, headers=headers, json=payload)
            if (
                response.status_code == 429 or 500 <= response.status_code < 600
            ) and attempt < max_attempts:
                logger.warning(
                    "HTTP %d z API LLM — ponawiam raz po %.1f s.",
                    response.status_code,
                    self.retry_delay_seconds,
                )
                time.sleep(self.retry_delay_seconds)
                continue
            response.raise_for_status()
            return response

        raise RuntimeError("Nieoczekiwane zakończenie pętli ponowień LLM.")

    def summarize_cluster(self, cluster: ArticleCluster) -> CardContent:
        if self._disabled_reason:
            return self._fallback.summarize_cluster(cluster)

        endpoint = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "temperature": self.temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": LLM_SYSTEM_PROMPT},
                {"role": "user", "content": self._build_user_prompt(cluster)},
            ],
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        try:
            with httpx.Client(
                timeout=self.timeout_seconds, transport=self._transport
            ) as client:
                response = self._post_with_retry(client, endpoint, headers, payload)
            data = response.json()
            content_text = data["choices"][0]["message"]["content"]
            return self._parse_card_content(content_text)
        except Exception as exc:
            logger.warning(
                "Błąd wywołania LLM dla klastra %s (%s) — używam fallbacku deterministycznego.",
                cluster.cluster_id,
                exc,
            )
            return self._fallback.summarize_cluster(cluster)


def has_llm_config() -> bool:
    """Sprawdza, czy skonfigurowano minimalny zestaw zmiennych dla LLM."""
    base_url = os.getenv("LLM_BASE_URL", "").strip()
    model = os.getenv("LLM_MODEL", "").strip()
    api_key = os.getenv("LLM_API_KEY", "").strip()
    if not (base_url and model):
        return False
    return bool(api_key) or is_local_llm_url(base_url)


def get_summarizer(use_llm: bool = False) -> BaseSummarizer:
    """Fabryka strategii podsumowań.

    Domyślnie zawsze zwraca `DeterministicSummarizer`.
    Gdy `use_llm=True`, próbuje utworzyć `OpenAICompatibleSummarizer`;
    w razie braku klucza API lub zmiennych środowiskowych bezpiecznie
    wraca do `DeterministicSummarizer` bez przerywania działania.
    """
    if not use_llm:
        return DeterministicSummarizer()

    if not has_llm_config():
        logger.warning(
            "Flaga --use-llm aktywna, ale brak kompletnej konfiguracji (LLM_BASE_URL, LLM_MODEL, LLM_API_KEY) — przełączam na tryb deterministyczny."
        )
        return DeterministicSummarizer()

    return OpenAICompatibleSummarizer()
