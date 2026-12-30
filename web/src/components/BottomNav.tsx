import { Check, ChevronLeft, ChevronRight } from 'lucide-react';

interface BottomNavProps {
  canPrev: boolean;
  isLastCard: boolean;
  onPrev: () => void;
  onNext: () => void;
}

export function BottomNav({
  canPrev,
  isLastCard,
  onPrev,
  onNext,
}: BottomNavProps) {
  return (
    <nav
      aria-label="Nawigacja między kartami"
      className="lg:hidden sticky bottom-0 z-20 w-full bg-paper-bg/95 dark:bg-night-bg/95 backdrop-blur-sm border-t border-paper-border/75 dark:border-night-border safe-bottom"
    >
      <div className="max-w-[560px] mx-auto px-5 pt-3 flex items-center justify-between gap-3">
        <button
          type="button"
          onClick={onPrev}
          disabled={!canPrev}
          aria-label="Poprzednia karta"
          className="flex-1 min-h-[48px] inline-flex items-center justify-center gap-2 rounded-xl border border-paper-border dark:border-night-border bg-paper-card dark:bg-night-card text-sm font-medium text-paper-ink dark:text-night-ink hover:border-paper-muted/50 dark:hover:border-night-muted/50 disabled:opacity-35 disabled:cursor-not-allowed transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
        >
          <ChevronLeft className="w-4 h-4" aria-hidden="true" />
          <span>Poprzednia</span>
        </button>

        <button
          type="button"
          onClick={onNext}
          aria-label={isLastCard ? 'Zakończ czytanie wydania' : 'Następna karta'}
          className="flex-1 min-h-[48px] inline-flex items-center justify-center gap-2 rounded-xl bg-paper-accent hover:bg-paper-accent-hover dark:bg-[#2F5D50] dark:hover:bg-[#386E5F] text-[#F7F5F0] text-sm font-medium transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent focus-visible:ring-offset-2 focus-visible:ring-offset-paper-bg dark:focus-visible:ring-offset-night-bg"
        >
          <span>{isLastCard ? 'Zakończ' : 'Następna'}</span>
          {isLastCard ? (
            <Check className="w-4 h-4" aria-hidden="true" />
          ) : (
            <ChevronRight className="w-4 h-4" aria-hidden="true" />
          )}
        </button>
      </div>
    </nav>
  );
}
