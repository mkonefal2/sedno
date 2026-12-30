import { Check } from 'lucide-react';
import { useCountdown } from '../hooks/useCountdown';
import { formatEditionTime } from '../utils/formatDate';

interface CompletionScreenProps {
  nextEditionAt: string;
  alreadyCompletedToday?: boolean;
  isFilteredCategory?: boolean;
  onReviewAgain: () => void;
}

export function CompletionScreen({
  nextEditionAt,
  alreadyCompletedToday = false,
  isFilteredCategory = false,
  onReviewAgain,
}: CompletionScreenProps) {
  const { hours, minutes, seconds } = useCountdown(nextEditionAt);
  const nextTime = formatEditionTime(nextEditionAt) || '07:00';

  return (
    <section
      className="animate-card-fade py-12 lg:py-16 text-center"
      aria-label="Koniec dzisiejszego wydania"
    >
      <div className="mx-auto mb-6 text-paper-accent dark:text-night-accent inline-flex items-center justify-center">
        <Check className="w-6 h-6" strokeWidth={1.8} aria-hidden="true" />
      </div>

      <h1 className="font-serif text-3xl lg:text-[36px] leading-[1.15] tracking-[-0.02em] font-medium text-paper-ink dark:text-night-ink">
        To wszystko na dziś. Jesteś na bieżąco.
      </h1>

      {alreadyCompletedToday && !isFilteredCategory && (
        <p className="mt-4 text-[15px] leading-[1.6] text-paper-muted dark:text-night-muted">
          Dzisiejsze wydanie masz już za sobą.
        </p>
      )}

      <div className="mt-10 pt-8 border-t border-[#DDD8CE] dark:border-[#2A2926]">
        <p className="font-mono text-[11px] uppercase tracking-[0.12em] text-paper-muted dark:text-night-muted">
          Następne wydanie o {nextTime}
        </p>
        <p
          className="mt-3 font-mono text-[30px] sm:text-[34px] leading-none tabular-nums tracking-tight text-paper-ink dark:text-night-ink"
          aria-live="off"
        >
          {hours}:{minutes}:{seconds}
        </p>
      </div>

      <div className="mt-10">
        <button
          type="button"
          onClick={onReviewAgain}
          className="font-mono text-xs uppercase tracking-[0.12em] text-paper-ink dark:text-night-ink border-b border-paper-ink/40 dark:border-night-ink/40 pb-1 hover:border-paper-accent hover:text-paper-accent dark:hover:border-night-accent dark:hover:text-night-accent transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
        >
          {isFilteredCategory ? '← Wróć do wszystkich faktów' : '← Przejrzyj ponownie'}
        </button>
      </div>
    </section>
  );
}
