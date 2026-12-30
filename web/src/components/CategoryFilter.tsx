import { Category, FilterCategory } from '../types';

interface CategoryFilterProps {
  selected: FilterCategory;
  orderedEnabledCategories: Category[];
  counts: Record<FilterCategory, number>;
  onSelect: (category: FilterCategory) => void;
}

export function CategoryFilter({
  selected,
  orderedEnabledCategories,
  counts,
  onSelect,
}: CategoryFilterProps) {
  const pills: FilterCategory[] = ['Wszystkie', ...orderedEnabledCategories];

  return (
    <nav className="py-1" aria-label="Filtr kategorii">
      <div className="flex items-center gap-1.5 overflow-x-auto no-scrollbar">
        {pills.map((category) => {
          const isActive = selected === category;
          const count = counts[category] ?? 0;
          const isDisabled = category !== 'Wszystkie' && count === 0;

          return (
            <button
              key={category}
              type="button"
              disabled={isDisabled}
              onClick={() => onSelect(category)}
              className={[
                'shrink-0 inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-xs font-medium transition-colors border focus:outline-none focus-visible:ring-2 focus-visible:ring-paper-accent',
                isActive
                  ? 'bg-paper-ink text-paper-bg border-paper-ink dark:bg-night-ink dark:text-night-bg dark:border-night-ink'
                  : 'bg-paper-card/70 text-paper-muted border-paper-border hover:border-paper-muted/50 hover:text-paper-ink dark:bg-night-card/70 dark:text-night-muted dark:border-night-border dark:hover:border-night-muted/50 dark:hover:text-night-ink',
                isDisabled ? 'opacity-40 cursor-not-allowed' : '',
              ].join(' ')}
            >
              <span>{category}</span>
              <span
                className={[
                  'text-[10px] tabular-nums',
                  isActive
                    ? 'text-paper-bg/75 dark:text-night-bg/70'
                    : 'text-paper-muted/75 dark:text-night-muted/75',
                ].join(' ')}
              >
                {count}
              </span>
            </button>
          );
        })}
      </div>
    </nav>
  );
}
