import { Check } from 'lucide-react';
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

export function EditionIndex({
  cards,
  activeIndex,
  isCompleted,
  visitedIds,
  onSelectCard,
}: EditionIndexProps) {
  return (
    <aside
      aria-label="Spis wydania"
      className="hidden lg:block sticky top-[104px] max-h-[calc(100vh-136px)] overflow-y-auto rounded-xl bg-paper-card dark:bg-night-card border border-paper-border dark:border-night-border shadow-[0_1px_2px_rgba(28,27,25,0.03)] dark:shadow-none divide-y divide-paper-border/75 dark:divide-night-border"
    >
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
              'w-full px-4 py-3.5 text-left border-l-[3px] transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-paper-accent',
              isActive
                ? 'border-paper-accent dark:border-night-accent bg-paper-bg/65 dark:bg-night-bg/65'
                : 'border-transparent hover:bg-paper-bg/40 dark:hover:bg-night-bg/40',
            ].join(' ')}
          >
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <span
                  className={[
                    'font-mono text-[11px] tabular-nums',
                    isActive
                      ? 'text-paper-accent dark:text-night-accent font-semibold'
                      : 'text-paper-muted/80 dark:text-night-muted/80',
                  ].join(' ')}
                >
                  {numberLabel}
                </span>
                <span
                  className={[
                    'text-[11px] font-medium truncate',
                    isActive
                      ? 'text-paper-accent dark:text-night-accent'
                      : 'text-paper-muted dark:text-night-muted',
                  ].join(' ')}
                >
                  {card.category}
                </span>
              </div>

              <span className="shrink-0 inline-flex items-center gap-1 font-mono text-[11px] tabular-nums text-paper-muted/80 dark:text-night-muted/80">
                {isVisited && (
                  <Check
                    className="w-3 h-3 text-paper-accent/80 dark:text-night-accent/80"
                    strokeWidth={2.2}
                    aria-hidden="true"
                  />
                )}
                <span>{pluralizeSources(card.source_count)}</span>
              </span>
            </div>

            <p
              className={[
                'mt-1.5 text-[13.5px] leading-[1.4] font-medium line-clamp-2 text-left transition-opacity',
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
    </aside>
  );
}
