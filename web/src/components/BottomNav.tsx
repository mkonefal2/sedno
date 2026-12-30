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
      aria-label="Nawigacja między depeszami"
      className="lg:hidden sticky bottom-0 z-20 w-full bg-paper-bg/95 dark:bg-night-bg/95 backdrop-blur-sm border-t border-[#DDD8CE] dark:border-[#2A2926] safe-bottom"
    >
      <div className="max-w-[560px] mx-auto px-5 pt-2 flex items-center divide-x divide-[#DDD8CE] dark:divide-[#2A2926]">
        <button
          type="button"
          onClick={onPrev}
          disabled={!canPrev}
          aria-label="Poprzednia depesza"
          className="flex-1 min-h-[46px] font-mono text-xs uppercase tracking-[0.12em] text-paper-muted hover:text-paper-ink dark:text-night-muted dark:hover:text-night-ink disabled:opacity-30 disabled:cursor-not-allowed transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-paper-accent"
        >
          ← Poprzednia
        </button>

        <button
          type="button"
          onClick={onNext}
          aria-label={isLastCard ? 'Zakończ czytanie wydania' : 'Następna depesza'}
          className="flex-1 min-h-[46px] font-mono text-xs uppercase tracking-[0.12em] font-semibold text-paper-accent dark:text-night-accent hover:opacity-75 transition-opacity focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-paper-accent"
        >
          {isLastCard ? 'Zakończ →' : 'Następna →'}
        </button>
      </div>
    </nav>
  );
}
