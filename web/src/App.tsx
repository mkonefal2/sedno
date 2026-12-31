import { TouchEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AboutModal } from './components/AboutModal';
import { BottomNav } from './components/BottomNav';
import { CompletionScreen } from './components/CompletionScreen';
import { EditionIndex, MobileEditionIndex } from './components/EditionIndex';
import { Header } from './components/Header';
import { NewsCard } from './components/NewsCard';
import { useFontSize } from './hooks/useFontSize';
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

type SelectedCategory = 'Wszystkie' | Category;

function visitedStorageKey(editionDate: string): string {
  return `sedno_visited_${editionDate}`;
}

function completedStorageKey(editionDate: string): string {
  return `sedno_completed_${editionDate}`;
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

function loadCompleted(editionDate: string | null): boolean {
  if (!editionDate) return false;
  try {
    return window.localStorage.getItem(completedStorageKey(editionDate)) === '1';
  } catch {
    return false;
  }
}

function saveCompleted(editionDate: string, done: boolean): void {
  try {
    if (done) {
      window.localStorage.setItem(completedStorageKey(editionDate), '1');
    } else {
      window.localStorage.removeItem(completedStorageKey(editionDate));
    }
  } catch {
    // Ignore storage access errors.
  }
}

function parseCardIdFromHash(hash: string): string | null {
  if (!hash.startsWith('#karta=')) return null;
  const raw = hash.slice('#karta='.length);
  if (!raw) return null;
  try {
    return decodeURIComponent(raw);
  } catch {
    return raw;
  }
}

export function App() {
  const { theme, toggleTheme } = useTheme();
  const { fontSize, toggleFontSize } = useFontSize();

  const [edition, setEdition] = useState<Edition | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedCategory, setSelectedCategory] =
    useState<SelectedCategory>('Wszystkie');
  const [currentIndex, setCurrentIndex] = useState(0);
  const [returnedCompleted, setReturnedCompleted] = useState(false);
  const [visitedIds, setVisitedIds] = useState<Set<string>>(() => new Set());
  const [isAboutOpen, setIsAboutOpen] = useState(false);
  const [isIndexOpen, setIsIndexOpen] = useState(false);
  const [navDirection, setNavDirection] = useState<'next' | 'prev' | 'jump'>('jump');
  const [dragOffsetX, setDragOffsetX] = useState(0);
  const [isDragging, setIsDragging] = useState(false);

  const touchStateRef = useRef<{
    startX: number;
    startY: number;
    axis: 'undecided' | 'horizontal' | 'vertical';
  } | null>(null);
  const readingContentRef = useRef<HTMLDivElement | null>(null);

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
      setVisitedIds(loadVisitedIds(data.edition_date));
      setIsIndexOpen(false);
      setSelectedCategory('Wszystkie');
      setNavDirection('jump');

      const hashCardId = parseCardIdFromHash(window.location.hash);
      const matchedIdx = hashCardId
        ? data.cards.findIndex((card) => card.id === hashCardId)
        : -1;

      if (matchedIdx >= 0) {
        setCurrentIndex(matchedIdx);
        setReturnedCompleted(false);
      } else if (data.cards.length > 0 && loadCompleted(data.edition_date)) {
        setCurrentIndex(data.cards.length);
        setReturnedCompleted(true);
      } else {
        setCurrentIndex(0);
        setReturnedCompleted(false);
      }
    } catch {
      setError('Nie udało się wczytać dzisiejszego wydania.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void fetchEdition();
  }, [fetchEdition]);

  // Handle opening another #karta=<id> link while the app is already loaded.
  useEffect(() => {
    if (!edition) return;
    const onHashChange = () => {
      const hashCardId = parseCardIdFromHash(window.location.hash);
      if (!hashCardId) return;
      const idx = edition.cards.findIndex((card) => card.id === hashCardId);
      if (idx >= 0) {
        setSelectedCategory('Wszystkie');
        setNavDirection('jump');
        setCurrentIndex(idx);
        setReturnedCompleted(false);
        setIsIndexOpen(false);
        window.scrollTo({ top: 0 });
      }
    };
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, [edition]);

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
  const displayedIndex =
    totalCards > 0 ? Math.min(Math.max(currentIndex, 0), totalCards - 1) : 0;
  const displayedCard = totalCards > 0 ? visibleCards[displayedIndex] : null;

  useEffect(() => {
    const el = readingContentRef.current as (HTMLDivElement & { inert?: boolean }) | null;
    if (el) {
      el.inert = isCompleted;
    }
  }, [isCompleted]);

  const editionAgeHours = edition ? getEditionAgeHours(edition.generated_at) : null;
  const isStaleEdition =
    editionAgeHours !== null && editionAgeHours >= STALE_EDITION_HOURS;

  // Persist completion of the full daily edition so reopening later shows the done screen.
  useEffect(() => {
    if (
      edition &&
      selectedCategory === 'Wszystkie' &&
      totalCards > 0 &&
      currentIndex >= totalCards
    ) {
      saveCompleted(edition.edition_date, true);
    }
  }, [edition, selectedCategory, totalCards, currentIndex]);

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

  const clearCardHash = useCallback(() => {
    if (window.location.hash.startsWith('#karta=')) {
      window.history.replaceState(
        null,
        '',
        `${window.location.pathname}${window.location.search}`
      );
    }
  }, []);

  const handleSelectCategory = useCallback(
    (category: SelectedCategory) => {
      setSelectedCategory(category);
      setNavDirection('jump');
      setCurrentIndex(0);
      setReturnedCompleted(false);
      setIsIndexOpen(false);
      clearCardHash();
      scrollTopInstant();
    },
    [clearCardHash, scrollTopInstant]
  );

  const handleSelectCard = useCallback(
    (index: number) => {
      if (index < 0 || index >= totalCards) return;
      setNavDirection('jump');
      setCurrentIndex(index);
      setReturnedCompleted(false);
      setIsIndexOpen(false);
      clearCardHash();
      scrollTopInstant();
    },
    [totalCards, clearCardHash, scrollTopInstant]
  );

  const goNext = useCallback(() => {
    if (totalCards === 0) return;
    setNavDirection('next');
    setCurrentIndex((prev) => (prev >= totalCards ? prev : prev + 1));
    clearCardHash();
    scrollTopInstant();
  }, [totalCards, clearCardHash, scrollTopInstant]);

  const goPrev = useCallback(() => {
    setNavDirection('prev');
    setCurrentIndex((prev) => (prev <= 0 || prev >= totalCards ? prev : prev - 1));
    clearCardHash();
    scrollTopInstant();
  }, [totalCards, clearCardHash, scrollTopInstant]);

  const handleReviewAgain = useCallback(() => {
    if (edition && isCompleted) {
      saveCompleted(edition.edition_date, false);
    }
    setSelectedCategory('Wszystkie');
    setNavDirection('jump');
    setCurrentIndex(0);
    setReturnedCompleted(false);
    setIsIndexOpen(false);
    clearCardHash();
    scrollTopInstant();
  }, [edition, isCompleted, clearCardHash, scrollTopInstant]);

  useEffect(() => {
    if (!edition || isAboutOpen || isIndexOpen || isCompleted || totalCards === 0) {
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
  }, [edition, isAboutOpen, isIndexOpen, isCompleted, totalCards, goNext, goPrev]);

  const handleTouchStart = useCallback(
    (event: TouchEvent<HTMLElement>) => {
      if (isAboutOpen || isIndexOpen || isCompleted || event.touches.length !== 1) {
        touchStateRef.current = null;
        return;
      }
      const touch = event.touches[0];
      if (touch.clientX < 18 || touch.clientX > window.innerWidth - 18) {
        touchStateRef.current = null;
        return;
      }
      touchStateRef.current = {
        startX: touch.clientX,
        startY: touch.clientY,
        axis: 'undecided',
      };
      setIsDragging(false);
      setDragOffsetX(0);
    },
    [isAboutOpen, isIndexOpen, isCompleted]
  );

  const handleTouchMove = useCallback(
    (event: TouchEvent<HTMLElement>) => {
      const state = touchStateRef.current;
      if (!state || event.touches.length !== 1) {
        touchStateRef.current = null;
        setIsDragging(false);
        setDragOffsetX(0);
        return;
      }
      const touch = event.touches[0];
      const dx = touch.clientX - state.startX;
      const dy = touch.clientY - state.startY;

      if (state.axis === 'undecided') {
        if (Math.abs(dx) < 10 && Math.abs(dy) < 10) {
          return;
        }
        state.axis = Math.abs(dx) > Math.abs(dy) * 1.25 ? 'horizontal' : 'vertical';
        if (state.axis === 'horizontal') {
          setIsDragging(true);
        }
      }

      if (state.axis === 'horizontal') {
        const clamped =
          dx > 0 && currentIndex === 0
            ? Math.min(24, dx * 0.14)
            : Math.max(-72, Math.min(72, dx * 0.36));
        setDragOffsetX(clamped);
      }
    },
    [currentIndex]
  );

  const handleTouchCancel = useCallback(() => {
    touchStateRef.current = null;
    setIsDragging(false);
    setDragOffsetX(0);
  }, []);

  const handleTouchEnd = useCallback(
    (event: TouchEvent<HTMLElement>) => {
      const state = touchStateRef.current;
      touchStateRef.current = null;
      setIsDragging(false);
      setDragOffsetX(0);
      if (
        !state ||
        isAboutOpen ||
        isIndexOpen ||
        isCompleted ||
        event.changedTouches.length !== 1
      ) {
        return;
      }

      const touch = event.changedTouches[0];
      const dx = touch.clientX - state.startX;
      const dy = touch.clientY - state.startY;

      const isHorizontalSwipe =
        state.axis === 'horizontal'
          ? Math.abs(dx) >= SWIPE_THRESHOLD_PX
          : Math.abs(dx) >= SWIPE_THRESHOLD_PX &&
            Math.abs(dx) > Math.abs(dy) * SWIPE_AXIS_RATIO;

      if (isHorizontalSwipe) {
        if (dx < 0) {
          goNext();
        } else {
          goPrev();
        }
      }
    },
    [isAboutOpen, isIndexOpen, isCompleted, goNext, goPrev]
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
        theme={theme}
        fontSize={fontSize}
        onToggleTheme={toggleTheme}
        onToggleFontSize={toggleFontSize}
        onOpenAbout={() => setIsAboutOpen(true)}
        onBrandClick={handleReviewAgain}
      />

      <main className="flex-1 w-full max-w-[1480px] mx-auto px-5 sm:px-6 lg:px-8 pt-2 pb-6 sm:py-5 lg:py-8 flex flex-col">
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

        <div
          className={[
            'relative flex-1 flex flex-col',
            isCompleted ? 'min-h-[420px]' : '',
          ].join(' ')}
        >
          <div
            ref={readingContentRef}
            aria-hidden={isCompleted}
            className={[
              'flex-1 flex flex-col transition-opacity duration-500 ease-out',
              isCompleted
                ? 'max-h-[calc(100dvh-136px)] lg:max-h-[calc(100dvh-156px)] overflow-hidden pointer-events-none select-none opacity-45'
                : 'opacity-100',
            ].join(' ')}
          >
            {availableCategories.length > 1 && (
              <nav
                aria-label="Filtr kategorii"
                className="mb-4 sm:mb-6 lg:mb-8 -mx-5 px-5 sm:mx-0 sm:px-0 flex items-center gap-4 sm:gap-7 overflow-x-auto overflow-y-hidden no-scrollbar shadow-[inset_0_-1px_0_0_#DDD8CE] dark:shadow-[inset_0_-1px_0_0_#2A2926]"
              >
                {cardTabs.map((category) => {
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
                        'shrink-0 py-2.5 text-[13px] transition-colors border-b-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent',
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
              </nav>
            )}

            {totalCards === 0 ? (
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
                  onTouchCancel={handleTouchCancel}
                >
                  {displayedCard && (
                    <>
                      <div
                        className={
                          isDragging
                            ? 'will-change-transform'
                            : 'transition-transform duration-200 ease-out'
                        }
                        style={
                          dragOffsetX !== 0
                            ? {
                                transform: `translate3d(${dragOffsetX}px, 0, 0)`,
                                opacity: Math.max(0.72, 1 - Math.abs(dragOffsetX) / 260),
                              }
                            : undefined
                        }
                      >
                        <NewsCard
                          key={displayedCard.id}
                          card={displayedCard}
                          index={displayedIndex}
                          total={totalCards}
                          direction={navDirection}
                        />
                      </div>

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
                  )}
                </div>
              </div>
            )}
          </div>

          {totalCards > 0 && (
            <CompletionScreen
              isOpen={isCompleted}
              immediate={returnedCompleted}
              nextEditionAt={edition.next_edition_at}
              totalCards={totalCards}
              alreadyCompletedToday={returnedCompleted}
              isFilteredCategory={selectedCategory !== 'Wszystkie'}
              onReviewAgain={handleReviewAgain}
            />
          )}
        </div>
      </main>

      {!isCompleted && totalCards > 0 && (
        <BottomNav
          currentIndex={currentIndex}
          totalCards={totalCards}
          canPrev={currentIndex > 0}
          isLastCard={isLastCard}
          onPrev={goPrev}
          onNext={goNext}
          onOpenIndex={() => setIsIndexOpen(true)}
        />
      )}

      {totalCards > 0 && (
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
