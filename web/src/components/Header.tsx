import { Info, Moon, Sun } from 'lucide-react';
import { Theme } from '../hooks/useTheme';
import { formatEditionDate } from '../utils/formatDate';

interface HeaderProps {
  editionDate: string;
  currentIndex: number;
  totalCards: number;
  isCompleted: boolean;
  theme: Theme;
  onToggleTheme: () => void;
  onOpenAbout: () => void;
  onBrandClick: () => void;
}

export function Header({
  editionDate,
  currentIndex,
  totalCards,
  isCompleted,
  theme,
  onToggleTheme,
  onOpenAbout,
  onBrandClick,
}: HeaderProps) {
  const displayStep =
    totalCards === 0 ? 0 : isCompleted ? totalCards : Math.min(currentIndex + 1, totalCards);
  const progressPct = totalCards === 0 ? 0 : (displayStep / totalCards) * 100;

  return (
    <header className="sticky top-0 z-30 w-full bg-paper-bg/95 dark:bg-night-bg/95 backdrop-blur-sm border-b border-paper-border/75 dark:border-night-border safe-top">
      <div className="max-w-[1480px] mx-auto px-5 sm:px-6 lg:px-8">
        <div className="h-14 lg:h-16 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3.5 sm:gap-5 min-w-0">
            <button
              type="button"
              onClick={onBrandClick}
              className="shrink-0 font-mono uppercase font-semibold tracking-[0.35em] mr-[-0.35em] text-lg sm:text-xl leading-none text-paper-ink dark:text-night-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent rounded-sm"
              title="Wróć do pierwszej karty"
            >
              SEDNO
            </button>
            <time
              dateTime={editionDate}
              className="text-xs sm:text-[13px] text-paper-muted dark:text-night-muted truncate"
            >
              {formatEditionDate(editionDate)}
            </time>
          </div>

          <div className="flex items-center gap-2 sm:gap-3 shrink-0">
            {totalCards > 0 && (
              <span className="hidden sm:inline font-mono text-xs tabular-nums text-paper-muted dark:text-night-muted mr-1">
                {displayStep} / {totalCards}
              </span>
            )}

            <button
              type="button"
              onClick={onToggleTheme}
              className="w-8 h-8 inline-flex items-center justify-center rounded-full border border-paper-border dark:border-night-border bg-paper-card dark:bg-night-card text-paper-muted dark:text-night-muted hover:text-paper-ink dark:hover:text-night-ink transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
              aria-label={theme === 'light' ? 'Włącz tryb ciemny' : 'Włącz tryb jasny'}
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

        {totalCards > 0 && (
          <div className="flex items-center gap-3 pb-2.5">
            <div
              className="flex-1 h-[2px] rounded-full bg-paper-border/80 dark:bg-night-border overflow-hidden"
              role="progressbar"
              aria-valuenow={displayStep}
              aria-valuemin={0}
              aria-valuemax={totalCards}
              aria-label={`Karta ${displayStep} z ${totalCards}`}
            >
              <div
                className="h-full bg-paper-accent dark:bg-night-accent transition-[width] duration-200 ease-out"
                style={{ width: `${progressPct}%` }}
              />
            </div>
            <span className="sm:hidden shrink-0 font-mono text-[11px] tabular-nums text-paper-muted dark:text-night-muted">
              {displayStep} / {totalCards}
            </span>
          </div>
        )}
      </div>
    </header>
  );
}
