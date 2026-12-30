import { TouchEvent, useCallback, useEffect, useRef, useState } from 'react';
import { AboutModal } from './components/AboutModal';
import { BottomNav } from './components/BottomNav';
import { CompletionScreen } from './components/CompletionScreen';
import { Header } from './components/Header';
import { NewsCard } from './components/NewsCard';
import { useTheme } from './hooks/useTheme';
import { Edition } from './types';

const SWIPE_THRESHOLD_PX = 48;
const SWIPE_AXIS_RATIO = 1.4;

export function App() {
  const { theme, toggleTheme } = useTheme();

  const [edition, setEdition] = useState<Edition | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [currentIndex, setCurrentIndex] = useState(0);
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
      setCurrentIndex(0);
    } catch {
      setError('Nie udało się wczytać dzisiejszego wydania.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void fetchEdition();
  }, [fetchEdition]);

  const totalCards = edition?.cards.length ?? 0;
  const isCompleted = totalCards > 0 && currentIndex >= totalCards;
  const currentCard =
    edition && !isCompleted && currentIndex >= 0 && currentIndex < totalCards
      ? edition.cards[currentIndex]
      : null;

  const scrollTopInstant = useCallback(() => {
    window.scrollTo({ top: 0 });
  }, []);

  const goNext = useCallback(() => {
    if (totalCards === 0) return;
    setCurrentIndex((prev) => {
      if (prev >= totalCards) return prev;
      return prev + 1;
    });
    scrollTopInstant();
  }, [totalCards, scrollTopInstant]);

  const goPrev = useCallback(() => {
    setCurrentIndex((prev) => {
      if (prev <= 0 || prev >= totalCards) return prev;
      return prev - 1;
    });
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

      if (event.key === 'ArrowRight') {
        event.preventDefault();
        goNext();
      } else if (event.key === 'ArrowLeft') {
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

      if (Math.abs(dx) >= SWIPE_THRESHOLD_PX && Math.abs(dx) > Math.abs(dy) * SWIPE_AXIS_RATIO) {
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
          <p className="font-serif text-3xl font-medium text-paper-ink dark:text-night-ink">
            Sedno
            <span className="text-paper-accent dark:text-night-accent">.</span>
          </p>
          <p className="mt-2 text-xs text-paper-muted dark:text-night-muted">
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
      />

      <main
        className="flex-1 w-full max-w-[560px] mx-auto px-5 py-6 sm:py-10 flex flex-col justify-center"
        onTouchStart={handleTouchStart}
        onTouchMove={handleTouchMove}
        onTouchEnd={handleTouchEnd}
      >
        {totalCards === 0 ? (
          <div className="rounded-xl bg-paper-card dark:bg-night-card border border-paper-border dark:border-night-border p-8 text-center">
            <p className="font-serif text-2xl font-medium text-paper-ink dark:text-night-ink">
              Dzisiejsze wydanie nie zawiera jeszcze żadnych kart.
            </p>
            <button
              type="button"
              onClick={() => void fetchEdition()}
              className="mt-6 rounded-xl border border-paper-border dark:border-night-border px-5 min-h-[44px] text-sm font-medium text-paper-ink dark:text-night-ink hover:bg-paper-bg dark:hover:bg-night-bg transition-colors"
            >
              Odśwież wydanie
            </button>
          </div>
        ) : isCompleted ? (
          <CompletionScreen
            nextEditionAt={edition.next_edition_at}
            onReviewAgain={handleReviewAgain}
          />
        ) : (
          currentCard && <NewsCard key={currentCard.id} card={currentCard} />
        )}
      </main>

      {!isCompleted && totalCards > 0 && (
        <BottomNav
          canPrev={currentIndex > 0}
          isLastCard={currentIndex === totalCards - 1}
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
