import { useEffect } from 'react';
import { ArrowDown, ArrowUp, RotateCcw, X } from 'lucide-react';
import { CategoryPrefs } from '../hooks/useCategoryPrefs';
import { Category } from '../types';

interface CustomizeModalProps {
  isOpen: boolean;
  prefs: CategoryPrefs;
  categoryCounts: Record<Category, number>;
  onToggleCategory: (category: Category) => void;
  onMoveCategory: (category: Category, direction: 'up' | 'down') => void;
  onReset: () => void;
  onClose: () => void;
}

export function CustomizeModal({
  isOpen,
  prefs,
  categoryCounts,
  onToggleCategory,
  onMoveCategory,
  onReset,
  onClose,
}: CustomizeModalProps) {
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

  const enabledCount = prefs.order.filter((c) => prefs.enabled[c]).length;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/40 backdrop-blur-[2px] animate-modal-in"
      role="dialog"
      aria-modal="true"
      aria-labelledby="customize-modal-title"
      onClick={onClose}
    >
      <div
        className="w-full max-w-[460px] rounded-2xl bg-paper-card dark:bg-night-card border border-paper-border dark:border-night-border shadow-xl p-6"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2
              id="customize-modal-title"
              className="font-serif text-2xl font-medium text-paper-ink dark:text-night-ink"
            >
              Dostosuj swój brief
            </h2>
            <p className="mt-1 text-xs leading-relaxed text-paper-muted dark:text-night-muted">
              Ustaw własny wybór i kolejność kategorii — żaden algorytm jej nie
              zmieni. Zapisujemy to wyłącznie lokalnie w Twojej przeglądarce.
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

        <ul className="mt-5 space-y-2">
          {prefs.order.map((category, index) => {
            const isEnabled = prefs.enabled[category];
            const isLastEnabled = isEnabled && enabledCount <= 1;
            const count = categoryCounts[category] ?? 0;

            return (
              <li
                key={category}
                className={[
                  'flex items-center justify-between gap-3 rounded-xl border px-3.5 py-2.5 transition-colors',
                  isEnabled
                    ? 'border-paper-border dark:border-night-border bg-paper-bg/60 dark:bg-night-bg/60'
                    : 'border-paper-border/50 dark:border-night-border/50 bg-transparent opacity-60',
                ].join(' ')}
              >
                <label className="flex items-center gap-3 min-w-0 flex-1 cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={isEnabled}
                    disabled={isLastEnabled}
                    onChange={() => onToggleCategory(category)}
                    className="w-4 h-4 rounded border-paper-border text-paper-accent focus:ring-paper-accent accent-[#2F5D50] disabled:opacity-50"
                  />
                  <span className="text-sm font-medium text-paper-ink dark:text-night-ink truncate">
                    {category}
                  </span>
                  <span className="text-[11px] tabular-nums text-paper-muted dark:text-night-muted">
                    ({count})
                  </span>
                </label>

                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    disabled={index === 0}
                    onClick={() => onMoveCategory(category, 'up')}
                    className="w-7 h-7 inline-flex items-center justify-center rounded-lg border border-paper-border dark:border-night-border text-paper-muted hover:text-paper-ink dark:text-night-muted dark:hover:text-night-ink disabled:opacity-30 disabled:cursor-not-allowed transition-colors"
                    aria-label={`Przesuń kategorię ${category} wyżej`}
                    title="Wyżej"
                  >
                    <ArrowUp className="w-3.5 h-3.5" aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    disabled={index === prefs.order.length - 1}
                    onClick={() => onMoveCategory(category, 'down')}
                    className="w-7 h-7 inline-flex items-center justify-center rounded-lg border border-paper-border dark:border-night-border text-paper-muted hover:text-paper-ink dark:text-night-muted dark:hover:text-night-ink disabled:opacity-30 disabled:cursor-not-allowed transition-colors"
                    aria-label={`Przesuń kategorię ${category} niżej`}
                    title="Niżej"
                  >
                    <ArrowDown className="w-3.5 h-3.5" aria-hidden="true" />
                  </button>
                </div>
              </li>
            );
          })}
        </ul>

        <div className="mt-5 flex items-center justify-between gap-3 pt-4 border-t border-paper-border/80 dark:border-night-border">
          <button
            type="button"
            onClick={onReset}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-paper-muted hover:text-paper-ink dark:text-night-muted dark:hover:text-night-ink transition-colors"
          >
            <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Przywróć domyślne</span>
          </button>

          <button
            type="button"
            onClick={onClose}
            className="rounded-full bg-paper-accent hover:bg-paper-accent-hover dark:bg-night-accent dark:text-[#141413] dark:hover:bg-[#6EB09D] text-white px-5 py-2 text-xs font-medium transition-colors"
          >
            Gotowe
          </button>
        </div>
      </div>
    </div>
  );
}
