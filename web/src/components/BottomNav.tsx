import { ArrowRight, ChevronLeft, ChevronRight, List } from 'lucide-react';

interface BottomNavProps {
  currentIndex: number;
  totalCards: number;
  canPrev: boolean;
  isLastCard: boolean;
  onPrev: () => void;
  onNext: () => void;
  onOpenIndex: () => void;
}

export function BottomNav({
  currentIndex,
  totalCards,
  canPrev,
  isLastCard,
  onPrev,
  onNext,
  onOpenIndex,
}: BottomNavProps) {
  const stepLabel = String(Math.min(currentIndex + 1, totalCards)).padStart(2, '0');
  const totalLabel = String(totalCards).padStart(2, '0');

  return (
    <nav
      aria-label="Nawigacja między depeszami"
      className="lg:hidden sticky bottom-0 z-20 w-full bg-paper-bg/92 dark:bg-night-bg/92 backdrop-blur-md border-t border-[#DDD8CE]/90 dark:border-[#2A2926] safe-bottom"
    >
      <div className="max-w-[560px] mx-auto px-4 pt-2.5 grid grid-cols-[1fr_auto_1fr] items-center gap-2">
        <button
          type="button"
          onClick={onPrev}
          disabled={!canPrev}
          aria-label="Poprzednia depesza"
          className="justify-self-start min-h-[44px] px-2.5 -ml-2 inline-flex items-center gap-1 rounded-full font-mono text-[11.5px] uppercase tracking-[0.1em] text-paper-muted hover:text-paper-ink dark:text-night-muted dark:hover:text-night-ink active:bg-black/[0.05] dark:active:bg-white/[0.06] disabled:opacity-25 disabled:cursor-not-allowed transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
        >
          <ChevronLeft className="w-4 h-4 shrink-0" strokeWidth={1.85} aria-hidden="true" />
          <span>Wstecz</span>
        </button>

        <button
          type="button"
          onClick={onOpenIndex}
          aria-label="Otwórz spis wydania"
          className="min-h-[40px] px-3.5 inline-flex items-center gap-2 rounded-full bg-black/[0.045] dark:bg-white/[0.07] text-paper-ink dark:text-night-ink active:scale-[0.97] transition-all focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
        >
          <List className="w-3.5 h-3.5 shrink-0 text-paper-muted dark:text-night-muted" strokeWidth={1.8} aria-hidden="true" />
          <span className="font-mono text-[11.5px] tabular-nums tracking-[0.08em] font-medium">
            {stepLabel} / {totalLabel}
          </span>
        </button>

        {isLastCard ? (
          <button
            type="button"
            onClick={onNext}
            aria-label="Zakończ czytanie wydania"
            className="justify-self-end min-h-[42px] px-4 inline-flex items-center gap-1.5 rounded-full bg-paper-accent dark:bg-night-accent text-[#F7F5F0] dark:text-[#141413] font-mono text-[11.5px] uppercase tracking-[0.1em] font-semibold active:scale-[0.97] transition-all focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent focus-visible:ring-offset-2 focus-visible:ring-offset-paper-bg dark:focus-visible:ring-offset-night-bg"
          >
            <span>Zakończ</span>
            <ArrowRight className="w-3.5 h-3.5 shrink-0" strokeWidth={2.2} aria-hidden="true" />
          </button>
        ) : (
          <button
            type="button"
            onClick={onNext}
            aria-label="Następna depesza"
            className="justify-self-end min-h-[44px] px-3 -mr-2 inline-flex items-center gap-1 rounded-full font-mono text-[11.5px] uppercase tracking-[0.1em] font-semibold text-paper-accent dark:text-night-accent active:bg-paper-accent/10 dark:active:bg-night-accent/15 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
          >
            <span>Dalej</span>
            <ChevronRight className="w-4 h-4 shrink-0" strokeWidth={2.1} aria-hidden="true" />
          </button>
        )}
      </div>
    </nav>
  );
}
