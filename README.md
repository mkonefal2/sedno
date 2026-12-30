# Sedno

> **Sedno — 10 faktów rano. Bez scrollowania.**

Minimalistyczna polska aplikacja typu *finite news* (anty-doomscrolling). Jedno skończone wydanie dziennie (maks. 10 kart wydarzeń + do 4 analiz dla chętnych), bez nieskończonego scrollowania, bez kont użytkowników, bez etykiet politycznych i bez algorytmów zaangażowania.

## Struktura monorepo

- [`/pipeline`](pipeline/) — w 100% deterministyczny generator wydania w Pythonie 3.11+ (RSS → czyszczenie clickbaitu i szumu → hybrydowa klasteryzacja TF-IDF `char_wb` + pseudostemy → deduplikacja grup wydawniczych → walidacja Pydantic → `web/public/data/latest.json` z osadzonym rejestrem źródeł).
- [`/web`](web/) — aplikacja PWA (React + TypeScript + Vite + Tailwind CSS + `vite-plugin-pwa` + Capacitor) w estetyce „cyfrowego papieru”.
- [`.github/workflows/daily-edition.yml`](.github/workflows/daily-edition.yml) — codzienna automatyzacja o 05:00 UTC: generuje wydanie z rozdzielnym oknem świeżości (30h dla newsów, 72h dla analiz), uruchamia bramkę jakości i testy `pytest`, publikuje dane na osobnym branchu `editions-data` i wykonuje opcjonalny deploy na Cloudflare Pages (gdy skonfigurowano sekrety `CLOUDFLARE_API_TOKEN` i `CLOUDFLARE_ACCOUNT_ID`).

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
4. Aby codzienne wydania aktualizowały produkcję bez commitowania na `main`, ustaw w GitHub Secrets zmienne `CLOUDFLARE_API_TOKEN` i `CLOUDFLARE_ACCOUNT_ID` — workflow opublikuje świeży build z brancha `editions-data` na Cloudflare Pages.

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
