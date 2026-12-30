import { useEffect } from 'react';
import { Check, X } from 'lucide-react';
import { Card } from '../types';

interface EditionIndexProps {
  cards: Card[];
  activeIndex: number;
  isCompleted: boolean;
  visitedIds: Set<string>;
  onSelectCard: (index: number) => void;
}

function pluralizeSources(count: number): string {
  if (count === 1) return '1 źródło';
  const mod10 = count % 10;
  const mod100 = count % 100;
  if (mod10 >= 2 && mod10 <= 4 && !(mod100 >= 12 && mod100 <= 14)) {
    return `${count} źródła`;
  }
  return `${count} źródeł`;
}

function IndexList({
  cards,
  activeIndex,
  isCompleted,
  visitedIds,
  onSelectCard,
}: EditionIndexProps) {
  return (
    <div className="divide-y divide-[#DDD8CE]/80 dark:divide-[#2A2926]">
      {cards.map((card, index) => {
        const isActive = !isCompleted && index === activeIndex;
        const isVisited = visitedIds.has(card.id) && !isActive;
        const numberLabel = String(index + 1).padStart(2, '0');

        return (
          <button
            key={card.id}
            type="button"
            onClick={() => onSelectCard(index)}
            aria-current={isActive ? 'true' : undefined}
            className={[
              'w-full py-4 pl-4 pr-3 text-left border-l-2 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-paper-accent',
              isActive
                ? 'border-paper-accent dark:border-night-accent bg-black/[0.025] dark:bg-white/[0.03]'
                : 'border-transparent hover:bg-black/[0.015] dark:hover:bg-white/[0.02]',
            ].join(' ')}
          >
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5 min-w-0 font-mono text-[11px] uppercase tracking-[0.12em] tabular-nums">
                <span
                  className={
                    isActive
                      ? 'text-paper-accent dark:text-night-accent font-semibold'
                      : 'text-paper-muted dark:text-night-muted'
                  }
                >
                  {numberLabel}
                </span>
                <span
                  className={[
                    'truncate',
                    isActive
                      ? 'text-paper-accent dark:text-night-accent'
                      : 'text-paper-muted dark:text-night-muted',
                  ].join(' ')}
                >
                  {card.category}
                </span>
              </div>

              <span className="shrink-0 inline-flex items-center gap-1.5 font-mono text-[11px] uppercase tracking-[0.12em] tabular-nums text-paper-muted dark:text-night-muted">
                {isVisited && (
                  <Check
                    className="w-3 h-3 text-paper-accent/80 dark:text-night-accent/80"
                    strokeWidth={2}
                    aria-hidden="true"
                  />
                )}
                <span>{pluralizeSources(card.source_count)}</span>
              </span>
            </div>

            <p
              className={[
                'mt-1.5 text-[14.5px] leading-[1.4] font-medium text-left transition-opacity',
                isActive
                  ? 'text-paper-ink dark:text-night-ink'
                  : isVisited
                    ? 'text-paper-ink dark:text-night-ink opacity-60'
                    : 'text-paper-ink/90 dark:text-night-ink/90',
              ].join(' ')}
            >
              {card.title}
            </p>
          </button>
        );
      })}
    </div>
  );
}

export function EditionIndex(props: EditionIndexProps) {
  return (
    <aside
      aria-label="Spis wydania"
      className="hidden lg:block lg:border-r lg:border-[#DDD8CE] dark:lg:border-[#2A2926] lg:pr-10 xl:pr-12"
    >
      <IndexList {...props} />
    </aside>
  );
}

interface MobileEditionIndexProps extends EditionIndexProps {
  isOpen: boolean;
  onClose: () => void;
}

export function MobileEditionIndex({
  isOpen,
  onClose,
  onSelectCard,
  ...listProps
}: MobileEditionIndexProps) {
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
      className="lg:hidden fixed inset-0 z-50 flex items-end sm:items-center justify-center sm:p-4 bg-black/45 animate-modal-in"
      role="dialog"
      aria-modal="true"
      aria-labelledby="mobile-index-title"
      onClick={onClose}
    >
      <div
        className="w-full sm:max-w-[520px] max-h-[82dvh] overflow-y-auto bg-paper-bg dark:bg-night-bg border-t sm:border border-[#DDD8CE] dark:border-[#2A2926] px-5 py-6 safe-bottom"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-4 pb-4 border-b border-[#DDD8CE] dark:border-[#2A2926]">
          <h2
            id="mobile-index-title"
            className="font-serif text-xl font-medium tracking-[-0.015em] text-paper-ink dark:text-night-ink"
          >
            Spis wydania
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 shrink-0 text-paper-muted hover:text-paper-ink dark:text-night-muted dark:hover:text-night-ink transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
            aria-label="Zamknij spis"
          >
            <X className="w-4 h-4" strokeWidth={1.75} aria-hidden="true" />
          </button>
        </div>

        <div className="mt-2">
          <IndexList
            {...listProps}
            onSelectCard={(index) => {
              onSelectCard(index);
              onClose();
            }}
          />
        </div>
      </div>
    </div>
  );
}
