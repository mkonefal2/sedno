import { useEffect, useState } from 'react';
import { ChevronDown, ExternalLink } from 'lucide-react';
import { Card, PROFILE_META } from '../types';
import { SourceProfileBar } from './SourceProfileBar';

interface NewsCardProps {
  card: Card;
  index: number;
  total: number;
}

export function NewsCard({ card, index, total }: NewsCardProps) {
  const [sourcesOpen, setSourcesOpen] = useState(false);

  useEffect(() => {
    setSourcesOpen(false);
  }, [card.id]);

  const numberLabel = String(index + 1).padStart(2, '0');
  const totalLabel = String(total).padStart(2, '0');
  const hasWhyItMatters =
    typeof card.why_it_matters === 'string' &&
    card.why_it_matters.trim().length > 0;

  return (
    <article className="animate-card-fade rounded-xl bg-paper-card dark:bg-night-card border border-paper-border dark:border-night-border shadow-[0_1px_2px_rgba(28,27,25,0.03)] dark:shadow-none p-6 sm:p-8 lg:p-10">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          <span className="font-mono text-xs tabular-nums text-paper-muted dark:text-night-muted">
            {numberLabel}
          </span>
          <span className="text-[13px] font-medium text-paper-accent dark:text-night-accent truncate">
            {card.category}
          </span>
        </div>

        <span className="hidden lg:inline shrink-0 font-mono text-xs tabular-nums text-paper-muted/75 dark:text-night-muted/75">
          {numberLabel} / {totalLabel}
        </span>
      </div>

      <h1 className="mt-4 lg:mt-5 font-serif text-[25px] sm:text-[29px] lg:text-[33px] leading-[1.2] font-medium tracking-[-0.015em] text-paper-ink dark:text-night-ink">
        {card.title}
      </h1>

      <p className="mt-5 lg:mt-6 text-[15.5px] sm:text-[16px] lg:text-[16.5px] leading-[1.65] text-paper-ink/90 dark:text-night-ink/90 max-w-[65ch]">
        {card.what_happened}
      </p>

      {hasWhyItMatters && (
        <div className="mt-6 pl-4 border-l-2 border-paper-accent/60 dark:border-night-accent/60 max-w-[65ch]">
          <p className="text-xs font-medium text-paper-accent dark:text-night-accent">
            Dlaczego to ważne
          </p>
          <p className="mt-1 text-[14.5px] leading-[1.65] text-paper-muted dark:text-night-muted">
            {card.why_it_matters}
          </p>
        </div>
      )}

      <div className="mt-8 lg:mt-10 pt-6 border-t border-paper-border/80 dark:border-night-border">
        <SourceProfileBar sources={card.sources} />

        <button
          type="button"
          onClick={() => setSourcesOpen((prev) => !prev)}
          aria-expanded={sourcesOpen}
          className="mt-4 w-full flex items-center justify-between gap-2 text-left text-[13px] font-medium text-paper-ink dark:text-night-ink hover:text-paper-accent dark:hover:text-night-accent transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent rounded-md py-1"
        >
          <span>Źródła ({card.source_count}) — zobacz różne ujęcia</span>
          <ChevronDown
            className={[
              'w-4 h-4 shrink-0 text-paper-muted dark:text-night-muted transition-transform duration-200',
              sourcesOpen ? 'rotate-180' : '',
            ].join(' ')}
            aria-hidden="true"
          />
        </button>

        {sourcesOpen && (
          <ul className="mt-3 divide-y divide-paper-border/70 dark:divide-night-border rounded-lg border border-paper-border/80 dark:border-night-border bg-paper-bg/50 dark:bg-night-bg/50 animate-card-fade">
            {card.sources.map((source, idx) => {
              const profileMeta = PROFILE_META[source.profile];
              return (
                <li key={`${source.url}-${idx}`} className="p-3.5 sm:p-4">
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
        )}
      </div>
    </article>
  );
}
