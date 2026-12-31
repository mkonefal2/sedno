"""Deterministyczny silnik opracowywania depesz dla Sedno."""

from __future__ import annotations

import re

from config import POLISH_STOPWORDS, PROFILE_PRIORITY
from models import ArticleCluster, CardContent, RawArticle

_STOPWORDS_SET = frozenset(POLISH_STOPWORDS)
_SENTENCE_BOUNDARY_RE = re.compile(r"([.!?…])(\s+)")
_WORD_RE = re.compile(r"(?u)\b[a-zA-ZąćęłńóśźżĄĆĘŁŃÓŚŹŻ0-9]{4,}\b")

CARD_LEAD_MAX_SENTENCES = 2
CARD_LEAD_MAX_CHARS = 260

_POLISH_ABBREVIATIONS = frozenset(
    {
        "m.in",
        "np",
        "tzw",
        "tj",
        "itd",
        "itp",
        "etc",
        "ws",
        "ds",
        "ok",
        "tys",
        "mln",
        "mld",
        "proc",
        "zł",
        "gr",
        "r",
        "w",
        "ul",
        "al",
        "pl",
        "os",
        "woj",
        "pow",
        "gm",
        "nr",
        "art",
        "ust",
        "pkt",
        "par",
        "poz",
        "sp",
        "s.a",
        "o.o",
        "im",
        "godz",
        "min",
        "sek",
        "tel",
        "red",
        "wyd",
        "gen",
        "płk",
        "ppłk",
        "mjr",
        "kpt",
        "por",
        "sierż",
        "insp",
        "nadinsp",
        "kom",
        "asp",
        "prof",
        "dr",
        "hab",
        "mgr",
        "inż",
        "lek",
        "mec",
        "adw",
        "ks",
        "bp",
        "abp",
        "kard",
        "św",
        "p.o",
        "b",
        "wg",
        "dot",
        "zob",
        "cyt",
        "przyp",
        "fot",
        "rys",
        "tab",
        "str",
        "dz",
        "u",
        "cdn",
        "ps",
    }
)

_CURIOSITY_GAP_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bwiadomo,?\s+(?:ile|kto|co|kiedy|gdzie|jak|dlaczego)\b", re.IGNORECASE),
    re.compile(r"\bujawnil\w*,?\s+(?:kto|co|jak|ile)\b", re.IGNORECASE),
    re.compile(r"\bsą\s+(?:pierwsze|wstępne)\s+ustalenia\b", re.IGNORECASE),
    re.compile(r"\bpodano\s+przypuszczaln\w*\s+przyczyn\w*\b", re.IGNORECASE),
    re.compile(
        r"\b(?:jest|zapadła|podjął|podjęła)\s+(?:decyzja|decyzję|ruch|wyrok|odpowiedź|reakcja|komentarz)"
        r"(?:\s+(?:prokuratury|sądu|uokik|rządu|premiera|prezydenta|trybunału|komisji))?\s*$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:sąd|prokuratura|rząd|premier|prezydent|uokik)\s+"
        r"(?:zdecydował\w*|podjął\w*\s+decyzję)\s+w\s+sprawie\b[^.!?]{0,45}$",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:tyle\s+(?:zapłac\w*|zarobi\w*|kosztuj\w*|wyniesie)|taki\s+majątek|"
        r"oto\s+(?:co|kto|ile|jak)|mówi\s+o\s+konkretnej\s+liczbie|"
        r"żąda\s+trzech\s+rzeczy|poważne\s+problemy)\b",
        re.IGNORECASE,
    ),
)

_SENSATIONAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:makabryczn\w*|szokując\w*|wstrząsając\w*|koszmar\w*|bezlitosn\w*|"
        r"kapiszon|totalne\s+kłamstwo|wściekł\w*|grzmi\w*|miażdż\w*|skandal\w*|"
        r"haka\s+na)\b",
        re.IGNORECASE,
    ),
)


def _is_abbreviation_token(text_before_dot: str) -> bool:
    """Sprawdza, czy ostatni token przed kropką jest skrótem, inicjałem lub liczebnikiem."""
    stripped = text_before_dot.rstrip()
    if not stripped:
        return False
    raw_token = stripped.split()[-1]
    token = raw_token.strip("([{\"'„«—–-")
    token_lower = token.lower().rstrip(".")
    if not token_lower:
        return False

    if token_lower in _POLISH_ABBREVIATIONS:
        return True
    # Wielokrotne skróty typu "m.in", "s.a", "o.o", "p.o"
    if "." in token_lower:
        tail = token_lower.split(".")[-1]
        if token_lower in _POLISH_ABBREVIATIONS or tail in _POLISH_ABBREVIATIONS:
            return True
        if len(tail) <= 2 and tail.isalpha():
            return True
    # Pojedyncza litera (inicjał imienia, "r.", "w.", itp.)
    if len(token_lower) == 1 and token_lower.isalpha():
        return True
    return False


def _split_sentences(text: str) -> list[str]:
    """Dzieli polski tekst na zdania z ochroną skrótów, inicjałów i dat porządkowych."""
    cleaned = " ".join(text.split()).strip()
    if not cleaned:
        return []

    sentences: list[str] = []
    start = 0

    for match in _SENTENCE_BOUNDARY_RE.finditer(cleaned):
        punct = match.group(1)
        boundary_end = match.end()
        if punct == ".":
            before = cleaned[start : match.start()]
            after = cleaned[boundary_end:]
            next_char = after[0] if after else ""

            if _is_abbreviation_token(before):
                continue

            raw_token = before.rstrip().split()[-1].strip("([{\"'„«—–-") if before.strip() else ""
            if raw_token.isdigit() and next_char.islower():
                continue

            if next_char and next_char.islower():
                continue

        chunk = cleaned[start : match.start() + 1].strip()
        if chunk:
            sentences.append(chunk)
        start = boundary_end

    tail = cleaned[start:].strip()
    if tail:
        sentences.append(tail)

    return sentences


def truncate_sentences(
    text: str, max_sentences: int = 3, max_chars: int = 420
) -> str:
    """Przycina lead do maksymalnie 2–3 pełnych zdań bez urywania wyrazów i skrótów."""
    cleaned = " ".join(text.split()).strip()
    if not cleaned:
        return ""

    sentences = _split_sentences(cleaned)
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


def title_clickbait_penalty(title: str, original_title: str = "") -> int:
    """Deterministyczna kara za clickbait, pytania retoryczne i sensacyjny język."""
    text = title.strip()
    if not text:
        return 10

    penalty = 0

    if any(pattern.search(text) for pattern in _CURIOSITY_GAP_PATTERNS):
        penalty += 3
    if any(pattern.search(text) for pattern in _SENSATIONAL_PATTERNS):
        penalty += 3
    if "?" in text:
        penalty += 2
    if "!" in text or (original_title and "!" in original_title):
        penalty += 2
    if any(ch in text for ch in ('"', "„", "”")):
        penalty += 1
    if len(text) < 28 or len(text) > 125:
        penalty += 2

    return penalty


def _title_content_stems(title: str) -> set[str]:
    stems: set[str] = set()
    for token in _WORD_RE.findall(title.lower()):
        if token in _STOPWORDS_SET:
            continue
        stems.add(token[:6])
    return stems


def _title_proper_stems(title: str) -> set[str]:
    """Wyciąga pseudostemy nazw własnych (słów >= 4 znaków zaczynających się wielką literą)."""
    stems: set[str] = set()
    for token in _WORD_RE.findall(title):
        if token[0].isupper() and not token.isupper():
            low = token.lower()
            if low not in _STOPWORDS_SET:
                stems.add(low[:6])
    return stems


def _dominant_entity_stems(cluster: ArticleCluster) -> set[str]:
    """Zwraca pseudostemy nazw własnych występujących w większości tytułów klastra."""
    articles = cluster.articles
    if len(articles) < 3:
        return set()
    proper_counts: dict[str, int] = {}
    for article in articles:
        title = article.cleaned_title or article.original_title
        for stem in _title_proper_stems(title):
            proper_counts[stem] = proper_counts.get(stem, 0) + 1
    majority = max(2, (len(articles) // 2) + 1)
    return {stem for stem, count in proper_counts.items() if count >= majority}


def _title_misses_dominant_entity(title: str, dominant_entities: set[str]) -> bool:
    if not dominant_entities:
        return False
    return not bool(_title_content_stems(title) & dominant_entities)


def _cluster_outlier_flags(cluster: ArticleCluster) -> dict[int, bool]:
    """Oznacza artykuły, których tytuł nie pokrywa się z głównym podmiotem/tematem klastra."""
    articles = cluster.articles
    if len(articles) < 3:
        return {idx: False for idx in range(len(articles))}

    titles = [a.cleaned_title or a.original_title for a in articles]
    # 1. Jeśli większość tytułów dzieli ten sam podmiot (nazwę własną), artykuły bez niego są outlierami.
    dominant_entities = _dominant_entity_stems(cluster)
    if dominant_entities:
        entity_flags: dict[int, bool] = {}
        for idx, article in enumerate(articles):
            full_stems = _title_content_stems(
                f"{titles[idx]} {article.cleaned_lead}"
            )
            entity_flags[idx] = not bool(full_stems & dominant_entities)
        if any(entity_flags.values()) and not all(entity_flags.values()):
            return entity_flags

    # 2. Fallback: ogólne pokrycie leksykalne tytułów.
    stem_sets = [_title_content_stems(t) for t in titles]
    overlaps: list[float] = []

    for i, stems_i in enumerate(stem_sets):
        if not stems_i:
            overlaps.append(0.0)
            continue
        scores = []
        for j, stems_j in enumerate(stem_sets):
            if i == j or not stems_j:
                continue
            union_len = len(stems_i | stems_j)
            scores.append(len(stems_i & stems_j) / union_len if union_len else 0.0)
        overlaps.append(sum(scores) / len(scores) if scores else 0.0)

    best_overlap = max(overlaps) if overlaps else 0.0
    if best_overlap <= 0.0:
        return {idx: False for idx in range(len(articles))}

    flags: dict[int, bool] = {}
    for idx, score in enumerate(overlaps):
        flags[idx] = best_overlap >= 0.25 and score < 0.12
    if all(flags.values()):
        return {idx: False for idx in range(len(articles))}
    return flags


class DeterministicSummarizer:
    """Jedyny, w 100% deterministyczny silnik wyboru tytułu i leada (bez AI/LLM)."""

    def _article_rank_key(
        self,
        article: RawArticle,
        is_outlier: bool = False,
        misses_entity: bool = False,
    ) -> tuple[bool, int, int, bool, int, bool, int, float]:
        penalty = title_clickbait_penalty(
            article.cleaned_title or article.original_title,
            article.original_title,
        ) + (2 if misses_entity else 0)
        effective_tier = article.tier + (1 if penalty >= 3 else 0)
        lead_len = len(article.cleaned_lead.strip())
        has_good_lead = lead_len >= 60
        return (
            is_outlier,
            effective_tier,
            penalty,
            misses_entity,
            PROFILE_PRIORITY.get(article.profile, 99),
            not has_good_lead,
            -min(lead_len, 300),
            -article.published_at.timestamp(),
        )

    def _select_best_index(
        self, cluster: ArticleCluster, outlier_flags: dict[int, bool]
    ) -> int:
        dominant_entities = _dominant_entity_stems(cluster)
        any_non_outlier_has_entity = bool(dominant_entities) and any(
            not outlier_flags[idx]
            and not _title_misses_dominant_entity(
                article.cleaned_title or article.original_title,
                dominant_entities,
            )
            for idx, article in enumerate(cluster.articles)
        )
        return min(
            range(len(cluster.articles)),
            key=lambda idx: self._article_rank_key(
                cluster.articles[idx],
                is_outlier=outlier_flags[idx],
                misses_entity=any_non_outlier_has_entity
                and _title_misses_dominant_entity(
                    cluster.articles[idx].cleaned_title
                    or cluster.articles[idx].original_title,
                    dominant_entities,
                ),
            ),
        )

    def select_representative(self, cluster: ArticleCluster) -> RawArticle:
        """Wybiera artykuł reprezentujący klaster wg spójności, tieru i niskiej kary za clickbait."""
        outlier_flags = _cluster_outlier_flags(cluster)
        best_idx = self._select_best_index(cluster, outlier_flags)
        return cluster.articles[best_idx]

    def _lead_for_article(self, article: RawArticle, fallback_title: str) -> str:
        title_norm = fallback_title.lower().strip(" .!?")
        lead = article.cleaned_lead.strip()
        if lead and lead.lower().strip(" .!?") != title_norm:
            return truncate_sentences(
                lead,
                max_sentences=CARD_LEAD_MAX_SENTENCES,
                max_chars=CARD_LEAD_MAX_CHARS,
            )
        return ""

    def summarize_cluster(self, cluster: ArticleCluster) -> CardContent:
        """Wybiera tytuł i krótki lead reprezentanta; przy braku/powtórzeniu dobiera lepszy z klastra."""
        outlier_flags = _cluster_outlier_flags(cluster)
        best_idx = self._select_best_index(cluster, outlier_flags)
        rep = cluster.articles[best_idx]
        title = rep.cleaned_title or rep.original_title
        lead_article = rep

        what_happened = self._lead_for_article(rep, title)
        if not what_happened or len(what_happened) < 40:
            candidate_indices = sorted(
                (i for i in range(len(cluster.articles)) if i != best_idx),
                key=lambda i: (
                    outlier_flags[i],
                    cluster.articles[i].tier,
                    PROFILE_PRIORITY.get(cluster.articles[i].profile, 99),
                    -len(cluster.articles[i].cleaned_lead.strip()),
                    -cluster.articles[i].published_at.timestamp(),
                ),
            )
            for idx in candidate_indices:
                lead = self._lead_for_article(cluster.articles[idx], title)
                if lead and len(lead) >= 60:
                    what_happened = lead
                    lead_article = cluster.articles[idx]
                    break
                if not what_happened and lead:
                    what_happened = lead
                    lead_article = cluster.articles[idx]

        if not what_happened:
            what_happened = truncate_sentences(
                title,
                max_sentences=CARD_LEAD_MAX_SENTENCES,
                max_chars=min(240, CARD_LEAD_MAX_CHARS),
            )
            lead_article = rep

        return CardContent(
            title=title,
            what_happened=what_happened,
            lead_source_name=lead_article.source_name,
            lead_source_url=lead_article.url,
        )
