import { ArrowUp, Check } from 'lucide-react';
import { useCountdown } from '../hooks/useCountdown';

interface CompletionScreenProps {
  nextEditionAt: string;
  onScrollToTop: () => void;
}

export function CompletionScreen({
  nextEditionAt,
  onScrollToTop,
}: CompletionScreenProps) {
  const { hours, minutes, seconds } = useCountdown(nextEditionAt);

  return (
    <section
      className="mt-10 pt-2 pb-12"
      aria-label="Linia mety — koniec dzisiejszego wydania"
    >
      <div className="flex items-center gap-4 mb-6">
        <div className="h-px flex-1 bg-paper-border dark:bg-night-border" />
        <span className="text-[10px] uppercase tracking-[0.14em] font-semibold text-paper-muted dark:text-night-muted">
          Koniec dzisiejszego wydania
        </span>
        <div className="h-px flex-1 bg-paper-border dark:bg-night-border" />
      </div>

      <div className="rounded-2xl bg-paper-card dark:bg-night-card border border-paper-border dark:border-night-border p-8 sm:p-10 text-center">
        <div className="mx-auto mb-5 w-11 h-11 rounded-full bg-paper-accent/10 dark:bg-night-accent/15 text-paper-accent dark:text-night-accent flex items-center justify-center">
          <Check className="w-5 h-5" strokeWidth={2.2} aria-hidden="true" />
        </div>

        <h2 className="font-serif text-[26px] sm:text-[30px] leading-[1.2] font-medium text-paper-ink dark:text-night-ink">
          To wszystko na dziś. Jesteś na bieżąco.
        </h2>

        <div className="mt-7 pt-6 border-t border-paper-border/80 dark:border-night-border">
          <p className="text-[11px] uppercase tracking-[0.1em] font-medium text-paper-muted dark:text-night-muted">
            Następne wydanie o 07:00
          </p>
          <p
            className="mt-2 font-serif text-3xl sm:text-[34px] tabular-nums tracking-tight text-paper-ink dark:text-night-ink"
            aria-live="off"
          >
            {hours}:{minutes}:{seconds}
          </p>
        </div>

        <div className="mt-7">
          <button
            type="button"
            onClick={onScrollToTop}
            className="inline-flex items-center justify-center gap-2 rounded-full border border-paper-border dark:border-night-border bg-paper-bg/70 hover:bg-paper-bg dark:bg-night-bg dark:hover:bg-night-border/60 px-6 py-2.5 text-sm font-medium text-paper-ink dark:text-night-ink transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
          >
            <ArrowUp className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Wróć na górę</span>
          </button>
        </div>
      </div>
    </section>
  );
}
