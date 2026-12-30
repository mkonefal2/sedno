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

  const visitedCount = listProps.cards.filter((card) =>
    listProps.visitedIds.has(card.id)
  ).length;

  return (
    <div
      className="lg:hidden fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4 bg-black/45 backdrop-blur-[2px] animate-modal-in"
      role="dialog"
      aria-modal="true"
      aria-labelledby="mobile-index-title"
      onClick={onClose}
    >
      <div
        className="w-full sm:max-w-[520px] max-h-[84dvh] flex flex-col overflow-hidden bg-paper-bg dark:bg-night-bg border-t sm:border border-[#DDD8CE] dark:border-[#2A2926] rounded-t-2xl sm:rounded-xl animate-sheet-up sm:animate-modal-in"
        onClick={(e) => e.stopPropagation()}
      >
        <div
          className="sm:hidden shrink-0 mx-auto mt-2.5 mb-1 w-9 h-1 rounded-full bg-[#CFC9BE] dark:bg-[#3A3834]"
          aria-hidden="true"
        />

        <div className="shrink-0 flex items-center justify-between gap-4 px-5 pt-3 pb-3.5 border-b border-[#DDD8CE] dark:border-[#2A2926]">
          <div className="min-w-0">
            <h2
              id="mobile-index-title"
              className="font-serif text-xl font-medium tracking-[-0.015em] text-paper-ink dark:text-night-ink leading-tight"
            >
              Spis wydania
            </h2>
            <p className="mt-0.5 font-mono text-[10.5px] uppercase tracking-[0.1em] tabular-nums text-paper-muted dark:text-night-muted">
              Przeczytano {visitedCount} z {listProps.cards.length}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="w-9 h-9 -mr-1.5 rounded-full inline-flex items-center justify-center shrink-0 text-paper-muted hover:text-paper-ink hover:bg-black/[0.04] dark:text-night-muted dark:hover:text-night-ink dark:hover:bg-white/[0.06] active:scale-95 transition-all focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
            aria-label="Zamknij spis"
          >
            <X className="w-4 h-4" strokeWidth={1.75} aria-hidden="true" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-5 pb-6 safe-bottom">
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
