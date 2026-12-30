import { Info, Moon, SlidersHorizontal, Sun } from 'lucide-react';
import { Theme } from '../hooks/useTheme';
import { formatEditionDate } from '../utils/formatDate';

interface HeaderProps {
  editionDate: string;
  scrollProgress: number;
  theme: Theme;
  onToggleTheme: () => void;
  onOpenCustomize: () => void;
  onOpenAbout: () => void;
  onBrandClick: () => void;
}

export function Header({
  editionDate,
  scrollProgress,
  theme,
  onToggleTheme,
  onOpenCustomize,
  onOpenAbout,
  onBrandClick,
}: HeaderProps) {
  const clampedProgress = Math.max(0, Math.min(100, scrollProgress));

  return (
    <header className="sticky top-0 z-30 w-full backdrop-blur-md bg-paper-bg/92 dark:bg-night-bg/92 border-b border-paper-border/75 dark:border-night-border">
      <div className="max-w-[680px] mx-auto px-4 sm:px-6 h-14 flex items-center justify-between gap-3">
        <button
          type="button"
          onClick={onBrandClick}
          className="flex items-baseline gap-2.5 text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent rounded-md"
          title="Przewiń na górę"
        >
          <span className="font-serif text-[25px] leading-none font-medium tracking-tight text-paper-ink dark:text-night-ink">
            Sedno
            <span className="text-paper-accent dark:text-night-accent">.</span>
          </span>
          <span className="hidden sm:inline text-[11px] font-medium tracking-wide text-paper-muted dark:text-night-muted">
            {formatEditionDate(editionDate)}
          </span>
        </button>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onOpenCustomize}
            className="h-8 inline-flex items-center gap-1.5 rounded-full border border-paper-border dark:border-night-border bg-paper-card dark:bg-night-card px-2.5 sm:px-3 text-xs font-medium text-paper-muted dark:text-night-muted hover:text-paper-ink dark:hover:text-night-ink transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
            aria-label="Dostosuj kategorie i kolejność"
            title="Dostosuj kategorie"
          >
            <SlidersHorizontal className="w-3.5 h-3.5" aria-hidden="true" />
            <span className="hidden sm:inline">Dostosuj</span>
          </button>

          <button
            type="button"
            onClick={onToggleTheme}
            className="w-8 h-8 inline-flex items-center justify-center rounded-full border border-paper-border dark:border-night-border bg-paper-card dark:bg-night-card text-paper-muted dark:text-night-muted hover:text-paper-ink dark:hover:text-night-ink transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
            aria-label={
              theme === 'light' ? 'Włącz tryb ciemny' : 'Włącz tryb jasny'
            }
            title={theme === 'light' ? 'Tryb ciemny' : 'Tryb jasny'}
          >
            {theme === 'light' ? (
              <Moon className="w-3.5 h-3.5" aria-hidden="true" />
            ) : (
              <Sun className="w-3.5 h-3.5" aria-hidden="true" />
            )}
          </button>

          <button
            type="button"
            onClick={onOpenAbout}
            className="w-8 h-8 inline-flex items-center justify-center rounded-full border border-paper-border dark:border-night-border bg-paper-card dark:bg-night-card text-paper-muted dark:text-night-muted hover:text-paper-ink dark:hover:text-night-ink transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
            aria-label="O aplikacji"
            title="O aplikacji"
          >
            <Info className="w-3.5 h-3.5" aria-hidden="true" />
          </button>
        </div>
      </div>

      {/* Subtle scroll progress bar toward the Finish Line */}
      <div
        className="h-[2px] w-full bg-paper-border/50 dark:bg-night-border/60 overflow-hidden"
        role="progressbar"
        aria-valuenow={Math.round(clampedProgress)}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label="Postęp czytania briefu"
      >
        <div
          className="h-full bg-paper-accent dark:bg-night-accent transition-[width] duration-150 ease-out"
          style={{ width: `${clampedProgress}%` }}
        />
      </div>
    </header>
  );
}
