import { useCallback, useEffect, useMemo, useState } from 'react';
import { Clock, ChevronsDownUp, ChevronsUpDown, SlidersHorizontal } from 'lucide-react';
import { AboutModal } from './components/AboutModal';
import { BriefItem } from './components/BriefItem';
import { CategoryFilter } from './components/CategoryFilter';
import { CompletionScreen } from './components/CompletionScreen';
import { CustomizeModal } from './components/CustomizeModal';
import { Header } from './components/Header';
import { useCategoryPrefs } from './hooks/useCategoryPrefs';
import { useReadItems } from './hooks/useReadItems';
import { useTheme } from './hooks/useTheme';
import { CATEGORIES, Category, Edition, FilterCategory } from './types';
import { formatEditionDate } from './utils/formatDate';
import { estimateBriefReadingMinutes } from './utils/readingTime';

const FILTER_STORAGE_KEY = 'sedno_category';

function loadSavedFilter(): FilterCategory {
  try {
    const saved = window.localStorage.getItem(FILTER_STORAGE_KEY);
    if (saved && (CATEGORIES as string[]).includes(saved)) {
      return saved as FilterCategory;
    }
  } catch {
    // Ignore storage access errors.
  }
  return 'Wszystkie';
}

function pluralizeFacts(count: number): string {
  if (count === 1) return '1 fakt';
  if (count >= 2 && count <= 4) return `${count} fakty`;
  return `${count} faktów`;
}

export function App() {
  const { theme, toggleTheme } = useTheme();
  const { prefs, toggleCategory, moveCategory, resetPrefs } = useCategoryPrefs();

  const [edition, setEdition] = useState<Edition | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [selectedFilter, setSelectedFilter] =
    useState<FilterCategory>(loadSavedFilter);
  const [expandedIds, setExpandedIds] = useState<Set<string>>(() => new Set());
  const [scrollProgress, setScrollProgress] = useState(0);
  const [isAboutOpen, setIsAboutOpen] = useState(false);
  const [isCustomizeOpen, setIsCustomizeOpen] = useState(false);

  const { readIds, toggleRead, markRead } = useReadItems(
    edition?.edition_date ?? null
  );

  const fetchEdition = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await fetch('./data/latest.json', { cache: 'no-cache' });
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const data: Edition = await response.json();
      setEdition(data);
    } catch {
      setError('Nie udało się wczytać dzisiejszego wydania.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void fetchEdition();
  }, [fetchEdition]);

  // Smooth scroll progress indicator toward the Finish Line.
  useEffect(() => {
    const updateScroll = () => {
      const maxScroll =
        document.documentElement.scrollHeight - window.innerHeight;
      if (maxScroll <= 0) {
        setScrollProgress(100);
        return;
      }
      const pct = (window.scrollY / maxScroll) * 100;
      setScrollProgress(Math.max(0, Math.min(100, pct)));
    };

    updateScroll();
    window.addEventListener('scroll', updateScroll, { passive: true });
    window.addEventListener('resize', updateScroll);
    return () => {
      window.removeEventListener('scroll', updateScroll);
      window.removeEventListener('resize', updateScroll);
    };
  }, [edition, selectedFilter, expandedIds]);

  const orderedEnabledCategories = useMemo<Category[]>(
    () => prefs.order.filter((cat) => prefs.enabled[cat]),
    [prefs]
  );

  const rawCategoryCounts = useMemo<Record<Category, number>>(() => {
    const counts: Record<Category, number> = {
      Polska: 0,
      Świat: 0,
      Gospodarka: 0,
      Tech: 0,
    };
    if (!edition) return counts;
    for (const card of edition.cards) {
      counts[card.category] = (counts[card.category] ?? 0) + 1;
    }
    return counts;
  }, [edition]);

  const enabledEditionCards = useMemo(() => {
    if (!edition) return [];
    const orderRank = new Map<Category, number>(
      prefs.order.map((cat, idx) => [cat, idx])
    );

    return edition.cards
      .filter((card) => prefs.enabled[card.category])
      .slice()
      .sort((a, b) => {
        const rankDiff =
          (orderRank.get(a.category) ?? 99) - (orderRank.get(b.category) ?? 99);
        if (rankDiff !== 0) return rankDiff;
        return b.source_count - a.source_count;
      });
  }, [edition, prefs]);

  const filterCounts = useMemo<Record<FilterCategory, number>>(
    () => ({
      Wszystkie: enabledEditionCards.length,
      ...rawCategoryCounts,
    }),
    [enabledEditionCards.length, rawCategoryCounts]
  );

  // If the persisted active filter is disabled or empty, fall back to "Wszystkie".
  useEffect(() => {
    if (!edition) return;
    if (selectedFilter === 'Wszystkie') return;
    if (
      !prefs.enabled[selectedFilter] ||
      rawCategoryCounts[selectedFilter] === 0
    ) {
      setSelectedFilter('Wszystkie');
      try {
        window.localStorage.setItem(FILTER_STORAGE_KEY, 'Wszystkie');
      } catch {
        // Ignore storage errors.
      }
    }
  }, [edition, prefs.enabled, rawCategoryCounts, selectedFilter]);

  const visibleCards = useMemo(() => {
    if (selectedFilter === 'Wszystkie') return enabledEditionCards;
    return enabledEditionCards.filter((card) => card.category === selectedFilter);
  }, [enabledEditionCards, selectedFilter]);

  const readingMinutes = useMemo(
    () => estimateBriefReadingMinutes(visibleCards),
    [visibleCards]
  );

  const visibleReadCount = useMemo(
    () => visibleCards.filter((card) => readIds.has(card.id)).length,
    [visibleCards, readIds]
  );

  const allExpanded =
    visibleCards.length > 0 &&
    visibleCards.every((card) => expandedIds.has(card.id));

  const handleSelectFilter = useCallback((category: FilterCategory) => {
    setSelectedFilter(category);
    try {
      window.localStorage.setItem(FILTER_STORAGE_KEY, category);
    } catch {
      // Ignore storage access errors.
    }
  }, []);

  const handleToggleExpand = useCallback(
    (cardId: string) => {
      setExpandedIds((prev) => {
        const next = new Set(prev);
        if (next.has(cardId)) {
          next.delete(cardId);
        } else {
          next.add(cardId);
          markRead(cardId);
        }
        return next;
      });
    },
    [markRead]
  );

  const handleToggleExpandAll = useCallback(() => {
    if (allExpanded) {
      setExpandedIds(new Set());
    } else {
      setExpandedIds(new Set(visibleCards.map((card) => card.id)));
    }
  }, [allExpanded, visibleCards]);

  const scrollToTop = useCallback(() => {
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }, []);

  if (loading) {
    return (
      <div className="min-h-screen safe-area-shell flex items-center justify-center px-5">
        <div className="text-center">
          <p className="font-serif text-3xl font-medium text-paper-ink dark:text-night-ink">
            Sedno
            <span className="text-paper-accent dark:text-night-accent">.</span>
          </p>
          <p className="mt-2 text-xs text-paper-muted dark:text-night-muted">
            Wczytywanie dzisiejszego briefu…
          </p>
        </div>
      </div>
    );
  }

  if (error || !edition) {
    return (
      <div className="min-h-screen safe-area-shell flex items-center justify-center px-5">
        <div className="w-full max-w-[420px] rounded-2xl bg-paper-card dark:bg-night-card border border-paper-border dark:border-night-border p-7 text-center">
          <p className="font-serif text-2xl font-medium text-paper-ink dark:text-night-ink">
            Brak połączenia z wydaniem
          </p>
          <p className="mt-2 text-sm text-paper-muted dark:text-night-muted">
            {error ?? 'Nie znaleziono danych wydania.'}
          </p>
          <button
            type="button"
            onClick={() => void fetchEdition()}
            className="mt-6 rounded-full bg-paper-accent dark:bg-night-accent text-white dark:text-[#141413] px-5 py-2.5 text-sm font-medium transition-opacity hover:opacity-90"
          >
            Spróbuj ponownie
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen safe-area-shell flex flex-col">
      <Header
        editionDate={edition.edition_date}
        scrollProgress={scrollProgress}
        theme={theme}
        onToggleTheme={toggleTheme}
        onOpenCustomize={() => setIsCustomizeOpen(true)}
        onOpenAbout={() => setIsAboutOpen(true)}
        onBrandClick={scrollToTop}
      />

      <main className="flex-1 w-full max-w-[680px] mx-auto px-4 sm:px-6 pt-8 sm:pt-10 pb-6">
        {/* Editorial Daily Brief Masthead */}
        <section className="pb-6 border-b border-paper-border/80 dark:border-night-border">
          <p className="text-[11px] uppercase tracking-[0.12em] font-semibold text-paper-accent dark:text-night-accent">
            Dzisiejszy brief · {formatEditionDate(edition.edition_date)}
          </p>

          <h1 className="mt-2.5 font-serif text-[32px] sm:text-[38px] leading-[1.14] font-medium tracking-tight text-paper-ink dark:text-night-ink">
            10 faktów rano. Bez scrollowania.
          </h1>

          <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-paper-muted dark:text-night-muted">
              <span className="tabular-nums font-medium text-paper-ink dark:text-night-ink">
                {pluralizeFacts(visibleCards.length)}
              </span>
              <span aria-hidden="true">·</span>
              <span className="inline-flex items-center gap-1 tabular-nums">
                <Clock className="w-3.5 h-3.5 opacity-80" aria-hidden="true" />
                ~{readingMinutes} min czytania
              </span>
              <span aria-hidden="true">·</span>
              <span className="tabular-nums">
                Przeczytano {visibleReadCount} / {visibleCards.length}
              </span>
            </div>

            <div className="flex items-center gap-2">
              {visibleCards.length > 0 && (
                <button
                  type="button"
                  onClick={handleToggleExpandAll}
                  className="inline-flex items-center gap-1.5 rounded-full border border-paper-border dark:border-night-border bg-paper-card/80 dark:bg-night-card px-3 py-1.5 text-xs font-medium text-paper-muted hover:text-paper-ink dark:text-night-muted dark:hover:text-night-ink transition-colors"
                >
                  {allExpanded ? (
                    <>
                      <ChevronsDownUp className="w-3.5 h-3.5" aria-hidden="true" />
                      <span>Zwiń wszystkie</span>
                    </>
                  ) : (
                    <>
                      <ChevronsUpDown className="w-3.5 h-3.5" aria-hidden="true" />
                      <span>Rozwiń wszystkie</span>
                    </>
                  )}
                </button>
              )}

              <button
                type="button"
                onClick={() => setIsCustomizeOpen(true)}
                className="sm:hidden inline-flex items-center gap-1.5 rounded-full border border-paper-border dark:border-night-border bg-paper-card/80 dark:bg-night-card px-3 py-1.5 text-xs font-medium text-paper-muted hover:text-paper-ink dark:text-night-muted dark:hover:text-night-ink transition-colors"
              >
                <SlidersHorizontal className="w-3.5 h-3.5" aria-hidden="true" />
                <span>Kolejność</span>
              </button>
            </div>
          </div>

          <div className="mt-5">
            <CategoryFilter
              selected={selectedFilter}
              orderedEnabledCategories={orderedEnabledCategories}
              counts={filterCounts}
              onSelect={handleSelectFilter}
            />
          </div>
        </section>

        {/* Finite Daily Brief List */}
        <section className="mt-6 space-y-4" aria-label="Lista tematów dnia">
          {visibleCards.length === 0 ? (
            <div className="rounded-2xl bg-paper-card dark:bg-night-card border border-paper-border dark:border-night-border p-8 text-center">
              <p className="font-serif text-xl text-paper-ink dark:text-night-ink">
                Brak tematów dla wybranych kategorii w dzisiejszym wydaniu.
              </p>
              <button
                type="button"
                onClick={() => setIsCustomizeOpen(true)}
                className="mt-5 rounded-full border border-paper-border dark:border-night-border px-5 py-2 text-xs font-medium text-paper-ink dark:text-night-ink hover:bg-paper-bg dark:hover:bg-night-bg transition-colors"
              >
                Dostosuj kategorie
              </button>
            </div>
          ) : (
            visibleCards.map((card, index) => (
              <BriefItem
                key={card.id}
                index={index}
                card={card}
                isExpanded={expandedIds.has(card.id)}
                isRead={readIds.has(card.id)}
                onToggleExpand={() => handleToggleExpand(card.id)}
                onToggleRead={() => toggleRead(card.id)}
              />
            ))
          )}
        </section>

        {/* The Finish Line */}
        <CompletionScreen
          nextEditionAt={edition.next_edition_at}
          onScrollToTop={scrollToTop}
        />
      </main>

      <CustomizeModal
        isOpen={isCustomizeOpen}
        prefs={prefs}
        categoryCounts={rawCategoryCounts}
        onToggleCategory={toggleCategory}
        onMoveCategory={moveCategory}
        onReset={resetPrefs}
        onClose={() => setIsCustomizeOpen(false)}
      />

      <AboutModal
        isOpen={isAboutOpen}
        editionDate={edition.edition_date}
        mode={edition.mode}
        onClose={() => setIsAboutOpen(false)}
      />
    </div>
  );
}

export default App;
