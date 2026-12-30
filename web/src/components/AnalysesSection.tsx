import { ExternalLink } from 'lucide-react';
import { AnalysisItem, getProfileMeta } from '../types';

interface AnalysesSectionProps {
  analyses: AnalysisItem[];
  standalone?: boolean;
  className?: string;
}

export function AnalysesSection({
  analyses,
  standalone = false,
  className = '',
}: AnalysesSectionProps) {
  if (analyses.length === 0) {
    return null;
  }

  return (
    <section
      aria-labelledby="analyses-section-title"
      className={[
        standalone
          ? 'pt-2'
          : 'mt-14 lg:mt-16 pt-8 border-t-2 border-[#1C1B19] dark:border-[#EAE6DF]/80',
        className,
      ]
        .filter(Boolean)
        .join(' ')}
    >
      <div className="flex items-baseline justify-between gap-4">
        <div>
          <h2
            id="analyses-section-title"
            className="font-serif text-2xl lg:text-[28px] leading-[1.2] tracking-[-0.015em] font-medium text-paper-ink dark:text-night-ink"
          >
            Analizy i raporty
          </h2>
          <p className="mt-1.5 text-[13.5px] text-paper-muted dark:text-night-muted">
            Dla chętnych — pogłębienie po lekturze 10 faktów
          </p>
        </div>
        <span className="shrink-0 font-mono text-[11px] uppercase tracking-[0.12em] tabular-nums text-paper-muted dark:text-night-muted">
          {String(analyses.length).padStart(2, '0')}
        </span>
      </div>

      <div className="mt-7 grid grid-cols-1 md:grid-cols-2 gap-x-10 gap-y-8">
        {analyses.map((item) => {
          const profileMeta = getProfileMeta(item.profile);
          const showPublisher =
            Boolean(item.publisher_group) &&
            item.publisher_group!.trim().toLowerCase() !==
              item.source_name.trim().toLowerCase();
          return (
            <article
              key={item.id}
              className="pt-5 border-t border-[#DDD8CE] dark:border-[#2A2926]"
            >
              <div className="flex items-center justify-between gap-3 font-mono text-[11px] uppercase tracking-[0.12em] text-paper-muted dark:text-night-muted">
                <div className="flex items-center gap-2.5 min-w-0">
                  <span className="text-paper-accent dark:text-night-accent">
                    {item.category}
                  </span>
                  <span className="truncate">{item.source_name}</span>
                </div>
                <span className="shrink-0 opacity-80 text-right">
                  {profileMeta.label}
                  {showPublisher ? ` · ${item.publisher_group}` : ''}
                </span>
              </div>

              <a
                href={item.url}
                target="_blank"
                rel="noopener noreferrer"
                className="group mt-3 block focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent"
              >
                <div className="flex items-start justify-between gap-3">
                  <h3 className="font-serif text-[21px] leading-[1.24] tracking-[-0.01em] font-medium text-paper-ink dark:text-night-ink group-hover:text-paper-accent dark:group-hover:text-night-accent transition-colors">
                    {item.title}
                  </h3>
                  <ExternalLink
                    className="w-3.5 h-3.5 mt-1.5 shrink-0 text-paper-muted group-hover:text-paper-accent dark:text-night-muted dark:group-hover:text-night-accent transition-colors"
                    aria-hidden="true"
                  />
                </div>
                <p className="mt-2.5 text-[15px] leading-[1.65] text-[#2C2A26] dark:text-[#D4D0C8]">
                  {item.what_happened}
                </p>
              </a>
            </article>
          );
        })}
      </div>
    </section>
  );
}
