import { TouchEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AboutModal } from './components/AboutModal';
import { AnalysesSection } from './components/AnalysesSection';
import { BottomNav } from './components/BottomNav';
import { CompletionScreen } from './components/CompletionScreen';
import { EditionIndex, MobileEditionIndex } from './components/EditionIndex';
import { Header } from './components/Header';
import { NewsCard } from './components/NewsCard';
import { useTheme } from './hooks/useTheme';
import { Category, Edition } from './types';
import {
  formatEditionDate,
  formatEditionTime,
  getEditionAgeHours,
} from './utils/formatDate';

const CATEGORY_ORDER: Category[] = ['Polska', 'Świat', 'Gospodarka', 'Tech'];
const SWIPE_THRESHOLD_PX = 48;
const SWIPE_AXIS_RATIO = 1.4;
const STALE_EDITION_HOURS = 28;

type SelectedCategory = 'Wszystkie' | Category | 'Analizy';

function visitedStorageKey(editionDate: string): string {
  return `sedno_visited_${editionDate}`;
}

function loadVisitedIds(editionDate: string | null): Set<string> {
  if (!editionDate) return new Set();
  try {
    const raw = window.localStorage.getItem(visitedStorageKey(editionDate));
    if (!raw) return new Set();
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed)) {
      return new Set(parsed.filter((item): item is string => typeof item === 'string'));
    }
  } catch {
    // Ignore storage access errors.
  }
  return new Set();
}

export function App() {
  const { theme, toggleTheme } = useTheme();

  const [edition, setEdition] = useState<Edition | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedCategory, setSelectedCategory] =
    useState<SelectedCategory>('Wszystkie');
  const [currentIndex, setCurrentIndex] = useState(0);
  const [visitedIds, setVisitedIds] = useState<Set<string>>(() => new Set());
  const [isAboutOpen, setIsAboutOpen] = useState(false);
  const [isIndexOpen, setIsIndexOpen] = useState(false);

  const touchStartRef = useRef<{ x: number; y: number } | null>(null);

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
      setSelectedCategory('Wszystkie');
      setCurrentIndex(0);
      setIsIndexOpen(false);
      setVisitedIds(loadVisitedIds(data.edition_date));
    } catch {
      setError('Nie udało się wczytać dzisiejszego wydania.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void fetchEdition();
  }, [fetchEdition]);

  const categoryCounts = useMemo<Record<Category, number>>(() => {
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

  const availableCategories = useMemo<Category[]>(
    () => CATEGORY_ORDER.filter((cat) => categoryCounts[cat] > 0),
    [categoryCounts]
  );

  const analyses = edition?.analyses ?? [];
  const isAnalysesTab = selectedCategory === 'Analizy';

  const visibleCards = useMemo(() => {
    if (!edition || selectedCategory === 'Analizy') return [];
    if (selectedCategory === 'Wszystkie') return edition.cards;
    return edition.cards.filter((card) => card.category === selectedCategory);
  }, [edition, selectedCategory]);

  const totalCards = visibleCards.length;
  const isCompleted = !isAnalysesTab && totalCards > 0 && currentIndex >= totalCards;
  const currentCard =
    !isAnalysesTab && !isCompleted && currentIndex >= 0 && currentIndex < totalCards
      ? visibleCards[currentIndex]
      : null;

  const editionAgeHours = edition ? getEditionAgeHours(edition.generated_at) : null;
  const isStaleEdition =
    editionAgeHours !== null && editionAgeHours >= STALE_EDITION_HOURS;

  // Persist currently viewed card as visited so the index can dim it subtly.
  useEffect(() => {
    if (!edition || !currentCard) return;
    setVisitedIds((prev) => {
      if (prev.has(currentCard.id)) return prev;
      const next = new Set(prev);
      next.add(currentCard.id);
      try {
        window.localStorage.setItem(
          visitedStorageKey(edition.edition_date),
          JSON.stringify(Array.from(next))
        );
      } catch {
        // Ignore storage access errors.
      }
      return next;
    });
  }, [edition, currentCard]);

  const scrollTopInstant = useCallback(() => {
    window.scrollTo({ top: 0 });
  }, []);

  const handleSelectCategory = useCallback(
    (category: SelectedCategory) => {
      setSelectedCategory(category);
      setCurrentIndex(0);
      setIsIndexOpen(false);
      scrollTopInstant();
    },
    [scrollTopInstant]
  );

  const handleSelectCard = useCallback(
    (index: number) => {
      if (index < 0 || index >= totalCards) return;
      setCurrentIndex(index);
      setIsIndexOpen(false);
      scrollTopInstant();
    },
    [totalCards, scrollTopInstant]
  );

  const goNext = useCallback(() => {
    if (totalCards === 0) return;
    setCurrentIndex((prev) => (prev >= totalCards ? prev : prev + 1));
    scrollTopInstant();
  }, [totalCards, scrollTopInstant]);

  const goPrev = useCallback(() => {
    setCurrentIndex((prev) => (prev <= 0 || prev >= totalCards ? prev : prev - 1));
    scrollTopInstant();
  }, [totalCards, scrollTopInstant]);

  const handleReviewAgain = useCallback(() => {
    setSelectedCategory('Wszystkie');
    setCurrentIndex(0);
    setIsIndexOpen(false);
    scrollTopInstant();
  }, [scrollTopInstant]);

  useEffect(() => {
    if (
      !edition ||
      isAboutOpen ||
      isIndexOpen ||
      isAnalysesTab ||
      isCompleted ||
      totalCards === 0
    ) {
      return;
    }

    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.tagName === 'SELECT' ||
          target.isContentEditable)
      ) {
        return;
      }

      if (event.key === 'ArrowRight' || event.key === 'ArrowDown') {
        event.preventDefault();
        goNext();
      } else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') {
        event.preventDefault();
        goPrev();
      }
    };

    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [
    edition,
    isAboutOpen,
    isIndexOpen,
    isAnalysesTab,
    isCompleted,
    totalCards,
    goNext,
    goPrev,
  ]);

  const handleTouchStart = useCallback(
    (event: TouchEvent<HTMLElement>) => {
      if (
        isAboutOpen ||
        isIndexOpen ||
        isAnalysesTab ||
        isCompleted ||
        event.touches.length !== 1
      ) {
        touchStartRef.current = null;
        return;
      }
      const touch = event.touches[0];
      touchStartRef.current = { x: touch.clientX, y: touch.clientY };
    },
    [isAboutOpen, isIndexOpen, isAnalysesTab, isCompleted]
  );

  const handleTouchMove = useCallback((event: TouchEvent<HTMLElement>) => {
    if (event.touches.length !== 1) {
      touchStartRef.current = null;
    }
  }, []);

  const handleTouchEnd = useCallback(
    (event: TouchEvent<HTMLElement>) => {
      const start = touchStartRef.current;
      touchStartRef.current = null;
      if (
        !start ||
        isAboutOpen ||
        isIndexOpen ||
        isAnalysesTab ||
        isCompleted ||
        event.changedTouches.length !== 1
      ) {
        return;
      }

      const touch = event.changedTouches[0];
      const dx = touch.clientX - start.x;
      const dy = touch.clientY - start.y;

      if (
        Math.abs(dx) >= SWIPE_THRESHOLD_PX &&
        Math.abs(dx) > Math.abs(dy) * SWIPE_AXIS_RATIO
      ) {
        if (dx < 0) {
          goNext();
        } else {
          goPrev();
        }
      }
    },
    [isAboutOpen, isIndexOpen, isAnalysesTab, isCompleted, goNext, goPrev]
  );

  if (loading) {
    return (
      <div className="min-h-[100dvh] safe-area-shell flex items-center justify-center px-5 bg-paper-bg dark:bg-night-bg">
        <div className="text-center">
          <p className="font-mono uppercase font-semibold tracking-[0.35em] pl-[0.35em] text-xl leading-none text-paper-ink dark:text-night-ink">
            SEDNO
          </p>
          <p className="mt-3 font-mono text-[11px] uppercase tracking-[0.12em] text-paper-muted dark:text-night-muted">
            Wczytywanie wydania…
          </p>
        </div>
      </div>
    );
  }

  if (error || !edition) {
    return (
      <div className="min-h-[100dvh] safe-area-shell flex items-center justify-center px-5 bg-paper-bg dark:bg-night-bg">
        <div className="w-full max-w-[420px] border-t border-b border-[#DDD8CE] dark:border-[#2A2926] py-8 text-center">
          <p className="font-serif text-2xl font-medium text-paper-ink dark:text-night-ink">
            Brak połączenia z wydaniem
          </p>
          <p className="mt-3 text-sm leading-[1.65] text-paper-muted dark:text-night-muted">
            {error ?? 'Nie znaleziono danych wydania.'}
          </p>
          <button
            type="button"
            onClick={() => void fetchEdition()}
            className="mt-6 font-mono text-xs uppercase tracking-[0.12em] text-paper-ink dark:text-night-ink border-b border-paper-ink/40 dark:border-night-ink/40 pb-1 hover:border-paper-accent hover:text-paper-accent dark:hover:border-night-accent dark:hover:text-night-accent transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
          >
            Spróbuj ponownie
          </button>
        </div>
      </div>
    );
  }

  const cardTabs: SelectedCategory[] = ['Wszystkie', ...availableCategories];
  const hasAnalyses = analyses.length > 0;
  const isLastCard = totalCards > 0 && currentIndex === totalCards - 1;
  const generatedTime = formatEditionTime(edition.generated_at);

  return (
    <div className="min-h-[100dvh] flex flex-col bg-paper-bg dark:bg-night-bg">
      <Header
        editionDate={edition.edition_date}
        generatedAt={edition.generated_at}
        currentIndex={currentIndex}
        totalCards={totalCards}
        isCompleted={isCompleted}
        isAnalysesTab={isAnalysesTab}
        theme={theme}
        onToggleTheme={toggleTheme}
        onOpenAbout={() => setIsAboutOpen(true)}
        onOpenIndex={totalCards > 0 ? () => setIsIndexOpen(true) : undefined}
        onBrandClick={handleReviewAgain}
      />

      <main className="flex-1 w-full max-w-[1480px] mx-auto px-5 sm:px-6 lg:px-8 py-5 lg:py-8 flex flex-col">
        {isStaleEdition && (
          <div
            role="status"
            className="mb-5 px-4 py-2.5 border border-[#DDD8CE] dark:border-[#2A2926] bg-black/[0.02] dark:bg-white/[0.03] flex flex-wrap items-center justify-between gap-3 text-[13px] text-paper-muted dark:text-night-muted"
          >
            <span>
              Wyświetlasz archiwalne wydanie z {formatEditionDate(edition.edition_date)}
              {generatedTime ? ` (${generatedTime})` : ''}.
            </span>
            <button
              type="button"
              onClick={() => void fetchEdition()}
              className="shrink-0 font-mono text-[11px] uppercase tracking-[0.12em] text-paper-accent dark:text-night-accent hover:opacity-75 transition-opacity focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
            >
              Sprawdź nowsze
            </button>
          </div>
        )}

        {(availableCategories.length > 1 || hasAnalyses) && (
          <nav
            aria-label="Filtr kategorii"
            className="mb-6 lg:mb-8 flex items-center gap-6 sm:gap-8 overflow-x-auto border-b border-[#DDD8CE] dark:border-[#2A2926]"
          >
            {cardTabs.map((category) => {
              const isActive = selectedCategory === category;
              const count =
                category === 'Wszystkie'
                  ? edition.cards.length
                  : categoryCounts[category as Category];

              return (
                <button
                  key={category}
                  type="button"
                  onClick={() => handleSelectCategory(category)}
                  aria-current={isActive ? 'true' : undefined}
                  className={[
                    'shrink-0 pb-3 -mb-px text-[13px] transition-colors border-b-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent',
                    isActive
                      ? 'border-paper-accent dark:border-night-accent font-medium text-paper-ink dark:text-night-ink'
                      : 'border-transparent text-paper-muted hover:text-paper-ink dark:text-night-muted dark:hover:text-night-ink',
                  ].join(' ')}
                >
                  <span>{category}</span>{' '}
                  <span className="font-mono text-[11px] tabular-nums opacity-75">
                    {count}
                  </span>
                </button>
              );
            })}

            {hasAnalyses && (
              <>
                <span
                  className="shrink-0 h-3.5 w-px bg-[#DDD8CE] dark:bg-[#2A2926] mb-3"
                  aria-hidden="true"
                />
                <button
                  type="button"
                  onClick={() => handleSelectCategory('Analizy')}
                  aria-current={isAnalysesTab ? 'true' : undefined}
                  className={[
                    'shrink-0 pb-3 -mb-px text-[13px] transition-colors border-b-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent',
                    isAnalysesTab
                      ? 'border-paper-accent dark:border-night-accent font-medium text-paper-ink dark:text-night-ink'
                      : 'border-transparent text-paper-muted hover:text-paper-ink dark:text-night-muted dark:hover:text-night-ink',
                  ].join(' ')}
                >
                  <span>Analizy</span>{' '}
                  <span className="font-mono text-[11px] tabular-nums opacity-75">
                    {analyses.length}
                  </span>
                </button>
              </>
            )}
          </nav>
        )}

        {isAnalysesTab ? (
          <AnalysesSection analyses={analyses} standalone />
        ) : totalCards === 0 ? (
          <div className="w-full max-w-[560px] mx-auto py-12 border-t border-b border-[#DDD8CE] dark:border-[#2A2926] text-center">
            <p className="font-serif text-2xl font-medium text-paper-ink dark:text-night-ink">
              Dzisiejsze wydanie nie zawiera jeszcze żadnych faktów.
            </p>
            <button
              type="button"
              onClick={() => void fetchEdition()}
              className="mt-6 font-mono text-xs uppercase tracking-[0.12em] text-paper-ink dark:text-night-ink border-b border-paper-ink/40 dark:border-night-ink/40 pb-1 hover:border-paper-accent hover:text-paper-accent dark:hover:border-night-accent dark:hover:text-night-accent transition-colors"
            >
              Odśwież wydanie
            </button>
          </div>
        ) : (
          <>
            <div className="flex-1 lg:grid lg:grid-cols-[minmax(480px,54%)_1fr] xl:grid-cols-[640px_1fr] 2xl:grid-cols-[680px_1fr] lg:items-start">
              <EditionIndex
                cards={visibleCards}
                activeIndex={currentIndex}
                isCompleted={isCompleted}
                visitedIds={visitedIds}
                onSelectCard={handleSelectCard}
              />

              <div
                className="w-full max-w-[560px] mx-auto lg:max-w-none min-w-0 lg:pl-10 xl:pl-12 lg:sticky lg:top-8 lg:self-start"
                onTouchStart={handleTouchStart}
                onTouchMove={handleTouchMove}
                onTouchEnd={handleTouchEnd}
              >
                {isCompleted ? (
                  <CompletionScreen
                    nextEditionAt={edition.next_edition_at}
                    onReviewAgain={handleReviewAgain}
                  />
                ) : (
                  currentCard && (
                    <>
                      <NewsCard
                        key={currentCard.id}
                        card={currentCard}
                        index={currentIndex}
                        total={totalCards}
                      />

                      <div className="hidden lg:flex mt-10 pt-6 border-t border-[#DDD8CE] dark:border-[#2A2926] items-center justify-between gap-4">
                        <button
                          type="button"
                          onClick={goPrev}
                          disabled={currentIndex <= 0}
                          className="font-mono text-xs uppercase tracking-[0.12em] text-paper-muted hover:text-paper-accent dark:text-night-muted dark:hover:text-night-accent disabled:opacity-30 disabled:cursor-not-allowed transition-colors py-1 focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
                        >
                          ← Poprzednia
                        </button>

                        <span className="font-mono text-[11px] uppercase tracking-[0.12em] text-paper-muted/70 dark:text-night-muted/70">
                          ← → lub ↑ ↓
                        </span>

                        <button
                          type="button"
                          onClick={goNext}
                          className="font-mono text-xs uppercase tracking-[0.12em] font-semibold text-paper-accent dark:text-night-accent hover:opacity-75 transition-opacity py-1 focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
                        >
                          {isLastCard ? 'Zakończ →' : 'Następna →'}
                        </button>
                      </div>
                    </>
                  )
                )}
              </div>
            </div>

            {hasAnalyses && (
              <AnalysesSection
                analyses={analyses}
                className={isCompleted ? '' : 'hidden lg:block'}
              />
            )}
          </>
        )}
      </main>

      {!isAnalysesTab && !isCompleted && totalCards > 0 && (
        <BottomNav
          canPrev={currentIndex > 0}
          isLastCard={isLastCard}
          onPrev={goPrev}
          onNext={goNext}
        />
      )}

      {!isAnalysesTab && totalCards > 0 && (
        <MobileEditionIndex
          isOpen={isIndexOpen}
          cards={visibleCards}
          activeIndex={currentIndex}
          isCompleted={isCompleted}
          visitedIds={visitedIds}
          onSelectCard={handleSelectCard}
          onClose={() => setIsIndexOpen(false)}
        />
      )}

      <AboutModal
        isOpen={isAboutOpen}
        editionDate={edition.edition_date}
        sourcesRegistry={edition.sources_registry ?? []}
        onClose={() => setIsAboutOpen(false)}
      />
    </div>
  );
}

export default App;
