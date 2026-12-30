import { useEffect } from 'react';
import { X } from 'lucide-react';
import { SOURCES_REGISTRY } from '../data/sourcesRegistry';
import { Category, EditionMode, PROFILE_META } from '../types';
import { formatEditionDate } from '../utils/formatDate';

interface AboutModalProps {
  isOpen: boolean;
  editionDate: string;
  mode: EditionMode;
  onClose: () => void;
}

const CATEGORY_LIST: Category[] = ['Polska', 'Świat', 'Gospodarka', 'Tech'];

export function AboutModal({
  isOpen,
  editionDate,
  mode,
  onClose,
}: AboutModalProps) {
  useEffect(() => {
    if (!isOpen) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/40 backdrop-blur-[2px] animate-modal-in"
      role="dialog"
      aria-modal="true"
      aria-labelledby="about-modal-title"
      onClick={onClose}
    >
      <div
        className="w-full max-w-[520px] max-h-[85vh] overflow-y-auto rounded-2xl bg-paper-card dark:bg-night-card border border-paper-border dark:border-night-border shadow-xl p-6 sm:p-7"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2
              id="about-modal-title"
              className="font-serif text-2xl font-medium text-paper-ink dark:text-night-ink"
            >
              O aplikacji Sedno
            </h2>
            <p className="mt-1 text-sm text-paper-accent dark:text-night-accent font-medium">
              Sedno — 10 faktów rano. Bez scrollowania.
            </p>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="w-8 h-8 shrink-0 inline-flex items-center justify-center rounded-full border border-paper-border dark:border-night-border text-paper-muted hover:text-paper-ink dark:text-night-muted dark:hover:text-night-ink transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
            aria-label="Zamknij"
          >
            <X className="w-4 h-4" aria-hidden="true" />
          </button>
        </div>

        <div className="mt-5 space-y-3 text-sm leading-relaxed text-paper-ink/90 dark:text-night-ink/90">
          <p>
            Sedno to aplikacja typu <em>finite news</em>. Dostarcza jedno
            skończone wydanie dziennie (maksymalnie 10 kart), aby można było
            spokojnie sprawdzić najważniejsze wydarzenia i zamknąć telefon.
          </p>
          <p>
            Nie ma tu nieskończonego scrollowania, algorytmów zaangażowania,
            powiadomień push, kont użytkowników ani śledzenia czytania. Wydanie
            powstaje wyłącznie z publicznych nagłówków i krótkich leadów RSS
            grupowanych tematycznie według zbieżności treści.
          </p>
        </div>

        <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-1 rounded-xl bg-paper-bg/80 dark:bg-night-bg border border-paper-border/80 dark:border-night-border px-4 py-2.5 text-xs text-paper-muted dark:text-night-muted">
          <span>Wydanie: {formatEditionDate(editionDate)}</span>
          <span aria-hidden="true">·</span>
          <span>
            Tryb:{' '}
            {mode === 'deterministic'
              ? 'deterministyczny (bez AI)'
              : 'wspomagany LLM'}
          </span>
        </div>

        <div className="mt-6">
          <h3 className="text-xs uppercase tracking-[0.08em] font-semibold text-paper-muted dark:text-night-muted">
            Monitorowane źródła RSS ({SOURCES_REGISTRY.length})
          </h3>

          <div className="mt-3 space-y-4">
            {CATEGORY_LIST.map((category) => {
              const items = SOURCES_REGISTRY.filter(
                (src) => src.category === category
              );
              return (
                <div key={category}>
                  <h4 className="text-xs font-semibold text-paper-ink dark:text-night-ink mb-2">
                    {category}
                  </h4>
                  <ul className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                    {items.map((src) => {
                      const meta = PROFILE_META[src.profile];
                      return (
                        <li
                          key={src.name}
                          className="flex items-center justify-between gap-2 rounded-lg border border-paper-border/70 dark:border-night-border px-2.5 py-1.5 text-xs"
                        >
                          <a
                            href={src.url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="text-paper-ink dark:text-night-ink hover:text-paper-accent dark:hover:text-night-accent truncate"
                          >
                            {src.name}
                          </a>
                          <span
                            className={`shrink-0 text-[10px] font-medium px-1.5 py-0.5 rounded-full ${meta.badgeClass}`}
                          >
                            {meta.label}
                          </span>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
