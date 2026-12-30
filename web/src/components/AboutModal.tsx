import { useEffect } from 'react';
import { X } from 'lucide-react';
import { Category, RegisteredSource, getProfileMeta } from '../types';
import { formatEditionDate } from '../utils/formatDate';

interface AboutModalProps {
  isOpen: boolean;
  editionDate: string;
  sourcesRegistry: RegisteredSource[];
  onClose: () => void;
}

const CATEGORY_LIST: Category[] = ['Polska', 'Świat', 'Gospodarka', 'Tech'];

export function AboutModal({
  isOpen,
  editionDate,
  sourcesRegistry,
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
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/45 animate-modal-in"
      role="dialog"
      aria-modal="true"
      aria-labelledby="about-modal-title"
      onClick={onClose}
    >
      <div
        className="w-full max-w-[560px] max-h-[85vh] overflow-y-auto bg-paper-bg dark:bg-night-bg border border-[#DDD8CE] dark:border-[#2A2926] p-6 sm:p-8"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4 pb-5 border-b border-[#DDD8CE] dark:border-[#2A2926]">
          <div>
            <h2
              id="about-modal-title"
              className="font-serif text-2xl font-medium tracking-[-0.015em] text-paper-ink dark:text-night-ink"
            >
              O aplikacji Sedno
            </h2>
            <p className="mt-1.5 text-sm text-paper-accent dark:text-night-accent font-medium">
              Sedno — 10 faktów rano. Bez scrollowania.
            </p>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="p-1.5 shrink-0 text-paper-muted hover:text-paper-ink dark:text-night-muted dark:hover:text-night-ink transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
            aria-label="Zamknij"
          >
            <X className="w-4 h-4" strokeWidth={1.75} aria-hidden="true" />
          </button>
        </div>

        <div className="mt-5 space-y-3 text-[15px] leading-[1.68] text-[#2C2A26] dark:text-[#D4D0C8]">
          <p>
            Sedno to aplikacja typu finite news. Dostarcza jedno skończone
            wydanie dziennie, aby można było spokojnie sprawdzić najważniejsze
            wydarzenia i zamknąć telefon.
          </p>
          <p>
            Nie ma tu algorytmów zaangażowania, nieskończonego scrollowania,
            powiadomień, kont użytkowników ani śledzenia czytania. Wydanie
            powstaje wyłącznie z publicznych nagłówków i krótkich leadów RSS
            grupowanych tematycznie według zbieżności treści.
          </p>
        </div>

        <div className="mt-5 pt-5 border-t border-[#DDD8CE] dark:border-[#2A2926]">
          <h3 className="font-mono text-[11px] uppercase tracking-[0.12em] text-paper-muted dark:text-night-muted">
            Zasady bezstronności i doboru
          </h3>
          <ul className="mt-3 space-y-2.5 text-[14px] leading-[1.6] text-[#2C2A26] dark:text-[#D4D0C8] list-disc pl-5">
            <li>
              <strong>Brak etykiet politycznych, publicystyki i AI:</strong> nie
              przypisujemy mediom ocen ideologicznych, nie wrzucamy jednoźródłowych
              felietonów i nie przepisujemy depesz przez LLM. Źródła oznaczane są
              wyłącznie obiektywnym typem redakcji (<em>Dziennik</em>,{' '}
              <em>Nadawca</em>, <em>Portal</em>, <em>Branżowe</em>), a portale i
              nadawcy mają równe wagi w rankingu.
            </li>
            <li>
              <strong>Deduplikacja grup kapitałowych:</strong> kilka serwisów
              należących do jednego wydawcy (np. Onet i Business Insider, Polsat
              News i Interia) liczy się jako <strong>jeden głos</strong> przy
              ocenie wagi wydarzenia.
            </li>
          </ul>
        </div>

        <div className="mt-5 py-3 border-t border-b border-[#DDD8CE] dark:border-[#2A2926] flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] uppercase tracking-[0.1em] text-paper-muted dark:text-night-muted">
          <span>Wydanie: {formatEditionDate(editionDate)}</span>
          <span>Tryb: deterministyczny (bez AI)</span>
        </div>

        <div className="mt-6">
          <h3 className="font-mono text-[11px] uppercase tracking-[0.12em] text-paper-muted dark:text-night-muted">
            Monitorowane źródła RSS ({sourcesRegistry.length})
          </h3>

          {sourcesRegistry.length === 0 ? (
            <p className="mt-3 text-[13.5px] text-paper-muted dark:text-night-muted">
              Lista źródeł jest niedostępna w tym wydaniu.
            </p>
          ) : (
            <div className="mt-4 space-y-5">
              {CATEGORY_LIST.map((category) => {
                const items = sourcesRegistry.filter(
                  (src) => src.category === category
                );
                if (items.length === 0) return null;
                return (
                  <div key={category}>
                    <h4 className="font-mono text-[11px] uppercase tracking-[0.12em] text-paper-accent dark:text-night-accent mb-2">
                      {category} ({items.length})
                    </h4>
                    <ul className="divide-y divide-[#DDD8CE]/70 dark:divide-[#2A2926] border-t border-b border-[#DDD8CE]/70 dark:border-[#2A2926]">
                      {items.map((src) => {
                        const meta = getProfileMeta(src.profile);
                        const showPublisher =
                          Boolean(src.publisher_group) &&
                          src.publisher_group.trim().toLowerCase() !==
                            src.name.trim().toLowerCase();
                        return (
                          <li
                            key={`${src.category}-${src.name}`}
                            className="flex items-start justify-between gap-3 py-2 text-[13px]"
                          >
                            <div className="min-w-0">
                              <a
                                href={src.url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="block text-paper-ink dark:text-night-ink hover:text-paper-accent dark:hover:text-night-accent truncate"
                              >
                                {src.name}
                              </a>
                              {showPublisher && (
                                <span className="block text-[11.5px] text-paper-muted dark:text-night-muted truncate">
                                  {src.publisher_group}
                                </span>
                              )}
                            </div>
                            <span className="shrink-0 pt-0.5 font-mono text-[10px] uppercase tracking-[0.08em] text-paper-muted dark:text-night-muted">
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
          )}
        </div>
      </div>
    </div>
  );
}
