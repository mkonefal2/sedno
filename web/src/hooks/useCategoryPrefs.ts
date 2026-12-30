import { useCallback, useEffect, useState } from 'react';
import { Category } from '../types';

export interface CategoryPrefs {
  order: Category[];
  enabled: Record<Category, boolean>;
}

const STORAGE_KEY = 'sedno_category_prefs';

export const DEFAULT_CATEGORY_ORDER: Category[] = [
  'Polska',
  'Świat',
  'Gospodarka',
  'Tech',
];

const DEFAULT_PREFS: CategoryPrefs = {
  order: [...DEFAULT_CATEGORY_ORDER],
  enabled: {
    Polska: true,
    Świat: true,
    Gospodarka: true,
    Tech: true,
  },
};

function isValidCategory(value: unknown): value is Category {
  return (
    typeof value === 'string' &&
    (DEFAULT_CATEGORY_ORDER as string[]).includes(value)
  );
}

function loadPrefs(): CategoryPrefs {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_PREFS;
    const parsed = JSON.parse(raw) as Partial<CategoryPrefs>;

    const savedOrder = Array.isArray(parsed.order)
      ? parsed.order.filter(isValidCategory)
      : [];
    const dedupedOrder: Category[] = [];
    for (const cat of [...savedOrder, ...DEFAULT_CATEGORY_ORDER]) {
      if (!dedupedOrder.includes(cat)) {
        dedupedOrder.push(cat);
      }
    }

    const enabled: Record<Category, boolean> = { ...DEFAULT_PREFS.enabled };
    if (parsed.enabled && typeof parsed.enabled === 'object') {
      for (const cat of DEFAULT_CATEGORY_ORDER) {
        if (typeof parsed.enabled[cat] === 'boolean') {
          enabled[cat] = parsed.enabled[cat];
        }
      }
    }

    // Never allow all categories to be disabled.
    const anyEnabled = DEFAULT_CATEGORY_ORDER.some((cat) => enabled[cat]);
    if (!anyEnabled) {
      return { order: dedupedOrder, enabled: { ...DEFAULT_PREFS.enabled } };
    }

    return { order: dedupedOrder, enabled };
  } catch {
    return DEFAULT_PREFS;
  }
}

export function useCategoryPrefs() {
  const [prefs, setPrefs] = useState<CategoryPrefs>(loadPrefs);

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs));
    } catch {
      // Ignore storage access errors.
    }
  }, [prefs]);

  const toggleCategory = useCallback((category: Category) => {
    setPrefs((prev) => {
      const enabledCount = DEFAULT_CATEGORY_ORDER.filter(
        (c) => prev.enabled[c]
      ).length;
      const nextValue = !prev.enabled[category];
      if (!nextValue && enabledCount <= 1) {
        return prev;
      }
      return {
        ...prev,
        enabled: {
          ...prev.enabled,
          [category]: nextValue,
        },
      };
    });
  }, []);

  const moveCategory = useCallback(
    (category: Category, direction: 'up' | 'down') => {
      setPrefs((prev) => {
        const index = prev.order.indexOf(category);
        if (index === -1) return prev;
        const target = direction === 'up' ? index - 1 : index + 1;
        if (target < 0 || target >= prev.order.length) return prev;

        const nextOrder = [...prev.order];
        [nextOrder[index], nextOrder[target]] = [
          nextOrder[target],
          nextOrder[index],
        ];
        return {
          ...prev,
          order: nextOrder,
        };
      });
    },
    []
  );

  const resetPrefs = useCallback(() => {
    setPrefs({
      order: [...DEFAULT_CATEGORY_ORDER],
      enabled: { ...DEFAULT_PREFS.enabled },
    });
  }, []);

  return { prefs, toggleCategory, moveCategory, resetPrefs };
}
