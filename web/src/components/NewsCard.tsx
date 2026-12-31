import { useEffect, useRef, useState } from 'react';
import { Check, ChevronDown, ExternalLink, Share2 } from 'lucide-react';
import { Card, getProfileMeta } from '../types';
import { SourceProfileBar } from './SourceProfileBar';

function formatPublisherCount(count: number): string {
  if (count === 1) return '1 niezależny wydawca';
  const mod10 = count % 10;
  const mod100 = count % 100;
  if (mod10 >= 2 && mod10 <= 4 && !(mod100 >= 12 && mod100 <= 14)) {
    return `${count} niezależnych wydawców`;
  }
  return `${count} niezależnych wydawców`;
}

interface NewsCardProps {
  card: Card;
  index: number;
  total: number;
  direction?: 'next' | 'prev' | 'jump';
}

export function NewsCard({
  card,
  index,
  total,
  direction = 'jump',
}: NewsCardProps) {
  const [sourcesOpen, setSourcesOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const copyTimerRef = useRef<number | null>(null);

  useEffect(() => {
    setSourcesOpen(false);
    setCopied(false);
    if (copyTimerRef.current !== null) {
      window.clearTimeout(copyTimerRef.current);
      copyTimerRef.current = null;
    }
  }, [card.id]);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
    };
  }, []);

  const handleShare = async () => {
    const shareUrl = `${window.location.origin}${window.location.pathname}#karta=${encodeURIComponent(card.id)}`;

    if (typeof navigator !== 'undefined' && typeof navigator.share === 'function') {
      try {
        await navigator.share({
          title: card.title,
          text: card.what_happened,
          url: shareUrl,
        });
        return;
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          return;
        }
      }
    }

    try {
      await navigator.clipboard.writeText(`${card.title}\n${shareUrl}`);
      setCopied(true);
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
      copyTimerRef.current = window.setTimeout(() => {
        setCopied(false);
        copyTimerRef.current = null;
      }, 2000);
    } catch {
      // Ignore clipboard permission errors.
    }
  };

  const numberLabel = String(index + 1).padStart(2, '0');
  const totalLabel = String(total).padStart(2, '0');
  const primarySource =
    card.lead_source_name && card.lead_source_url
      ? { name: card.lead_source_name, url: card.lead_source_url }
      : card.sources[0]
        ? { name: card.sources[0].name, url: card.sources[0].url }
        : null;
  const hasDistinctPublisherCount =
    typeof card.publisher_count === 'number' &&
    card.publisher_count > 0 &&
    card.publisher_count < card.source_count;
  const sourcesSubtitle = hasDistinctPublisherCount
    ? `${formatPublisherCount(card.publisher_count!)} · zobacz różne ujęcia`
    : 'Zobacz różne ujęcia tematu';
  const enterAnimClass =
    direction === 'next'
      ? 'animate-card-next'
      : direction === 'prev'
        ? 'animate-card-prev'
        : 'animate-card-fade';

  return (
    <article className={`${enterAnimClass} py-1 lg:py-0`}>
      <div className="flex items-center justify-between gap-3 font-mono text-[11px] sm:text-xs uppercase tracking-[0.12em] tabular-nums">
        <div className="flex items-center gap-2.5 sm:gap-3 min-w-0">
          <span className="text-paper-muted dark:text-night-muted">
            {numberLabel}
          </span>
          <span className="text-paper-accent dark:text-night-accent truncate">
            {card.category}
          </span>
        </div>

        <div className="flex items-center gap-3 sm:gap-4 shrink-0">
          <button
            type="button"
            onClick={() => void handleShare()}
            className="inline-flex items-center gap-1.5 -mr-2 px-2 py-1.5 rounded-full text-paper-muted hover:text-paper-accent active:bg-black/[0.05] dark:text-night-muted dark:hover:text-night-accent dark:active:bg-white/[0.07] transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
            aria-label="Udostępnij tę depeszę"
            title="Udostępnij tę depeszę"
          >
            {copied ? (
              <>
                <Check className="w-3.5 h-3.5 text-paper-accent dark:text-night-accent" strokeWidth={2} aria-hidden="true" />
                <span className="text-paper-accent dark:text-night-accent">Skopiowano</span>
              </>
            ) : (
              <>
                <Share2 className="w-3.5 h-3.5" strokeWidth={1.75} aria-hidden="true" />
                <span>Udostępnij</span>
              </>
            )}
          </button>

          <span className="hidden lg:inline text-paper-muted dark:text-night-muted">
            {numberLabel} / {totalLabel}
          </span>
        </div>
      </div>

      <h1 className="sedno-card-title mt-3 sm:mt-4 lg:mt-5 font-serif text-[26px] sm:text-[31px] lg:text-[36px] leading-[1.18] lg:leading-[1.15] tracking-[-0.02em] font-medium text-paper-ink dark:text-night-ink text-pretty">
        {card.title}
      </h1>

      <p className="sedno-card-body mt-4 sm:mt-5 lg:mt-6 text-[16.5px] sm:text-[17.5px] lg:text-[18px] leading-[1.68] lg:leading-[1.7] text-[#2C2A26] dark:text-[#D4D0C8] max-w-[65ch] text-pretty">
        {card.what_happened}
      </p>

      {primarySource && (
        <p className="mt-3 text-[12.5px] leading-[1.4] text-paper-muted dark:text-night-muted">
          <span>Fragment depeszy: </span>
          <a
            href={primarySource.url}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 font-medium text-paper-ink/85 dark:text-night-ink/85 hover:text-paper-accent dark:hover:text-night-accent underline decoration-[#DDD8CE] dark:decoration-[#3A3834] underline-offset-2 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent rounded-sm"
          >
            <span>{primarySource.name}</span>
            <ExternalLink className="w-3 h-3 shrink-0 opacity-75" aria-hidden="true" />
          </a>
        </p>
      )}

      <div className="mt-7 sm:mt-8 lg:mt-10 pt-5 sm:pt-6 border-t border-[#DDD8CE] dark:border-[#2A2926]">
        <SourceProfileBar sources={card.sources} />

        <button
          type="button"
          onClick={() => setSourcesOpen((prev) => !prev)}
          aria-expanded={sourcesOpen}
          className="mt-4 w-full flex items-center justify-between gap-3 text-left py-2.5 px-3 -mx-3 sm:mx-0 sm:px-0 rounded-xl sm:rounded-none active:bg-black/[0.035] dark:active:bg-white/[0.04] transition-colors group focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
        >
          <div className="min-w-0">
            <span className="block font-mono text-xs uppercase tracking-[0.1em] font-medium text-paper-ink dark:text-night-ink group-hover:text-paper-accent dark:group-hover:text-night-accent transition-colors">
              Źródła ({card.source_count})
            </span>
            <span className="mt-0.5 block text-[12.5px] leading-[1.4] text-paper-muted dark:text-night-muted">
              {sourcesSubtitle}
            </span>
          </div>
          <ChevronDown
            className={[
              'w-4 h-4 shrink-0 text-paper-muted dark:text-night-muted transition-transform duration-200',
              sourcesOpen ? 'rotate-180' : '',
            ].join(' ')}
            aria-hidden="true"
          />
        </button>

        {sourcesOpen && (
          <ul className="mt-3 border-t border-[#DDD8CE]/80 dark:border-[#2A2926] divide-y divide-[#DDD8CE]/70 dark:divide-[#2A2926] animate-card-fade">
            {card.sources.map((source, idx) => {
              const profileMeta = getProfileMeta(source.profile);
              const showPublisher =
                Boolean(source.publisher_group) &&
                source.publisher_group!.trim().toLowerCase() !==
                  source.name.trim().toLowerCase();
              return (
                <li key={`${source.url}-${idx}`} className="py-2.5">
                  <a
                    href={source.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="group block rounded-lg -mx-2 px-2 py-1 active:bg-black/[0.03] dark:active:bg-white/[0.04] transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
                  >
                    <div className="flex items-center justify-between gap-3">
                      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5 min-w-0">
                        <span className="text-[13px] font-medium text-paper-ink dark:text-night-ink group-hover:text-paper-accent dark:group-hover:text-night-accent transition-colors truncate">
                          {source.name}
                        </span>
                        <span className="shrink-0 font-mono text-[10.5px] sm:text-[11px] uppercase tracking-[0.08em] text-paper-muted dark:text-night-muted">
                          {profileMeta.label}
                          {showPublisher ? ` · ${source.publisher_group}` : ''}
                        </span>
                      </div>
                      <ExternalLink
                        className="w-3.5 h-3.5 shrink-0 text-paper-muted group-hover:text-paper-accent dark:text-night-muted dark:group-hover:text-night-accent transition-colors"
                        aria-hidden="true"
                      />
                    </div>
                    <p className="sedno-source-title mt-1 text-[13.5px] leading-[1.55] text-paper-muted dark:text-night-muted group-hover:text-paper-ink dark:group-hover:text-night-ink transition-colors">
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
