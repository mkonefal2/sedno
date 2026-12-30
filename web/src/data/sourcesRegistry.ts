import { Category, EditorialProfile } from '../types';

export interface RegisteredSource {
  name: string;
  category: Category;
  profile: EditorialProfile;
  url: string;
}

export const SOURCES_REGISTRY: RegisteredSource[] = [
  // Polska
  { name: 'Rzeczpospolita', category: 'Polska', profile: 'centrum', url: 'https://www.rp.pl' },
  { name: 'RMF24 — Fakty', category: 'Polska', profile: 'centrum', url: 'https://www.rmf24.pl' },
  { name: 'Polsat News — Polska', category: 'Polska', profile: 'centrum', url: 'https://www.polsatnews.pl' },
  { name: 'OKO.press', category: 'Polska', profile: 'liberalne', url: 'https://oko.press' },
  { name: 'TVN24 — Polska', category: 'Polska', profile: 'liberalne', url: 'https://tvn24.pl' },
  { name: 'Niezależna.pl', category: 'Polska', profile: 'konserwatywne', url: 'https://niezalezna.pl' },
  { name: 'Do Rzeczy', category: 'Polska', profile: 'konserwatywne', url: 'https://dorzeczy.pl' },

  // Świat
  { name: 'Deutsche Welle', category: 'Świat', profile: 'agencja', url: 'https://www.dw.com/pl' },
  { name: 'RMF24 — Świat', category: 'Świat', profile: 'centrum', url: 'https://www.rmf24.pl' },
  { name: 'Polsat News — Świat', category: 'Świat', profile: 'centrum', url: 'https://www.polsatnews.pl' },
  { name: 'TVN24 — Świat', category: 'Świat', profile: 'liberalne', url: 'https://tvn24.pl' },

  // Gospodarka
  { name: 'Bankier.pl', category: 'Gospodarka', profile: 'branzowe', url: 'https://www.bankier.pl' },
  { name: 'Money.pl', category: 'Gospodarka', profile: 'centrum', url: 'https://www.money.pl' },
  { name: 'Puls Biznesu', category: 'Gospodarka', profile: 'branzowe', url: 'https://www.pb.pl' },
  {
    name: 'Business Insider Polska',
    category: 'Gospodarka',
    profile: 'centrum',
    url: 'https://businessinsider.com.pl',
  },

  // Tech
  { name: 'Sekurak', category: 'Tech', profile: 'branzowe', url: 'https://sekurak.pl' },
  { name: "Spider's Web", category: 'Tech', profile: 'branzowe', url: 'https://spidersweb.pl' },
  { name: 'Chip.pl', category: 'Tech', profile: 'branzowe', url: 'https://www.chip.pl' },
];
