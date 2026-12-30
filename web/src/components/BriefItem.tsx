import { Check, ChevronDown, Clock, ExternalLink } from 'lucide-react';
import { Card, PROFILE_META } from '../types';
import {
  estimateCardReadingSeconds,
  formatReadingSeconds,
} from '../utils/readingTime';
import { SourceProfileBar } from './SourceProfileBar';

interface BriefItemProps {
  index: number;
  card: Card;
  isExpanded: boolean;
  isRead: boolean;
  onToggleExpand: () => void;
  onToggleRead: () => void;
}

function pluralizeSources(count: number): string {
  if (count === 1) return '1 źródło';
  if (count >= 2 && count <= 4) return `${count} źródła`;
  return `${count} źródeł`;
}

export function BriefItem({
  index,
  card,
  isExpanded,
  isRead,
  onToggleExpand,
  onToggleRead,
}: BriefItemProps) {
  const numberLabel = String(index + 1).padStart(2, '0');
  const readTimeLabel = formatReadingSeconds(estimateCardReadingSeconds(card));
  const hasWhyItMatters =
    typeof card.why_it_matters === 'string' &&
    card.why_it_matters.trim().length > 0;

  return (
    <article
      className={[
        'rounded-2xl bg-paper-card dark:bg-night-card border transition-colors',
        isExpanded
          ? 'border-paper-accent/40 dark:border-night-accent/40 shadow-[0_2px_10px_rgba(28,27,25,0.04)] dark:shadow-none'
          : 'border-paper-border dark:border-night-border hover:border-paper-muted/40 dark:hover:border-night-muted/40',
      ].join(' ')}
    >
      <div className="p-5 sm:p-6">
        {/* Top meta row */}
        <div className="flex items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[11px] font-medium">
            <span className="tabular-nums text-paper-muted/70 dark:text-night-muted/70 font-semibold">
              {numberLabel}
            </span>
            <span className="uppercase tracking-[0.08em] text-paper-accent dark:text-night-accent">
              {card.category}
            </span>
            <span aria-hidden="true" className="text-paper-border dark:text-night-border">
              ·
            </span>
            <span className="text-paper-muted dark:text-night-muted tabular-nums">
              {pluralizeSources(card.source_count)}
            </span>
            <span aria-hidden="true" className="text-paper-border dark:text-night-border">
              ·
            </span>
            <span className="inline-flex items-center gap-1 text-paper-muted dark:text-night-muted tabular-nums">
              <Clock className="w-3 h-3 opacity-75" aria-hidden="true" />
              {readTimeLabel}
            </span>
          </div>

          <button
            type="button"
            onClick={onToggleRead}
            className={[
              'shrink-0 inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-medium border transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent',
              isRead
                ? 'bg-paper-accent/12 border-paper-accent/35 text-paper-accent dark:bg-night-accent/15 dark:border-night-accent/35 dark:text-night-accent'
                : 'bg-transparent border-paper-border dark:border-night-border text-paper-muted hover:text-paper-ink dark:text-night-muted dark:hover:text-night-ink',
            ].join(' ')}
            aria-pressed={isRead}
            aria-label={
              isRead ? 'Oznacz jako nieprzeczytane' : 'Oznacz jako przeczytane'
            }
            title={isRead ? 'Przeczytane' : 'Oznacz jako przeczytane'}
          >
            <Check className="w-3 h-3" strokeWidth={2.4} aria-hidden="true" />
            <span className="hidden sm:inline">
              {isRead ? 'Przeczytane' : 'Odhacz'}
            </span>
          </button>
        </div>

        {/* Clickable headline + summary preview */}
        <button
          type="button"
          onClick={onToggleExpand}
          aria-expanded={isExpanded}
          className="mt-3 block w-full text-left group focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent rounded-lg"
        >
          <h2
            className={[
              'font-serif text-[22px] sm:text-[25px] leading-[1.24] font-medium tracking-[-0.01em] transition-colors',
              isRead && !isExpanded
                ? 'text-paper-muted dark:text-night-muted'
                : 'text-paper-ink dark:text-night-ink group-hover:text-paper-accent dark:group-hover:text-night-accent',
            ].join(' ')}
          >
            {card.title}
          </h2>

          <p
            className={[
              'mt-2.5 text-[14.5px] sm:text-[15px] leading-[1.64] text-paper-ink/85 dark:text-night-ink/85',
              isExpanded ? '' : 'line-clamp-2',
            ].join(' ')}
          >
            {card.what_happened}
          </p>
        </button>

        {/* Subtle expand/collapse action row */}
        <div className="mt-4 flex items-center justify-between gap-3">
          <button
            type="button"
            onClick={onToggleExpand}
            aria-expanded={isExpanded}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-paper-accent dark:text-night-accent hover:opacity-80 transition-opacity focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent rounded"
          >
            <span>
              {isExpanded
                ? 'Zwiń szczegóły'
                : `Rozwiń szczegóły i źródła (${card.source_count})`}
            </span>
            <ChevronDown
              className={[
                'w-3.5 h-3.5 transition-transform duration-200',
                isExpanded ? 'rotate-180' : '',
              ].join(' ')}
              aria-hidden="true"
            />
          </button>

          {!isExpanded && card.sources.length > 0 && (
            <span className="hidden sm:inline text-[11px] text-paper-muted/75 dark:text-night-muted/75 truncate max-w-[240px]">
              {card.sources
                .slice(0, 3)
                .map((s) => s.name)
                .join(', ')}
              {card.sources.length > 3 ? ` +${card.sources.length - 3}` : ''}
            </span>
          )}
        </div>

        {/* Expanded content */}
        {isExpanded && (
          <div className="mt-5 pt-5 border-t border-paper-border/80 dark:border-night-border animate-card-in">
            {hasWhyItMatters && (
              <div className="mb-5 pl-3.5 border-l-2 border-paper-accent/70 dark:border-night-accent/70">
                <p className="text-[11px] uppercase tracking-[0.08em] font-semibold text-paper-accent dark:text-night-accent">
                  Dlaczego to ważne
                </p>
                <p className="mt-1 text-sm leading-relaxed text-paper-muted dark:text-night-muted">
                  {card.why_it_matters}
                </p>
              </div>
            )}

            <SourceProfileBar sources={card.sources} />

            <ul className="mt-4 divide-y divide-paper-border/70 dark:divide-night-border rounded-xl border border-paper-border/80 dark:border-night-border bg-paper-bg/45 dark:bg-night-bg/45">
              {card.sources.map((source, idx) => {
                const profileMeta = PROFILE_META[source.profile];
                return (
                  <li key={`${source.url}-${idx}`} className="p-3">
                    <a
                      href={source.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="group block focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent rounded-md"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          <span className="text-xs font-semibold text-paper-ink dark:text-night-ink truncate">
                            {source.name}
                          </span>
                          <span
                            className={`shrink-0 text-[10px] font-medium px-2 py-0.5 rounded-full ${profileMeta.badgeClass}`}
                          >
                            {profileMeta.label}
                          </span>
                        </div>
                        <ExternalLink
                          className="w-3.5 h-3.5 shrink-0 text-paper-muted group-hover:text-paper-accent dark:text-night-muted dark:group-hover:text-night-accent transition-colors"
                          aria-hidden="true"
                        />
                      </div>
                      <p className="mt-1 text-xs leading-relaxed text-paper-muted dark:text-night-muted group-hover:text-paper-ink dark:group-hover:text-night-ink transition-colors">
                        {source.original_title}
                      </p>
                    </a>
                  </li>
                );
              })}
            </ul>
          </div>
        )}
      </div>
    </article>
  );
}
