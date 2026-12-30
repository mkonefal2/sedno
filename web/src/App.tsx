import { TouchEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Check, ChevronLeft, ChevronRight } from 'lucide-react';
import { AboutModal } from './components/AboutModal';
import { BottomNav } from './components/BottomNav';
import { CompletionScreen } from './components/CompletionScreen';
import { EditionIndex } from './components/EditionIndex';
import { Header } from './components/Header';
import { NewsCard } from './components/NewsCard';
import { useTheme } from './hooks/useTheme';
import { Category, Edition } from './types';

const CATEGORY_ORDER: Category[] = ['Polska', 'Świat', 'Gospodarka', 'Tech'];
const SWIPE_THRESHOLD_PX = 48;
const SWIPE_AXIS_RATIO = 1.4;

type SelectedCategory = 'Wszystkie' | Category;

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

  const visibleCards = useMemo(() => {
    if (!edition) return [];
    if (selectedCategory === 'Wszystkie') return edition.cards;
    return edition.cards.filter((card) => card.category === selectedCategory);
  }, [edition, selectedCategory]);

  const totalCards = visibleCards.length;
  const isCompleted = totalCards > 0 && currentIndex >= totalCards;
  const currentCard =
    !isCompleted && currentIndex >= 0 && currentIndex < totalCards
      ? visibleCards[currentIndex]
      : null;

  // Persist currently viewed card as visited so the desktop index can dim it subtly.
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
      scrollTopInstant();
    },
    [scrollTopInstant]
  );

  const handleSelectCard = useCallback(
    (index: number) => {
      if (index < 0 || index >= totalCards) return;
      setCurrentIndex(index);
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
    setCurrentIndex(0);
    scrollTopInstant();
  }, [scrollTopInstant]);

  useEffect(() => {
    if (!edition || isAboutOpen || isCompleted || totalCards === 0) {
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
  }, [edition, isAboutOpen, isCompleted, totalCards, goNext, goPrev]);

  const handleTouchStart = useCallback(
    (event: TouchEvent<HTMLElement>) => {
      if (isAboutOpen || isCompleted || event.touches.length !== 1) {
        touchStartRef.current = null;
        return;
      }
      const touch = event.touches[0];
      touchStartRef.current = { x: touch.clientX, y: touch.clientY };
    },
    [isAboutOpen, isCompleted]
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
      if (!start || isAboutOpen || isCompleted || event.changedTouches.length !== 1) {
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
    [isAboutOpen, isCompleted, goNext, goPrev]
  );

  if (loading) {
    return (
      <div className="min-h-[100dvh] safe-area-shell flex items-center justify-center px-5 bg-paper-bg dark:bg-night-bg">
        <div className="text-center">
          <p className="font-mono uppercase font-semibold tracking-[0.35em] pl-[0.35em] text-xl leading-none text-paper-ink dark:text-night-ink">
            SEDNO
          </p>
          <p className="mt-3 text-xs text-paper-muted dark:text-night-muted">
            Wczytywanie dzisiejszego wydania…
          </p>
        </div>
      </div>
    );
  }

  if (error || !edition) {
    return (
      <div className="min-h-[100dvh] safe-area-shell flex items-center justify-center px-5 bg-paper-bg dark:bg-night-bg">
        <div className="w-full max-w-[420px] rounded-xl bg-paper-card dark:bg-night-card border border-paper-border dark:border-night-border p-7 text-center">
          <p className="font-serif text-2xl font-medium text-paper-ink dark:text-night-ink">
            Brak połączenia z wydaniem
          </p>
          <p className="mt-2 text-sm leading-[1.65] text-paper-muted dark:text-night-muted">
            {error ?? 'Nie znaleziono danych wydania.'}
          </p>
          <button
            type="button"
            onClick={() => void fetchEdition()}
            className="mt-6 rounded-xl bg-paper-accent hover:bg-paper-accent-hover dark:bg-[#2F5D50] dark:hover:bg-[#386E5F] text-[#F7F5F0] px-5 min-h-[44px] text-sm font-medium transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
          >
            Spróbuj ponownie
          </button>
        </div>
      </div>
    );
  }

  const tabs: SelectedCategory[] = ['Wszystkie', ...availableCategories];
  const isLastCard = totalCards > 0 && currentIndex === totalCards - 1;

  return (
    <div className="min-h-[100dvh] flex flex-col bg-paper-bg dark:bg-night-bg">
      <Header
        editionDate={edition.edition_date}
        currentIndex={currentIndex}
        totalCards={totalCards}
        isCompleted={isCompleted}
        theme={theme}
        onToggleTheme={toggleTheme}
        onOpenAbout={() => setIsAboutOpen(true)}
        onBrandClick={handleReviewAgain}
      />

      <main className="flex-1 w-full max-w-[1480px] mx-auto px-5 sm:px-6 lg:px-8 py-5 lg:py-8 flex flex-col">
        {availableCategories.length > 1 && (
          <nav
            aria-label="Filtr kategorii"
            className="mb-5 lg:mb-7 flex items-center gap-6 overflow-x-auto border-b border-paper-border/75 dark:border-night-border"
          >
            {tabs.map((category) => {
              const isActive = selectedCategory === category;
              const count =
                category === 'Wszystkie'
                  ? edition.cards.length
                  : categoryCounts[category];

              return (
                <button
                  key={category}
                  type="button"
                  onClick={() => handleSelectCategory(category)}
                  aria-current={isActive ? 'true' : undefined}
                  className={[
                    'shrink-0 pb-2.5 -mb-px text-[13px] transition-colors border-b-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent rounded-t-sm',
                    isActive
                      ? 'border-paper-accent dark:border-night-accent font-medium text-paper-ink dark:text-night-ink'
                      : 'border-transparent text-paper-muted hover:text-paper-ink dark:text-night-muted dark:hover:text-night-ink',
                  ].join(' ')}
                >
                  <span>{category}</span>{' '}
                  <span className="font-mono text-[11px] tabular-nums opacity-70">
                    {count}
                  </span>
                </button>
              );
            })}
          </nav>
        )}

        {totalCards === 0 ? (
          <div className="w-full max-w-[560px] mx-auto rounded-xl bg-paper-card dark:bg-night-card border border-paper-border dark:border-night-border p-8 text-center">
            <p className="font-serif text-2xl font-medium text-paper-ink dark:text-night-ink">
              Dzisiejsze wydanie nie zawiera jeszcze żadnych faktów.
            </p>
            <button
              type="button"
              onClick={() => void fetchEdition()}
              className="mt-6 rounded-xl border border-paper-border dark:border-night-border px-5 min-h-[44px] text-sm font-medium text-paper-ink dark:text-night-ink hover:bg-paper-bg dark:hover:bg-night-bg transition-colors"
            >
              Odśwież wydanie
            </button>
          </div>
        ) : (
          <div className="flex-1 lg:grid lg:grid-cols-[minmax(480px,54%)_1fr] lg:gap-8 xl:grid-cols-[640px_1fr] xl:gap-10 2xl:grid-cols-[680px_1fr] 2xl:gap-12 lg:items-start">
            <EditionIndex
              cards={visibleCards}
              activeIndex={currentIndex}
              isCompleted={isCompleted}
              visitedIds={visitedIds}
              onSelectCard={handleSelectCard}
            />

            <div
              className="w-full max-w-[560px] mx-auto lg:max-w-none min-w-0"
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

                    <div className="hidden lg:flex mt-6 items-center justify-between gap-4">
                      <button
                        type="button"
                        onClick={goPrev}
                        disabled={currentIndex <= 0}
                        className="inline-flex items-center gap-2 rounded-xl border border-paper-border dark:border-night-border bg-paper-card dark:bg-night-card px-5 min-h-[44px] text-sm font-medium text-paper-ink dark:text-night-ink hover:border-paper-muted/50 dark:hover:border-night-muted/50 disabled:opacity-35 disabled:cursor-not-allowed transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
                      >
                        <ChevronLeft className="w-4 h-4" aria-hidden="true" />
                        <span>Poprzednia</span>
                      </button>

                      <span className="font-mono text-[11px] text-paper-muted/75 dark:text-night-muted/75">
                        ← → lub ↑ ↓
                      </span>

                      <button
                        type="button"
                        onClick={goNext}
                        className="inline-flex items-center gap-2 rounded-xl bg-paper-accent hover:bg-paper-accent-hover dark:bg-[#2F5D50] dark:hover:bg-[#386E5F] text-[#F7F5F0] px-5 min-h-[44px] text-sm font-medium transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
                      >
                        <span>{isLastCard ? 'Zakończ' : 'Następna'}</span>
                        {isLastCard ? (
                          <Check className="w-4 h-4" aria-hidden="true" />
                        ) : (
                          <ChevronRight className="w-4 h-4" aria-hidden="true" />
                        )}
                      </button>
                    </div>
                  </>
                )
              )}
            </div>
          </div>
        )}
      </main>

      {!isCompleted && totalCards > 0 && (
        <BottomNav
          canPrev={currentIndex > 0}
          isLastCard={isLastCard}
          onPrev={goPrev}
          onNext={goNext}
        />
      )}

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
