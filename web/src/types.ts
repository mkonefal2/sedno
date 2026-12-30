export type Category = 'Polska' | 'Świat' | 'Gospodarka' | 'Tech';

export type EditorialProfile =
  | 'agencja'
  | 'centrum'
  | 'liberalne'
  | 'konserwatywne'
  | 'branzowe';

export type SourceTier = 1 | 2 | 3;

export interface SourceItem {
  name: string;
  profile: EditorialProfile;
  original_title: string;
  url: string;
}

export interface Card {
  id: string;
  category: Category;
  title: string;
  what_happened: string;
  source_count: number;
  sources: SourceItem[];
}

export interface AnalysisItem {
  id: string;
  category: Category;
  title: string;
  what_happened: string;
  source_name: string;
  profile: EditorialProfile;
  tier: SourceTier;
  url: string;
  published_at: string;
}

export interface Edition {
  edition_date: string;
  generated_at: string;
  next_edition_at: string;
  mode?: 'deterministic';
  cards: Card[];
  analyses?: AnalysisItem[];
}

export const PROFILE_META: Record<
  EditorialProfile,
  { label: string; color: string; dotClass: string; badgeClass: string }
> = {
  agencja: {
    label: 'Agencja',
    color: '#2F5D50',
    dotClass: 'bg-[#2F5D50]',
    badgeClass: 'text-[#2F5D50] dark:text-[#7EB9A8]',
  },
  centrum: {
    label: 'Centrum',
    color: '#7B8584',
    dotClass: 'bg-[#7B8584]',
    badgeClass: 'text-[#5C6665] dark:text-[#AAB4B3]',
  },
  liberalne: {
    label: 'Liberalne',
    color: '#526A85',
    dotClass: 'bg-[#526A85]',
    badgeClass: 'text-[#475E78] dark:text-[#96AFCB]',
  },
  konserwatywne: {
    label: 'Konserwatywne',
    color: '#8E5B50',
    dotClass: 'bg-[#8E5B50]',
    badgeClass: 'text-[#7D4E44] dark:text-[#CFA095]',
  },
  branzowe: {
    label: 'Branżowe',
    color: '#8C7451',
    dotClass: 'bg-[#8C7451]',
    badgeClass: 'text-[#756042] dark:text-[#C8B28F]',
  },
};

export const PROFILE_ORDER: EditorialProfile[] = [
  'agencja',
  'centrum',
  'liberalne',
  'konserwatywne',
  'branzowe',
];
