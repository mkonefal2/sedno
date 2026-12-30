import { useCallback, useEffect, useState } from 'react';

function storageKeyForEdition(editionDate: string): string {
  return `sedno_read_${editionDate}`;
}

function loadReadIds(editionDate: string | null): Set<string> {
  if (!editionDate) return new Set();
  try {
    const raw = window.localStorage.getItem(storageKeyForEdition(editionDate));
    if (!raw) return new Set();
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed)) {
      return new Set(parsed.filter((item): item is string => typeof item === 'string'));
    }
  } catch {
    // Ignore storage access errors.
  }
  return new Set();
}

export function useReadItems(editionDate: string | null) {
  const [readIds, setReadIds] = useState<Set<string>>(() =>
    loadReadIds(editionDate)
  );

  useEffect(() => {
    setReadIds(loadReadIds(editionDate));
  }, [editionDate]);

  const persist = useCallback(
    (next: Set<string>) => {
      if (!editionDate) return;
      try {
        window.localStorage.setItem(
          storageKeyForEdition(editionDate),
          JSON.stringify(Array.from(next))
        );
      } catch {
        // Ignore storage access errors.
      }
    },
    [editionDate]
  );

  const toggleRead = useCallback(
    (cardId: string) => {
      setReadIds((prev) => {
        const next = new Set(prev);
        if (next.has(cardId)) {
          next.delete(cardId);
        } else {
          next.add(cardId);
        }
        persist(next);
        return next;
      });
    },
    [persist]
  );

  const markRead = useCallback(
    (cardId: string) => {
      setReadIds((prev) => {
        if (prev.has(cardId)) return prev;
        const next = new Set(prev);
        next.add(cardId);
        persist(next);
        return next;
      });
    },
    [persist]
  );

  return { readIds, toggleRead, markRead };
}
