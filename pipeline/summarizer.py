"""Warstwa abstrakcji podsumowań (wzorzec Strategy) dla pipeline'u Sedno."""

from __future__ import annotations

import json
import logging
import os
import re
from abc import ABC, abstractmethod
from typing import Optional

import httpx

from config import PROFILE_PRIORITY
from models import ArticleCluster, CardContent, EditionMode, RawArticle

logger = logging.getLogger(__name__)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+")

LLM_SYSTEM_PROMPT = """Jesteś neutralnym redaktorem polskiego dziennika typu finite news "Sedno".
Twoje zadanie to stworzenie suchego, faktograficznego opisu jednego wydarzenia na podstawie przekazanych tytułów i krótkich leadów RSS.

Zasady bezwzględne:
1. Zwróć WYŁĄCZNIE poprawny obiekt JSON bez żadnego dodatkowego tekstu ani znaczników markdown.
2. Wymagane pola JSON:
   - "title": krótki, neutralny, pozbawiony emocji i clickbaitu nagłówek po polsku (maks. 90 znaków).
   - "what_happened": 2–3 zdania podsumowujące wyłącznie potwierdzone fakty z dostarczonych źródeł. Nie dopisuj opinii ani domysłów.
   - "why_it_matters": 1 zwięzłe zdanie wyjaśniające praktyczne znaczenie wydarzenia dla czytelnika (lub null, jeśli brak podstaw w materiale źródłowym).
3. Nie wymyślaj linków ani nazw źródeł — źródła dołączane są osobno przez system.
"""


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

    @abstractmethod
    def summarize_cluster(self, cluster: ArticleCluster) -> CardContent:
        """Zwraca zwięzłą, neutralną treść karty bez linków źródłowych."""


class DeterministicSummarizer(BaseSummarizer):
    """Domyślna strategia 100% deterministyczna (0 zależności od AI)."""

    mode: EditionMode = "deterministic"

    def _title_score(self, article: RawArticle) -> tuple[int, int, int, int]:
        title = article.cleaned_title
        profile_rank = PROFILE_PRIORITY.get(article.profile, 99)
        # Kara za znaki zapytania/wykrzykniki i typowo clickbaitową długość.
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
            # Preferujemy najbardziej treściwy lead, a przy remisie bardziej neutralny profil.
            profile_rank = PROFILE_PRIORITY.get(article.profile, 99)
            candidates.append((-len(truncated), profile_rank, truncated))

        if candidates:
            candidates.sort()
            return candidates[0][2]

        # Fallback gdy żaden kanał RSS nie dostarczył osobnego opisu.
        return truncate_sentences(chosen_title, max_sentences=2, max_chars=240)

    def summarize_cluster(self, cluster: ArticleCluster) -> CardContent:
        title = self._select_best_title(cluster)
        what_happened = self._select_best_lead(cluster, title)
        return CardContent(
            title=title,
            what_happened=what_happened,
            why_it_matters=None,
        )


class OpenAICompatibleSummarizer(BaseSummarizer):
    """Opcjonalna strategia LLM zgodna z API OpenAI (OpenRouter, Groq, Gemini, Ollama).

    Aktywowana wyłącznie przez flagę `--use-llm` lub obecność wszystkich trzech
    zmiennych środowiskowych: `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`.
    """

    mode: EditionMode = "llm"

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        self.api_key = (api_key or os.getenv("LLM_API_KEY", "")).strip()
        self.base_url = (base_url or os.getenv("LLM_BASE_URL", "")).strip().rstrip("/")
        self.model = (model or os.getenv("LLM_MODEL", "")).strip()
        self.timeout_seconds = timeout_seconds
        self._fallback = DeterministicSummarizer()

        if not (self.api_key and self.base_url and self.model):
            raise ValueError(
                "OpenAICompatibleSummarizer wymaga ustawienia LLM_API_KEY, LLM_BASE_URL oraz LLM_MODEL."
            )

    def _build_user_prompt(self, cluster: ArticleCluster) -> str:
        lines = [f"Kategoria: {cluster.category}", "Materiały z kanałów RSS:"]
        for idx, article in enumerate(cluster.articles, start=1):
            lines.append(
                f"{idx}. [{article.source_name} | profil: {article.profile}]\n"
                f"   Tytuł: {article.cleaned_title}\n"
                f"   Lead: {article.cleaned_lead or '(brak opisu)'}"
            )
        return "\n".join(lines)

    def _extract_json_object(self, raw_content: str) -> dict:
        text = raw_content.strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*", "", text)
            text = re.sub(r"\s*```$", "", text)
        return json.loads(text)

    def summarize_cluster(self, cluster: ArticleCluster) -> CardContent:
        endpoint = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": LLM_SYSTEM_PROMPT},
                {"role": "user", "content": self._build_user_prompt(cluster)},
            ],
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.post(endpoint, headers=headers, json=payload)
                response.raise_for_status()
            data = response.json()
            content_text = data["choices"][0]["message"]["content"]
            parsed = self._extract_json_object(content_text)
            why_it_matters = parsed.get("why_it_matters")
            if isinstance(why_it_matters, str) and not why_it_matters.strip():
                why_it_matters = None
            return CardContent(
                title=str(parsed["title"]).strip(),
                what_happened=str(parsed["what_happened"]).strip(),
                why_it_matters=why_it_matters.strip()
                if isinstance(why_it_matters, str)
                else None,
            )
        except Exception as exc:
            logger.warning(
                "Błąd wywołania LLM dla klastra %s (%s) — używam trybu deterministycznego.",
                cluster.cluster_id,
                exc,
            )
            return self._fallback.summarize_cluster(cluster)


def has_llm_env() -> bool:
    """Sprawdza, czy skonfigurowano komplet zmiennych środowiskowych LLM."""
    return all(
        bool(os.getenv(name, "").strip())
        for name in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL")
    )


def get_summarizer(use_llm: bool = False) -> BaseSummarizer:
    """Fabryka strategii podsumowań.

    Domyślnie zawsze zwraca `DeterministicSummarizer`.
    `OpenAICompatibleSummarizer` włącza się wyłącznie przy `--use-llm`
    lub obecności kompletu zmiennych `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL`.
    """
    if use_llm or has_llm_env():
        return OpenAICompatibleSummarizer()
    return DeterministicSummarizer()
