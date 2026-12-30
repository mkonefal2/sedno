"""Konfiguracja pipeline'u Sedno."""

from __future__ import annotations

import os
from pathlib import Path

TIMEZONE = "Europe/Warsaw"
LOOKBACK_HOURS = int(os.getenv("SEDNO_LOOKBACK_HOURS", "48"))
# Próg podobieństwa kosinusowego skalibrowany dla n-gramów znakowych char_wb (3, 5).
SIMILARITY_THRESHOLD = float(os.getenv("SEDNO_SIMILARITY_THRESHOLD", "0.32"))
MAX_CARDS = 12
NEWS_MAX_CARDS = 12
MIN_CARDS_PER_CATEGORY = 2
MAX_CARDS_PER_CATEGORY = 4
MAX_ANALYSES = 4
MAX_SINGLE_SOURCE_TIER = 2
NEXT_EDITION_HOUR = 7

ARCHIVE_RETENTION_DAYS = 30
REPEAT_PENALTY_FACTOR = 0.45
TIER1_MIN_AVAILABILITY = 0.75
QUALITY_MIN_CARDS = 6
QUALITY_MIN_ANALYSES = 1

TIER_WEIGHTS: dict[int, float] = {
    1: 1.5,
    2: 1.0,
    3: 0.6,
}

HTTP_TIMEOUT_SECONDS = 10.0
HTTP_MAX_REDIRECTS = 5
USER_AGENT = "Mozilla/5.0 (compatible; SednoBot/1.1; +https://sedno-2t1.pages.dev)"
HTTP_HEADERS: dict[str, str] = {
    "User-Agent": USER_AGENT,
    "Accept": (
        "application/rss+xml, application/atom+xml, "
        "application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5"
    ),
    "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.5",
}

BASE_DIR = Path(__file__).resolve().parent
SOURCES_PATH = BASE_DIR / "sources.yaml"
DEFAULT_OUTPUT_PATH = BASE_DIR.parent / "web" / "public" / "data" / "latest.json"

CATEGORIES_ORDER = ("Polska", "Świat", "Gospodarka", "Tech")

# Niższa wartość oznacza wyższy priorytet neutralności przy wyborze nagłówka.
PROFILE_PRIORITY: dict[str, int] = {
    "agencja": 0,
    "centrum": 1,
    "branzowe": 2,
    "liberalne": 3,
    "konserwatywne": 4,
}

# Segmenty ścieżki URL oznaczające treści sponsorowane, lifestyle'owe lub reklamowe.
NEGATIVE_URL_SEGMENTS: tuple[str, ...] = (
    "/sponsorowane/",
    "/sponsorowany/",
    "/artykul-sponsorowany/",
    "/material-sponsorowany/",
    "/materialy-sponsorowane/",
    "/reklama/",
    "/promocje/",
    "/promocja/",
    "/okazje/",
    "/zakupy/",
    "/lifestyle/",
    "/rozrywka/",
    "/plotki/",
    "/showbiz/",
    "/gwiazdy/",
    "/horoskop/",
    "/horoskopy/",
    "/astrologia/",
    "/pogoda/",
    "/quiz/",
    "/quizy/",
    "/galerie/",
    "/galeria/",
    "/kuchnia/",
    "/przepisy/",
    "/uroda/",
    "/moda/",
)

# Wzorce wykluczające szum, reklamę i klikbajt jeszcze przed klasteryzacją (case-insensitive).
NEGATIVE_TITLE_PATTERNS: tuple[str, ...] = (
    # Materiały sponsorowane, reklamowe i autopromocyjne
    r"\b(?:artykuł|materiał|tekst|treść)\s+sponsorowan\w*\b",
    r"\bmateriał\s+partnera\b",
    r"\bpartnerem\s+(?:artykułu|materiału|tekstu)\b",
    r"\bautopromocj\w*\b",
    r"\bkod(?:y|ów)?\s+rabatow\w*\b",
    r"\bmega\s+wyprzedaż\w*\b",
    # Horoskopy, astrologia, imieniny
    r"\bhoroskop\w*\b",
    r"\bznak\w*\s+zodiaku\b",
    r"\btarot\w*\b",
    r"\bwróżb\w*\b",
    r"\bnumerolog\w*\b",
    r"\bimieniny\b",
    # Pogoda, lokalne burze i ostrzeżenia IMGW
    r"\bprognoza\s+pogody\b",
    r"\bpogoda\s+na\s+(?:dziś|dzisiaj|jutro|weekend|tydzień|noc|najbliższe|święta|sylwestra|nowy\s+rok)\b",
    r"\balert(?:y)?\s+imgw\b",
    r"\bostrzeżeni\w*\s+(?:imgw|meteorologiczn\w*)\b",
    r"\b(?:lokaln\w*\s+)?burz\w+\s+(?:nad|w|na|przejdą|uderzą)\b",
    r"\b(?:ulew\w*|przymrozk\w*)\s+(?:w|na|nad)\s+(?:polsce|kraju|regionie|woj\.)",
    # Plotki celebryckie i reality show
    r"\bcelebryt\w*\b",
    r"\binfluencer\w*\b",
    r"\bpatostream\w*\b",
    r"\bshow-?biznes\w*\b",
    r"\b(?:taniec\s+z\s+gwiazdami|top\s+model|love\s+island|hotel\s+paradise|rolnik\s+szuka\s+żony|sanatorium\s+miłości)\b",
    r"\b(?:fame|clout|prime)\s+mma\b",
    r"\bna\s+ściance\b",
    r"\bnie\s+do\s+poznania\b",
    r"\b(?:rozwód|romans|ślub|sukni\w*)\s+(?:gwiazd\w*|aktork\w*|piosenkark\w*|celebryt\w*)\b",
    # Promocje w dyskontach i sieciach handlowych
    r"\b(?:biedronk\w*|lidl\w*|dino|kaufland\w*|netto|pepco|action|rossmann\w*|żabk\w*)\b.*\b(?:promocj\w*|wyprzedaż\w*|gazetk\w*|za\s+grosze|taniej|gratis\w*|hit\w*|okazj\w*|rozdaje|kupon\w*)\b",
    r"\b(?:promocj\w*|wyprzedaż\w*|gazetk\w*|hit\w*|okazj\w*|za\s+grosze|gratis\w*|kupon\w*)\b.*\b(?:biedronk\w*|lidl\w*|dino|kaufland\w*|netto|pepco|action|rossmann\w*|żabk\w*)\b",
    # Quizy, zagadki, galerie, reakcje internetu i typowy clickbait
    r"\bquiz\w*\b",
    r"\bzagadk\w*\s+(?:optyczn\w*|matematyczn\w*|logiczn\w*)\b",
    r"\bzobacz\s+zdjęci\w*\b",
    r"\bgaleri\w*\s+zdjęć\b",
    r"\binternauci\s+(?:komentuj\w*|nie\s+zostawili|w\s+szoku|grzmi\w*|oszalel\w*|zachwycen\w*)\b",
    r"\bsieć\s+(?:płonie|huczy|komentuje|oszal\w*)\b",
    r"\bnie\s+zgadniesz\b",
    r"\bnie\s+uwierzysz\b",
    r"\bmusisz\s+to\s+(?:zobaczyć|wiedzieć)\b",
    r"\bprosty\s+trik\b",
    r"\bdomowy\s+sposób\s+na\b",
    r"\bwystarczy\s+(?:łyżk\w*|szczypt\w*)\b",
    r"\bmemy\s+(?:z|po|o)\b",
    # Wyniki i transmisje pojedynczych meczów / niższych lig
    r"\b(?:II|III|IV|V|[2-5]\.)\s*lig[aię]\b",
    r"\b(?:A|B)-?klas[ayę]\b",
    r"\b(?:klasa\s+okręgowa|okręgówk\w*)\b",
    r"\bbetclic\s+[12]\.\s*lig[aię]\b",
    r"\bwynik\s+meczu\b",
    r"\brelacja\s+na\s+żywo\s+z\s+meczu\b",
    r"\bskrót\s+meczu\b",
    r"\bgdzie\s+obejrzeć\s+mecz\b",
    r"\btransmisja\s+meczu\b",
    r"\bo\s+której\s+godzinie\s+mecz\b",
)

# Wzorce sprawdzane na początku leada wyłącznie dla kind == "news" (nie dla analiz).
NEGATIVE_LEAD_PATTERNS: tuple[str, ...] = (
    r"\bhoroskop\s+(?:dzienny|na\s+dziś|na\s+jutro)\b",
    r"\bquiz\s+(?:sprawdź|z|o)\b",
    r"\b(?:zobacz\s+zdjęcia|galeria\s+zdjęć)\b",
    r"\b(?:artykuł|materiał)\s+sponsorowan\w*\b",
)

# Podstawowa lista polskich stop-słów (zachowana dla kompatybilności).
POLISH_STOPWORDS: list[str] = [
    "a", "aby", "ach", "acz", "aczkolwiek", "aj", "albo", "ale", "ależ", "ani",
    "aż", "bardziej", "bardzo", "bez", "bo", "bowiem", "by", "byli", "bynajmniej",
    "być", "był", "była", "było", "były", "będzie", "będą", "cali", "cała",
    "cały", "ci", "ciebie", "cię", "co", "cokolwiek", "coraz", "coś", "czasami",
    "czasem", "czemu", "czy", "czyli", "dla", "dlaczego", "dlatego", "do",
    "dobrze", "dokąd", "dość", "dużo", "dwa", "dwaj", "dwie", "dwoje", "dziś",
    "dzisiaj", "gdy", "gdyby", "gdyż", "gdzie", "gdziekolwiek", "gdzieś", "go",
    "i", "ich", "ile", "im", "inna", "inne", "inny", "innych", "iż", "ja",
    "jak", "jakaś", "jakby", "jaki", "jakichś", "jakie", "jakiś", "jakiż",
    "jakkolwiek", "jako", "jakoś", "je", "jeden", "jedna", "jednak", "jednakże",
    "jedno", "jego", "jej", "jemu", "jest", "jestem", "jeszcze", "jeśli",
    "jeżeli", "już", "ją", "każdy", "kiedy", "kilka", "kimś", "kto", "ktokolwiek",
    "ktoś", "która", "które", "którego", "której", "który", "których", "którym",
    "którzy", "ku", "lat", "lecz", "lub", "ma", "mają", "mało", "mam", "mi",
    "między", "mimo", "mnie", "mną", "mogą", "moi", "moim", "moja", "moje",
    "może", "możliwe", "można", "mu", "musi", "my", "mój", "na", "nad", "nam",
    "nami", "nas", "nasi", "nasz", "nasza", "nasze", "naszego", "naszych",
    "natomiast", "natychmiast", "nawet", "nią", "nic", "nich", "nie", "niech",
    "niego", "niej", "niemu", "nigdy", "nim", "nimi", "niż", "no", "o", "obok",
    "od", "około", "on", "ona", "one", "oni", "ono", "oraz", "pan", "pana",
    "pani", "po", "pod", "podczas", "pomimo", "ponad", "ponieważ", "powinien",
    "powinna", "powinni", "powinno", "poza", "prawie", "przecież", "przed",
    "przede", "przedtem", "przez", "przy", "roku", "również", "sam", "sama",
    "się", "skąd", "sobie", "sobą", "sposób", "swoje", "są", "ta", "tak",
    "taka", "taki", "takie", "także", "tam", "te", "tego", "tej", "ten", "teraz",
    "też", "to", "tobie", "tobą", "toteż", "trzeba", "tu", "tutaj", "twoi",
    "twoim", "twoja", "twoje", "twój", "ty", "tych", "tylko", "tym", "u", "w",
    "wam", "wami", "was", "wasz", "wasza", "wasze", "we", "według", "wiele",
    "wielu", "więc", "więcej", "wszyscy", "wszystkich", "wszystkie", "wszystkim",
    "wszystko", "wtedy", "wy", "właśnie", "z", "za", "zapewne", "zawsze", "ze",
    "zł", "znowu", "znów", "został", "została", "zostało", "zostały", "żaden",
    "żadna", "żadne", "żadnych", "że", "żeby",
]
