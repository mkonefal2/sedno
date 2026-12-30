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
    <header className="sticky top-0 lg:static z-30 w-full bg-paper-bg/95 dark:bg-night-bg/95 lg:bg-paper-bg lg:dark:bg-night-bg backdrop-blur-sm lg:backdrop-blur-none safe-top">
      <div className="max-w-[1480px] mx-auto px-5 sm:px-6 lg:px-8">
        <div className="h-14 lg:h-[72px] flex items-center justify-between gap-4">
          <div className="flex items-center gap-3.5 sm:gap-5 min-w-0">
            <button
              type="button"
              onClick={onBrandClick}
              className="shrink-0 font-mono uppercase font-semibold tracking-[0.35em] mr-[-0.35em] text-lg sm:text-xl leading-none text-paper-ink dark:text-night-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
              title="Wróć do pierwszej depeszy"
            >
              SEDNO
            </button>
            <time
              dateTime={editionDate}
              className="font-mono text-[11px] sm:text-xs uppercase tracking-[0.12em] text-paper-muted dark:text-night-muted truncate"
            >
              {formatEditionDate(editionDate)}
            </time>
          </div>

          <div className="flex items-center gap-2 sm:gap-4 shrink-0">
            {totalCards > 0 && (
              <span className="hidden sm:inline font-mono text-[11px] sm:text-xs uppercase tracking-[0.12em] tabular-nums text-paper-muted dark:text-night-muted">
                {String(displayStep).padStart(2, '0')} / {String(totalCards).padStart(2, '0')}
              </span>
            )}

            <button
              type="button"
              onClick={onToggleTheme}
              className="p-1.5 text-paper-muted hover:text-paper-ink dark:text-night-muted dark:hover:text-night-ink transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
              aria-label={theme === 'light' ? 'Włącz tryb ciemny' : 'Włącz tryb jasny'}
              title={theme === 'light' ? 'Tryb ciemny' : 'Tryb jasny'}
            >
              {theme === 'light' ? (
                <Moon className="w-[17px] h-[17px]" strokeWidth={1.75} aria-hidden="true" />
              ) : (
                <Sun className="w-[17px] h-[17px]" strokeWidth={1.75} aria-hidden="true" />
              )}
            </button>

            <button
              type="button"
              onClick={onOpenAbout}
              className="p-1.5 text-paper-muted hover:text-paper-ink dark:text-night-muted dark:hover:text-night-ink transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
              aria-label="O aplikacji"
              title="O aplikacji"
            >
              <Info className="w-[17px] h-[17px]" strokeWidth={1.75} aria-hidden="true" />
            </button>
          </div>
        </div>

        {/* Podwójna linia gazetowa z wkomponowanym paskiem postępu (2px, #2F5D50) */}
        {totalCards > 0 ? (
          <div
            className="border-t border-b border-[#1C1B19] dark:border-[#EAE6DF]/80 h-[4px] flex items-stretch"
            role="progressbar"
            aria-valuenow={displayStep}
            aria-valuemin={0}
            aria-valuemax={totalCards}
            aria-label={`Depesza ${displayStep} z ${totalCards}`}
          >
            <div
              className="h-full bg-paper-accent dark:bg-night-accent transition-[width] duration-200 ease-out"
              style={{ width: `${progressPct}%` }}
            />
          </div>
        ) : (
          <div
            className="border-t border-b border-[#1C1B19] dark:border-[#EAE6DF]/80 h-[4px]"
            aria-hidden="true"
          />
        )}

        {totalCards > 0 && (
          <div className="sm:hidden pt-1.5 pb-1 flex justify-end">
            <span className="font-mono text-[11px] uppercase tracking-[0.12em] tabular-nums text-paper-muted dark:text-night-muted">
              {String(displayStep).padStart(2, '0')} / {String(totalCards).padStart(2, '0')}
            </span>
          </div>
        )}
      </div>
    </header>
  );
}
