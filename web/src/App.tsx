import { useCallback, useEffect, useMemo, useState } from 'react';
import { AboutModal } from './components/AboutModal';
import { CompletionScreen } from './components/CompletionScreen';
import { Header } from './components/Header';
import { NewsCard } from './components/NewsCard';
import { useTheme } from './hooks/useTheme';
import { Category, Edition } from './types';

const CATEGORY_ORDER: Category[] = ['Polska', 'Świat', 'Gospodarka', 'Tech'];

type SelectedCategory = 'Wszystkie' | Category;

export function App() {
  const { theme, toggleTheme } = useTheme();

  const [edition, setEdition] = useState<Edition | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedCategory, setSelectedCategory] =
    useState<SelectedCategory>('Wszystkie');
  const [scrollProgress, setScrollProgress] = useState(0);
  const [isAboutOpen, setIsAboutOpen] = useState(false);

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
  }, [edition, selectedCategory, visibleCards.length]);

  const scrollToTop = useCallback(() => {
    const prefersReducedMotion = window.matchMedia(
      '(prefers-reduced-motion: reduce)'
    ).matches;
    window.scrollTo({
      top: 0,
      behavior: prefersReducedMotion ? 'auto' : 'smooth',
    });
  }, []);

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

  const tabs: SelectedCategory[] = ['Wszystkie', ...availableCategories];

  return (
    <div className="min-h-[100dvh] flex flex-col bg-paper-bg dark:bg-night-bg">
      <Header
        editionDate={edition.edition_date}
        scrollProgress={scrollProgress}
        factCount={visibleCards.length}
        theme={theme}
        onToggleTheme={toggleTheme}
        onOpenAbout={() => setIsAboutOpen(true)}
        onBrandClick={scrollToTop}
      />

      <main className="flex-1 w-full max-w-[560px] mx-auto px-5 pt-5 pb-12 safe-bottom">
        <h1 className="sr-only">Sedno — 10 faktów rano. Bez scrollowania.</h1>

        {availableCategories.length > 1 && (
          <nav
            aria-label="Filtr kategorii"
            className="mb-4 flex items-center gap-5 overflow-x-auto border-b border-paper-border/75 dark:border-night-border"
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
                  onClick={() => setSelectedCategory(category)}
                  aria-current={isActive ? 'true' : undefined}
                  className={[
                    'shrink-0 pb-2.5 -mb-px text-[13px] transition-colors border-b-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent rounded-t-sm',
                    isActive
                      ? 'border-paper-accent dark:border-night-accent font-medium text-paper-ink dark:text-night-ink'
                      : 'border-transparent text-paper-muted hover:text-paper-ink dark:text-night-muted dark:hover:text-night-ink',
                  ].join(' ')}
                >
                  <span>{category}</span>{' '}
                  <span className="text-[11px] tabular-nums opacity-70">
                    {count}
                  </span>
                </button>
              );
            })}
          </nav>
        )}

        {visibleCards.length === 0 ? (
          <div className="rounded-xl bg-paper-card dark:bg-night-card border border-paper-border dark:border-night-border p-8 text-center">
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
          <section
            aria-label="Dzisiejsze fakty"
            className="rounded-xl bg-paper-card dark:bg-night-card border border-paper-border dark:border-night-border shadow-[0_1px_2px_rgba(28,27,25,0.03)] dark:shadow-none divide-y divide-paper-border/80 dark:divide-night-border animate-card-fade"
          >
            {visibleCards.map((card, index) => (
              <NewsCard key={card.id} card={card} index={index} />
            ))}
          </section>
        )}

        <CompletionScreen
          nextEditionAt={edition.next_edition_at}
          onReviewAgain={scrollToTop}
        />
      </main>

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
