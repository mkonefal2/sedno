import {
  EditorialProfile,
  PROFILE_META,
  PROFILE_ORDER,
  SourceItem,
  normalizeProfile,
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
      const normalized = normalizeProfile(src.profile);
      acc[normalized] = (acc[normalized] ?? 0) + 1;
      return acc;
    },
    {
      dziennik: 0,
      nadawca: 0,
      portal: 0,
      branzowe: 0,
      think_tank: 0,
    }
  );

  const activeProfiles = PROFILE_ORDER.filter((p) => counts[p] > 0);
  const total = sources.length;

  if (compact) {
    return (
      <div
        className="w-12 h-[3px] shrink-0 overflow-hidden bg-[#E6E2D8] dark:bg-[#2A2926] flex gap-[2px]"
        aria-hidden="true"
      >
        {activeProfiles.map((profile) => {
          const widthPct = (counts[profile] / total) * 100;
          return (
            <div
              key={profile}
              className="h-full"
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
    <div aria-label="Rozkład typów źródeł">
      <div className="flex h-[3px] w-full overflow-hidden bg-[#E6E2D8] dark:bg-[#2A2926] gap-[2px]">
        {activeProfiles.map((profile) => {
          const widthPct = (counts[profile] / total) * 100;
          return (
            <div
              key={profile}
              className="h-full transition-all duration-200"
              style={{
                width: `${widthPct}%`,
                backgroundColor: PROFILE_META[profile].color,
              }}
              title={`${PROFILE_META[profile].label}: ${counts[profile]}`}
            />
          );
        })}
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1.5 font-mono text-[11px] uppercase tracking-[0.08em] tabular-nums text-paper-muted dark:text-night-muted">
        {activeProfiles.map((profile) => (
          <span key={profile} className="inline-flex items-center gap-1.5">
            <span
              className="w-1.5 h-1.5 shrink-0"
              style={{ backgroundColor: PROFILE_META[profile].color }}
              aria-hidden="true"
            />
            <span>
              {PROFILE_META[profile].label} {counts[profile]}
            </span>
          </span>
        ))}
      </div>
    </div>
  );
}
