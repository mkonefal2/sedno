import { Card } from '../types';

const WORDS_PER_MINUTE = 190;

function countWords(text: string): number {
  const trimmed = text.trim();
  if (!trimmed) return 0;
  return trimmed.split(/\s+/).length;
}

export function estimateCardReadingSeconds(card: Card): number {
  const words =
    countWords(card.title) +
    countWords(card.what_happened) +
    (card.why_it_matters ? countWords(card.why_it_matters) : 0);

  const seconds = Math.round((words / WORDS_PER_MINUTE) * 60);
  return Math.max(15, seconds);
}

export function formatReadingSeconds(seconds: number): string {
  if (seconds < 60) {
    return `~${seconds} s`;
  }
  const mins = Math.max(1, Math.round(seconds / 60));
  return `~${mins} min`;
}

export function estimateBriefReadingMinutes(cards: Card[]): number {
  if (cards.length === 0) return 0;
  const totalSeconds = cards.reduce(
    (sum, card) => sum + estimateCardReadingSeconds(card),
    0
  );
  return Math.max(1, Math.ceil(totalSeconds / 60));
}
