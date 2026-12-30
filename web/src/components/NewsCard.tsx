import { useState } from 'react';
import { ChevronDown, ExternalLink } from 'lucide-react';
import { Card, PROFILE_META } from '../types';
import { SourceProfileBar } from './SourceProfileBar';

interface NewsCardProps {
  card: Card;
  index: number;
}

export function NewsCard({ card, index }: NewsCardProps) {
  const [sourcesOpen, setSourcesOpen] = useState(false);

  const numberLabel = String(index + 1).padStart(2, '0');
  const hasWhyItMatters =
    typeof card.why_it_matters === 'string' &&
    card.why_it_matters.trim().length > 0;

  return (
    <article className="px-5 py-6 sm:px-7 sm:py-7">
      <div className="flex items-center gap-2.5 text-xs">
        <span className="tabular-nums text-paper-muted/70 dark:text-night-muted/70">
          {numberLabel}
        </span>
        <span className="font-medium text-paper-accent dark:text-night-accent">
          {card.category}
        </span>
      </div>

      <h2 className="mt-2 font-serif text-[21px] sm:text-[23px] leading-[1.26] font-medium tracking-[-0.012em] text-paper-ink dark:text-night-ink">
        {card.title}
      </h2>

      <p className="mt-2.5 text-[15px] sm:text-[15.5px] leading-[1.65] text-paper-ink/90 dark:text-night-ink/90">
        {card.what_happened}
      </p>

      {hasWhyItMatters && (
        <div className="mt-3.5 pl-3.5 border-l-2 border-paper-accent/60 dark:border-night-accent/60">
          <p className="text-xs font-medium text-paper-accent dark:text-night-accent">
            Dlaczego to ważne
          </p>
          <p className="mt-1 text-sm leading-[1.65] text-paper-muted dark:text-night-muted">
            {card.why_it_matters}
          </p>
        </div>
      )}

      <div className="mt-4">
        <button
          type="button"
          onClick={() => setSourcesOpen((prev) => !prev)}
          aria-expanded={sourcesOpen}
          className="w-full flex items-center justify-between gap-3 py-1.5 text-left group focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent rounded-md"
        >
          <span className="flex items-center gap-2.5 min-w-0">
            <SourceProfileBar sources={card.sources} compact />
            <span className="text-xs font-medium text-paper-muted group-hover:text-paper-ink dark:text-night-muted dark:group-hover:text-night-ink transition-colors truncate">
              Źródła ({card.source_count}) — zobacz różne ujęcia
            </span>
          </span>
          <ChevronDown
            className={[
              'w-4 h-4 shrink-0 text-paper-muted dark:text-night-muted transition-transform duration-200',
              sourcesOpen ? 'rotate-180' : '',
            ].join(' ')}
            aria-hidden="true"
          />
        </button>

        {sourcesOpen && (
          <div className="mt-3 pt-3 border-t border-paper-border/60 dark:border-night-border/70 animate-card-fade">
            <SourceProfileBar sources={card.sources} />

            <ul className="mt-3 divide-y divide-paper-border/70 dark:divide-night-border rounded-lg border border-paper-border/80 dark:border-night-border bg-paper-bg/50 dark:bg-night-bg/50">
              {card.sources.map((source, idx) => {
                const profileMeta = PROFILE_META[source.profile];
                return (
                  <li key={`${source.url}-${idx}`} className="p-3.5">
                    <a
                      href={source.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="group block focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent rounded-md"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          <span className="text-xs font-medium text-paper-ink dark:text-night-ink truncate">
                            {source.name}
                          </span>
                          <span
                            className={`shrink-0 text-[11px] px-2 py-0.5 rounded-full ${profileMeta.badgeClass}`}
                          >
                            {profileMeta.label}
                          </span>
                        </div>
                        <ExternalLink
                          className="w-3.5 h-3.5 shrink-0 text-paper-muted group-hover:text-paper-accent dark:text-night-muted dark:group-hover:text-night-accent transition-colors"
                          aria-hidden="true"
                        />
                      </div>
                      <p className="mt-1.5 text-[13px] leading-[1.55] text-paper-muted dark:text-night-muted group-hover:text-paper-ink dark:group-hover:text-night-ink transition-colors">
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
