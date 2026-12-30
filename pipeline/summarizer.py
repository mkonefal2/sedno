"""Deterministyczny silnik opracowywania depesz i analiz dla Sedno."""

from __future__ import annotations

import re

from config import PROFILE_PRIORITY
from models import ArticleCluster, CardContent, RawArticle

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+")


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


class DeterministicSummarizer:
    """Jedyny, w 100% deterministyczny silnik wyboru tytułu i leada (bez AI/LLM)."""

    def select_representative(self, cluster: ArticleCluster) -> RawArticle:
        """Wybiera artykuł reprezentujący klaster po (tier, -len(lead))."""
        return min(
            cluster.articles,
            key=lambda article: (
                article.tier,
                -len(article.cleaned_lead.strip()),
                PROFILE_PRIORITY.get(article.profile, 99),
                -article.published_at.timestamp(),
            ),
        )

    def _lead_for_article(self, article: RawArticle, fallback_title: str) -> str:
        title_norm = fallback_title.lower().strip(" .!?")
        lead = article.cleaned_lead.strip()
        if lead and lead.lower().strip(" .!?") != title_norm:
            return truncate_sentences(lead, max_sentences=3, max_chars=420)
        return ""

    def summarize_cluster(self, cluster: ArticleCluster) -> CardContent:
        """Wybiera tytuł i lead reprezentanta; w razie braku leada sięga po kolejny w klastrze."""
        rep = self.select_representative(cluster)
        title = rep.cleaned_title or rep.original_title

        what_happened = self._lead_for_article(rep, title)
        if not what_happened:
            candidates = sorted(
                (a for a in cluster.articles if a.url != rep.url),
                key=lambda a: (
                    a.tier,
                    -len(a.cleaned_lead.strip()),
                    PROFILE_PRIORITY.get(a.profile, 99),
                    -a.published_at.timestamp(),
                ),
            )
            for article in candidates:
                lead = self._lead_for_article(article, title)
                if lead:
                    what_happened = lead
                    break

        if not what_happened:
            what_happened = truncate_sentences(title, max_sentences=2, max_chars=240)

        return CardContent(title=title, what_happened=what_happened)

    def summarize_article(self, article: RawArticle) -> CardContent:
        """Opracowuje pojedynczy materiał z Toru 2 (Analizy i raporty)."""
        title = article.cleaned_title or article.original_title
        what_happened = self._lead_for_article(article, title)
        if not what_happened:
            what_happened = truncate_sentences(title, max_sentences=2, max_chars=240)
        return CardContent(title=title, what_happened=what_happened)
