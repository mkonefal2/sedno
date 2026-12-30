"""Konfiguracja pipeline'u Sedno."""

from __future__ import annotations

import os
from pathlib import Path

TIMEZONE = "Europe/Warsaw"
LOOKBACK_HOURS = 24
SIMILARITY_THRESHOLD = float(os.getenv("SEDNO_SIMILARITY_THRESHOLD", "0.25"))
MAX_CARDS = 10
NEXT_EDITION_HOUR = 7

HTTP_TIMEOUT_SECONDS = 15.0
USER_AGENT = "SednoBot/1.0 (+https://github.com/sedno; finite-news RSS aggregator)"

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

# Podstawowa lista polskich stop-słów do wektoryzacji TF-IDF.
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
