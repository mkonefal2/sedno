import { Info, Moon, Sun } from 'lucide-react';
import { Theme } from '../hooks/useTheme';
import { formatEditionDate } from '../utils/formatDate';

interface HeaderProps {
  editionDate: string;
  scrollProgress: number;
  factCount: number;
  theme: Theme;
  onToggleTheme: () => void;
  onOpenAbout: () => void;
  onBrandClick: () => void;
}

function pluralizeFacts(count: number): string {
  if (count === 1) return '1 fakt';
  const mod10 = count % 10;
  const mod100 = count % 100;
  if (mod10 >= 2 && mod10 <= 4 && !(mod100 >= 12 && mod100 <= 14)) {
    return `${count} fakty`;
  }
  return `${count} faktów`;
}

export function Header({
  editionDate,
  scrollProgress,
  factCount,
  theme,
  onToggleTheme,
  onOpenAbout,
  onBrandClick,
}: HeaderProps) {
  const clampedProgress = Math.max(0, Math.min(100, scrollProgress));

  return (
    <header className="sticky top-0 z-30 w-full bg-paper-bg/95 dark:bg-night-bg/95 backdrop-blur-sm border-b border-paper-border/75 dark:border-night-border safe-top">
      <div className="max-w-[560px] mx-auto px-5">
        <div className="h-14 flex items-center justify-between gap-3">
          <div className="flex items-baseline gap-3 min-w-0">
            <button
              type="button"
              onClick={onBrandClick}
              className="font-serif text-[23px] leading-none font-medium tracking-tight text-paper-ink dark:text-night-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent rounded-sm"
              title="Przewiń na górę"
            >
              Sedno
              <span className="text-paper-accent dark:text-night-accent">.</span>
            </button>
            <time
              dateTime={editionDate}
              className="text-xs text-paper-muted dark:text-night-muted truncate"
            >
              {formatEditionDate(editionDate)}
            </time>
          </div>

          <div className="flex items-center gap-2 shrink-0">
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

        {factCount > 0 && (
          <div className="flex items-center gap-3 pb-2.5">
            <div
              className="flex-1 h-[2px] rounded-full bg-paper-border/80 dark:bg-night-border overflow-hidden"
              role="progressbar"
              aria-valuenow={Math.round(clampedProgress)}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label="Postęp czytania wydania"
            >
              <div
                className="h-full bg-paper-accent dark:bg-night-accent transition-[width] duration-150 ease-out"
                style={{ width: `${clampedProgress}%` }}
              />
            </div>
            <span className="shrink-0 text-[11px] font-medium tabular-nums text-paper-muted dark:text-night-muted">
              {pluralizeFacts(factCount)}
            </span>
          </div>
        )}
      </div>
    </header>
  );
}
