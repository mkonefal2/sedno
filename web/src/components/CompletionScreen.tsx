import { Check, RotateCcw } from 'lucide-react';
import { useCountdown } from '../hooks/useCountdown';

interface CompletionScreenProps {
  nextEditionAt: string;
  onReviewAgain: () => void;
}

export function CompletionScreen({
  nextEditionAt,
  onReviewAgain,
}: CompletionScreenProps) {
  const { hours, minutes, seconds } = useCountdown(nextEditionAt);

  return (
    <section
      className="animate-card-fade rounded-xl bg-paper-card dark:bg-night-card border border-paper-border dark:border-night-border shadow-[0_1px_2px_rgba(28,27,25,0.03)] dark:shadow-none px-7 py-10 sm:px-10 sm:py-12 lg:px-12 lg:py-14 text-center"
      aria-label="Koniec dzisiejszego wydania"
    >
      <div className="mx-auto mb-6 w-11 h-11 rounded-full bg-paper-accent/10 dark:bg-night-accent/15 text-paper-accent dark:text-night-accent flex items-center justify-center">
        <Check className="w-5 h-5" strokeWidth={2.2} aria-hidden="true" />
      </div>

      <h1 className="font-serif text-[26px] sm:text-[30px] lg:text-[32px] leading-[1.2] font-medium tracking-[-0.015em] text-paper-ink dark:text-night-ink">
        To wszystko na dziś. Jesteś na bieżąco.
      </h1>

      <div className="mt-8 pt-6 border-t border-paper-border/80 dark:border-night-border">
        <p className="text-xs text-paper-muted dark:text-night-muted">
          Następne wydanie o 07:00
        </p>
        <p
          className="mt-2 font-mono text-[30px] sm:text-[34px] leading-none tabular-nums tracking-tight text-paper-ink dark:text-night-ink"
          aria-live="off"
        >
          {hours}:{minutes}:{seconds}
        </p>
      </div>

      <div className="mt-8">
        <button
          type="button"
          onClick={onReviewAgain}
          className="inline-flex items-center justify-center gap-2 rounded-xl border border-paper-border dark:border-night-border bg-paper-bg/70 hover:bg-paper-bg dark:bg-night-bg dark:hover:bg-night-border/60 px-6 min-h-[46px] text-sm font-medium text-paper-ink dark:text-night-ink transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
        >
          <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Przejrzyj ponownie</span>
        </button>
      </div>
    </section>
  );
}
