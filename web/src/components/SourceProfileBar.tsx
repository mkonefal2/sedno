import {
  EditorialProfile,
  PROFILE_META,
  PROFILE_ORDER,
  SourceItem,
} from '../types';

interface SourceProfileBarProps {
  sources: SourceItem[];
  compact?: boolean;
}

export function SourceProfileBar({
  sources,
  compact = false,
}: SourceProfileBarProps) {
  if (sources.length === 0) {
    return null;
  }

  const counts = sources.reduce<Record<EditorialProfile, number>>(
    (acc, src) => {
      acc[src.profile] = (acc[src.profile] ?? 0) + 1;
      return acc;
    },
    {
      agencja: 0,
      centrum: 0,
      liberalne: 0,
      konserwatywne: 0,
      branzowe: 0,
    }
  );

  const activeProfiles = PROFILE_ORDER.filter((p) => counts[p] > 0);
  const total = sources.length;

  if (compact) {
    return (
      <div
        className="w-12 h-[4px] shrink-0 overflow-hidden rounded-full bg-paper-bg dark:bg-night-bg flex gap-[1.5px]"
        aria-hidden="true"
      >
        {activeProfiles.map((profile) => {
          const widthPct = (counts[profile] / total) * 100;
          return (
            <div
              key={profile}
              className="h-full first:rounded-l-full last:rounded-r-full"
              style={{
                width: `${widthPct}%`,
                backgroundColor: PROFILE_META[profile].color,
              }}
            />
          );
        })}
      </div>
    );
  }

  return (
    <div aria-label="Rozkład profili redakcyjnych źródeł">
      <div className="flex h-[4px] w-full overflow-hidden rounded-full bg-paper-bg dark:bg-night-bg gap-[2px]">
        {activeProfiles.map((profile) => {
          const widthPct = (counts[profile] / total) * 100;
          return (
            <div
              key={profile}
              className="h-full transition-all duration-200 first:rounded-l-full last:rounded-r-full"
              style={{
                width: `${widthPct}%`,
                backgroundColor: PROFILE_META[profile].color,
              }}
              title={`${PROFILE_META[profile].label}: ${counts[profile]}`}
            />
          );
        })}
      </div>

      <div className="mt-2.5 flex flex-wrap items-center gap-x-3.5 gap-y-1 text-[11px] text-paper-muted dark:text-night-muted">
        {activeProfiles.map((profile) => (
          <span key={profile} className="inline-flex items-center gap-1.5">
            <span
              className={`w-1.5 h-1.5 rounded-full ${PROFILE_META[profile].dotClass}`}
              aria-hidden="true"
            />
            <span>
              {PROFILE_META[profile].label}{' '}
              <span className="tabular-nums opacity-80">{counts[profile]}</span>
            </span>
          </span>
        ))}
      </div>
    </div>
  );
}
