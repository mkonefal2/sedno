export type Category = 'Polska' | 'Świat' | 'Gospodarka' | 'Tech';

export type EditorialProfile =
  | 'dziennik'
  | 'nadawca'
  | 'portal'
  | 'branzowe'
  | 'think_tank';

export type SourceKind = 'news' | 'analysis';
export type SourceTier = 1 | 2 | 3;

export interface SourceItem {
  name: string;
  profile: EditorialProfile | string;
  publisher_group?: string;
  original_title: string;
  url: string;
}

export interface Card {
  id: string;
  category: Category;
  title: string;
  what_happened: string;
  source_count: number;
  publisher_count?: number;
  sources: SourceItem[];
}

export interface AnalysisItem {
  id: string;
  category: Category;
  title: string;
  what_happened: string;
  source_name: string;
  profile: EditorialProfile | string;
  publisher_group?: string;
  tier: SourceTier;
  url: string;
  published_at: string;
}

export interface RegisteredSource {
  name: string;
  category: Category;
  profile: EditorialProfile | string;
  kind: SourceKind;
  tier: SourceTier;
  publisher_group: string;
  url: string;
}

export interface Edition {
  edition_date: string;
  generated_at: string;
  next_edition_at: string;
  mode?: 'deterministic';
  cards: Card[];
  analyses?: AnalysisItem[];
  sources_registry?: RegisteredSource[];
}

export interface ProfileMeta {
  label: string;
  color: string;
  dotClass: string;
  badgeClass: string;
}

export const PROFILE_META: Record<EditorialProfile, ProfileMeta> = {
  dziennik: {
    label: 'Dziennik',
    color: '#2F5D50',
    dotClass: 'bg-[#2F5D50]',
    badgeClass: 'text-[#2F5D50] dark:text-[#7EB9A8]',
  },
  nadawca: {
    label: 'Nadawca',
    color: '#526A85',
    dotClass: 'bg-[#526A85]',
    badgeClass: 'text-[#475E78] dark:text-[#96AFCB]',
  },
  portal: {
    label: 'Portal',
    color: '#7B8584',
    dotClass: 'bg-[#7B8584]',
    badgeClass: 'text-[#5C6665] dark:text-[#AAB4B3]',
  },
  branzowe: {
    label: 'Branżowe',
    color: '#8C7451',
    dotClass: 'bg-[#8C7451]',
    badgeClass: 'text-[#756042] dark:text-[#C8B28F]',
  },
  think_tank: {
    label: 'Analityczne',
    color: '#7D5A6B',
    dotClass: 'bg-[#7D5A6B]',
    badgeClass: 'text-[#6D4C5C] dark:text-[#CCA7B9]',
  },
};

const LEGACY_PROFILE_MAP: Record<string, EditorialProfile> = {
  agencja: 'branzowe',
  centrum: 'portal',
  liberalne: 'portal',
  konserwatywne: 'portal',
};

export function normalizeProfile(profile: string): EditorialProfile {
  if (profile in PROFILE_META) {
    return profile as EditorialProfile;
  }
  return LEGACY_PROFILE_MAP[profile] ?? 'portal';
}

export function getProfileMeta(profile: string): ProfileMeta {
  return PROFILE_META[normalizeProfile(profile)];
}

export const PROFILE_ORDER: EditorialProfile[] = [
  'dziennik',
  'nadawca',
  'portal',
  'branzowe',
  'think_tank',
];
