import { Info, List, Moon, Sun } from 'lucide-react';
import { FontSize } from '../hooks/useFontSize';
import { Theme } from '../hooks/useTheme';
import { formatEditionDate, formatEditionTime } from '../utils/formatDate';

interface HeaderProps {
  editionDate: string;
  generatedAt: string;
  currentIndex: number;
  totalCards: number;
  isCompleted: boolean;
  theme: Theme;
  fontSize: FontSize;
  onToggleTheme: () => void;
  onToggleFontSize: () => void;
  onOpenAbout: () => void;
  onOpenIndex?: () => void;
  onBrandClick: () => void;
}

export function Header({
  editionDate,
  generatedAt,
  currentIndex,
  totalCards,
  isCompleted,
  theme,
  fontSize,
  onToggleTheme,
  onToggleFontSize,
  onOpenAbout,
  onOpenIndex,
  onBrandClick,
}: HeaderProps) {
  const displayStep =
    totalCards === 0 ? 0 : isCompleted ? totalCards : Math.min(currentIndex + 1, totalCards);
  const progressPct = totalCards === 0 ? 0 : (displayStep / totalCards) * 100;
  const generatedTime = formatEditionTime(generatedAt);
  const showCardControls = totalCards > 0;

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
              dateTime={generatedAt || editionDate}
              className="font-mono text-[11px] sm:text-xs uppercase tracking-[0.12em] text-paper-muted dark:text-night-muted truncate"
            >
              {formatEditionDate(editionDate)}
              {generatedTime && (
                <>
                  <span className="hidden sm:inline"> · stan na {generatedTime}</span>
                  <span className="sm:hidden"> · {generatedTime}</span>
                </>
              )}
            </time>
          </div>

          <div className="flex items-center gap-2 sm:gap-4 shrink-0">
            {showCardControls && (
              <span className="hidden sm:inline font-mono text-[11px] sm:text-xs uppercase tracking-[0.12em] tabular-nums text-paper-muted dark:text-night-muted">
                {String(displayStep).padStart(2, '0')} / {String(totalCards).padStart(2, '0')}
              </span>
            )}

            {showCardControls && onOpenIndex && (
              <button
                type="button"
                onClick={onOpenIndex}
                className="hidden sm:inline-flex lg:hidden items-center gap-1.5 px-2 py-1 font-mono text-[11px] uppercase tracking-[0.1em] text-paper-muted hover:text-paper-ink dark:text-night-muted dark:hover:text-night-ink transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
                aria-label="Otwórz spis wydania"
              >
                <List className="w-[15px] h-[15px]" strokeWidth={1.75} aria-hidden="true" />
                <span>Spis</span>
              </button>
            )}

            <button
              type="button"
              onClick={onToggleFontSize}
              aria-pressed={fontSize === 'large'}
              aria-label={fontSize === 'large' ? 'Zmniejsz rozmiar tekstu' : 'Powiększ rozmiar tekstu'}
              title={fontSize === 'large' ? 'Standardowy rozmiar tekstu' : 'Większy rozmiar tekstu'}
              className={[
                'px-1.5 py-1 font-mono text-[12px] font-semibold leading-none transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent',
                fontSize === 'large'
                  ? 'text-paper-accent dark:text-night-accent'
                  : 'text-paper-muted hover:text-paper-ink dark:text-night-muted dark:hover:text-night-ink',
              ].join(' ')}
            >
              {fontSize === 'large' ? 'A' : 'A+'}
            </button>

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
        {showCardControls ? (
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

        {showCardControls && (
          <div className="sm:hidden pt-1.5 pb-1 flex items-center justify-between gap-3">
            {onOpenIndex ? (
              <button
                type="button"
                onClick={onOpenIndex}
                className="inline-flex items-center gap-1.5 font-mono text-[11px] uppercase tracking-[0.12em] text-paper-muted hover:text-paper-accent dark:text-night-muted dark:hover:text-night-accent transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
                aria-label="Otwórz spis wydania"
              >
                <List className="w-3.5 h-3.5" strokeWidth={1.75} aria-hidden="true" />
                <span>Spis</span>
              </button>
            ) : (
              <span />
            )}
            <span className="font-mono text-[11px] uppercase tracking-[0.12em] tabular-nums text-paper-muted dark:text-night-muted">
              {String(displayStep).padStart(2, '0')} / {String(totalCards).padStart(2, '0')}
            </span>
          </div>
        )}
      </div>
    </header>
  );
}
