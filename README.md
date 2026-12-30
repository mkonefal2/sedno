# Sedno

> **Sedno — 10 faktów rano. Bez scrollowania.**

Minimalistyczna polska aplikacja typu *finite news* (anty-doomscrolling). Jedno skończone wydanie dziennie (maks. 10 kart), bez nieskończonego scrollowania, bez kont użytkowników i bez algorytmów zaangażowania.

## Struktura monorepo

- [`/pipeline`](pipeline/) — deterministyczny generator wydania w Pythonie 3.11+ (RSS → czyszczenie clickbaitu → klasteryzacja TF-IDF / cosine similarity → walidacja Pydantic → `web/public/data/latest.json`). Wzorzec Strategy (`summarizer.py`) pozwala domyślnie działać w 100% bez AI i opcjonalnie przełączyć się na API zgodne z OpenAI (`--use-llm` lub zmienne `LLM_*`).
- [`/web`](web/) — aplikacja PWA (React + TypeScript + Vite + Tailwind CSS + `vite-plugin-pwa` + Capacitor) w estetyce „cyfrowego papieru”.
- [`.github/workflows/daily-edition.yml`](.github/workflows/daily-edition.yml) — codzienna automatyzacja o 05:00 UTC: aktualizuje `web/public/data/latest.json`, uruchamia testy `pytest` i commituje zmiany (co automatycznie wyzwala deploy na Cloudflare Pages).

Komunikacja między warstwami odbywa się wyłącznie przez statyczny plik [`web/public/data/latest.json`](web/public/data/latest.json).

## Szybki start

### Podgląd aplikacji w przeglądarce (`/web`)

```bash
cd web
npm install
npm run dev
```

### Uruchomienie pipeline'u lokalnie (`/pipeline`)

```bash
cd pipeline
pip install -r requirements.txt
python build_edition.py
```

Testy jednostkowe:

```bash
cd pipeline
python -m pytest -v
```

### Hosting na Cloudflare Pages

#### Opcja A: Automatyczny deploy z GitHuba (zalecane)

1. Wypchnij repozytorium na GitHuba (`main`).
2. W panelu Cloudflare: **Workers & Pages → Create → Pages → Connect to Git**.
3. Wybierz repozytorium i ustaw:
   - **Root directory:** `web`
   - **Build command:** `npm run build`
   - **Build output directory:** `dist`
   - **Zmienna środowiskowa:** `NODE_VERSION` = `20`
4. GitHub Actions codziennie o `05:00 UTC` zaktualizuje `web/public/data/latest.json` i wypchnie commit na `main`, co automatycznie wyzwoli nowy deploy na Cloudflare Pages.

#### Opcja B: Szybki deploy z terminala (bez GitHuba)

```bash
cd web
npm run build
npx wrangler pages deploy dist --project-name=sedno
```

### Budowa pliku `.apk` (Capacitor, później pod GitHub Releases)

Platforma `@capacitor/android@^7.0.0` (dopasowana do `@capacitor/core@^7.0.0`) jest już skonfigurowana.

```bash
cd web
npm run cap:sync
npx cap open android
```

Lub z linii poleceń (wymaga zainstalowanego Android SDK / zmiennej `ANDROID_HOME`):

```bash
cd web/android
.\gradlew.bat assembleDebug
# lub wersja release:
.\gradlew.bat assembleRelease
```

Jeśli na nowej kopii repozytorium katalog `web/android` jeszcze nie istnieje (jest w `.gitignore`), utwórz go raz komendą:

```bash
cd web
npm install @capacitor/android@^7.0.0
npm run build
npx cap add android
npx cap sync
```
