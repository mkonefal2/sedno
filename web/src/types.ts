export type Category = 'Polska' | 'Świat' | 'Gospodarka' | 'Tech';

export type FilterCategory = 'Wszystkie' | Category;

export type EditorialProfile =
  | 'agencja'
  | 'centrum'
  | 'liberalne'
  | 'konserwatywne'
  | 'branzowe';

export type EditionMode = 'deterministic' | 'llm';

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
  why_it_matters: string | null;
  source_count: number;
  sources: SourceItem[];
}

export interface Edition {
  edition_date: string;
  generated_at: string;
  next_edition_at: string;
  mode: EditionMode;
  cards: Card[];
}

export const CATEGORIES: FilterCategory[] = [
  'Wszystkie',
  'Polska',
  'Świat',
  'Gospodarka',
  'Tech',
];

export const PROFILE_META: Record<
  EditorialProfile,
  { label: string; color: string; dotClass: string; badgeClass: string }
> = {
  agencja: {
    label: 'Agencja',
    color: '#2F5D50',
    dotClass: 'bg-profile-agencja',
    badgeClass:
      'text-profile-agencja bg-profile-agencja/10 dark:text-[#7EB9A8] dark:bg-[#5E9E8B]/15',
  },
  centrum: {
    label: 'Centrum',
    color: '#7B8C8D',
    dotClass: 'bg-profile-centrum',
    badgeClass:
      'text-[#556465] bg-profile-centrum/15 dark:text-[#AAB9BA] dark:bg-profile-centrum/20',
  },
  liberalne: {
    label: 'Liberalne',
    color: '#4A6FA5',
    dotClass: 'bg-profile-liberalne',
    badgeClass:
      'text-profile-liberalne bg-profile-liberalne/10 dark:text-[#8FB0DE] dark:bg-profile-liberalne/20',
  },
  konserwatywne: {
    label: 'Konserwatywne',
    color: '#9E5A4B',
    dotClass: 'bg-profile-konserwatywne',
    badgeClass:
      'text-profile-konserwatywne bg-profile-konserwatywne/10 dark:text-[#D99585] dark:bg-profile-konserwatywne/20',
  },
  branzowe: {
    label: 'Branżowe',
    color: '#9A7B4F',
    dotClass: 'bg-profile-branzowe',
    badgeClass:
      'text-[#7E633D] bg-profile-branzowe/12 dark:text-[#D4B483] dark:bg-profile-branzowe/20',
  },
};

export const PROFILE_ORDER: EditorialProfile[] = [
  'agencja',
  'centrum',
  'liberalne',
  'konserwatywne',
  'branzowe',
];
