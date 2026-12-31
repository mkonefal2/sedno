import { useEffect, useRef, useState } from 'react';
import { Check, Coffee, ExternalLink } from 'lucide-react';
import { SUPPORT_URL } from '../config';
import { useCountdown } from '../hooks/useCountdown';
import { formatEditionTime } from '../utils/formatDate';

type Phase = 'hidden' | 'entering' | 'visible' | 'exiting';

const EXIT_DURATION_MS = 340;

function formatFactsCount(count: number): string {
  if (count === 1) return '1 istotny fakt';
  const mod10 = count % 10;
  const mod100 = count % 100;
  if (mod10 >= 2 && mod10 <= 4 && !(mod100 >= 12 && mod100 <= 14)) {
    return `${count} istotne fakty`;
  }
  return `${count} istotnych faktów`;
}

interface CompletionScreenProps {
  isOpen: boolean;
  immediate?: boolean;
  nextEditionAt: string;
  totalCards?: number;
  alreadyCompletedToday?: boolean;
  isFilteredCategory?: boolean;
  onReviewAgain: () => void;
}

export function CompletionScreen({
  isOpen,
  immediate = false,
  nextEditionAt,
  totalCards,
  alreadyCompletedToday = false,
  isFilteredCategory = false,
  onReviewAgain,
}: CompletionScreenProps) {
  const { hours, minutes, seconds } = useCountdown(nextEditionAt);
  const nextTime = formatEditionTime(nextEditionAt) || '07:00';

  const [phase, setPhase] = useState<Phase>(() =>
    isOpen && immediate ? 'visible' : 'hidden'
  );
  const [skipTransition, setSkipTransition] = useState<boolean>(() =>
    Boolean(isOpen && immediate)
  );
  const phaseRef = useRef<Phase>(phase);
  phaseRef.current = phase;

  useEffect(() => {
    let raf1 = 0;
    let raf2 = 0;
    let exitTimer: number | null = null;

    if (isOpen) {
      if (phaseRef.current === 'visible') {
        return;
      }
      if (immediate) {
        setSkipTransition(true);
        setPhase('visible');
        return;
      }
      setSkipTransition(false);
      setPhase('entering');
      raf1 = window.requestAnimationFrame(() => {
        raf2 = window.requestAnimationFrame(() => {
          setPhase('visible');
        });
      });
    } else {
      if (phaseRef.current === 'hidden') {
        return;
      }
      setSkipTransition(false);
      setPhase('exiting');
      exitTimer = window.setTimeout(() => {
        setPhase('hidden');
      }, EXIT_DURATION_MS);
    }

    return () => {
      if (raf1) window.cancelAnimationFrame(raf1);
      if (raf2) window.cancelAnimationFrame(raf2);
      if (exitTimer !== null) window.clearTimeout(exitTimer);
    };
  }, [isOpen, immediate]);

  if (phase === 'hidden') {
    return null;
  }

  const veilStateClass =
    skipTransition && phase === 'visible'
      ? 'completion-veil--immediate'
      : `completion-veil--${phase}`;
  const contentStateClass =
    skipTransition && phase === 'visible'
      ? 'completion-content--immediate'
      : `completion-content--${phase}`;

  return (
    <section
      aria-label="Koniec dzisiejszego wydania"
      aria-hidden={phase === 'exiting'}
      className={[
        'absolute -inset-1 z-20 overflow-hidden flex items-center justify-center px-5 sm:px-6 lg:px-8',
        phase === 'exiting' ? 'pointer-events-none' : '',
      ].join(' ')}
    >
      <div
        aria-hidden="true"
        className={['completion-veil', veilStateClass].join(' ')}
      />

      <div
        className={[
          'relative z-10 w-full max-w-[560px] mx-auto py-12 lg:py-16 text-center',
          contentStateClass,
        ].join(' ')}
      >
        <div className="mx-auto mb-6 text-paper-accent dark:text-night-accent inline-flex items-center justify-center">
          <Check className="w-6 h-6" strokeWidth={1.8} aria-hidden="true" />
        </div>

        <h1 className="font-serif text-[28px] sm:text-3xl lg:text-[36px] leading-[1.15] tracking-[-0.02em] font-medium text-paper-ink dark:text-night-ink text-pretty">
          To wszystko na dziś. Jesteś na bieżąco.
        </h1>

        {alreadyCompletedToday && !isFilteredCategory && (
          <p className="mt-4 text-[15px] leading-[1.6] text-paper-muted dark:text-night-muted">
            Dzisiejsze wydanie masz już za sobą.
          </p>
        )}

        {!isFilteredCategory &&
          typeof totalCards === 'number' &&
          totalCards > 0 &&
          totalCards < 10 && (
            <p className="mt-3 text-[14px] leading-[1.6] text-paper-muted dark:text-night-muted">
              Dziś spokojniejszy dzień — w wydaniu było {formatFactsCount(totalCards)}, bez dopychania na siłę.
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
            className="font-mono text-xs uppercase tracking-[0.12em] text-paper-ink dark:text-night-ink border-b border-paper-ink/40 dark:border-night-ink/40 py-2.5 px-3 hover:border-paper-accent hover:text-paper-accent dark:hover:border-night-accent dark:hover:text-night-accent transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
          >
            {isFilteredCategory ? '← Wróć do wszystkich faktów' : '← Przejrzyj ponownie'}
          </button>
        </div>

        {!isFilteredCategory && SUPPORT_URL && (
          <div className="mt-10 pt-7 border-t border-[#DDD8CE]/70 dark:border-[#2A2926]/80">
            <p className="text-[13px] leading-[1.55] text-paper-muted dark:text-night-muted">
              Bez reklam i algorytmów. Jeśli Sedno oszczędza Ci czas:
            </p>
            <a
              href={SUPPORT_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="mt-3 inline-flex items-center gap-2 px-4 py-2 rounded-full border border-[#DDD8CE] dark:border-[#2A2926] text-[12.5px] font-medium text-paper-ink dark:text-night-ink hover:border-paper-accent hover:text-paper-accent dark:hover:border-night-accent dark:hover:text-night-accent transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
            >
              <Coffee className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
              <span>Postaw kawę</span>
              <ExternalLink className="w-3 h-3 shrink-0 opacity-65" aria-hidden="true" />
            </a>
            <p className="mt-2 text-[11px] text-paper-muted/80 dark:text-night-muted/80">
              Dobrowolne wsparcie utrzymania projektu
            </p>
          </div>
        )}
      </div>
    </section>
  );
}
