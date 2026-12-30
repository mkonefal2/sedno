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
    <article className="animate-card-fade py-2 lg:py-0">
      <div className="flex items-center justify-between gap-3 font-mono text-[11px] sm:text-xs uppercase tracking-[0.12em] tabular-nums">
        <div className="flex items-center gap-3 min-w-0">
          <span className="text-paper-muted dark:text-night-muted">
            {numberLabel}
          </span>
          <span className="text-paper-accent dark:text-night-accent truncate">
            {card.category}
          </span>
        </div>

        <span className="hidden lg:inline shrink-0 text-paper-muted dark:text-night-muted">
          {numberLabel} / {totalLabel}
        </span>
      </div>

      <h1 className="mt-4 lg:mt-5 font-serif text-3xl lg:text-[36px] leading-[1.15] tracking-[-0.02em] font-medium text-paper-ink dark:text-night-ink">
        {card.title}
      </h1>

      <p className="mt-5 lg:mt-6 text-[17px] lg:text-[18px] leading-[1.7] text-[#2C2A26] dark:text-[#D4D0C8] max-w-[65ch]">
        {card.what_happened}
      </p>

      {hasWhyItMatters && (
        <div className="mt-6 pl-4 border-l-2 border-paper-accent/70 dark:border-night-accent/70 max-w-[65ch]">
          <p className="font-mono text-[11px] uppercase tracking-[0.12em] text-paper-accent dark:text-night-accent">
            Dlaczego to ważne
          </p>
          <p className="mt-1.5 text-[15.5px] leading-[1.65] text-paper-muted dark:text-night-muted">
            {card.why_it_matters}
          </p>
        </div>
      )}

      <div className="mt-8 lg:mt-10 pt-6 border-t border-[#DDD8CE] dark:border-[#2A2926]">
        <SourceProfileBar sources={card.sources} />

        <button
          type="button"
          onClick={() => setSourcesOpen((prev) => !prev)}
          aria-expanded={sourcesOpen}
          className="mt-5 w-full flex items-center justify-between gap-2 text-left font-mono text-xs uppercase tracking-[0.1em] text-paper-ink dark:text-night-ink hover:text-paper-accent dark:hover:text-night-accent transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent py-1"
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
          <ul className="mt-4 border-t border-[#DDD8CE]/80 dark:border-[#2A2926] divide-y divide-[#DDD8CE]/70 dark:divide-[#2A2926] animate-card-fade">
            {card.sources.map((source, idx) => {
              const profileMeta = PROFILE_META[source.profile];
              return (
                <li key={`${source.url}-${idx}`} className="py-3.5">
                  <a
                    href={source.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="group block focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
                  >
                    <div className="flex items-center justify-between gap-3">
                      <div className="flex items-center gap-3 min-w-0">
                        <span className="text-[13px] font-medium text-paper-ink dark:text-night-ink group-hover:text-paper-accent dark:group-hover:text-night-accent transition-colors truncate">
                          {source.name}
                        </span>
                        <span className="shrink-0 font-mono text-[11px] uppercase tracking-[0.08em] text-paper-muted dark:text-night-muted">
                          {profileMeta.label}
                        </span>
                      </div>
                      <ExternalLink
                        className="w-3.5 h-3.5 shrink-0 text-paper-muted group-hover:text-paper-accent dark:text-night-muted dark:group-hover:text-night-accent transition-colors"
                        aria-hidden="true"
                      />
                    </div>
                    <p className="mt-1 text-[13.5px] leading-[1.55] text-paper-muted dark:text-night-muted group-hover:text-paper-ink dark:group-hover:text-night-ink transition-colors">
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
