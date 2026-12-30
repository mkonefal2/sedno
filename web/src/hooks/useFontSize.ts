import { useEffect, useState } from 'react';

export type FontSize = 'normal' | 'large';

const STORAGE_KEY = 'sedno_font_size';

export function useFontSize() {
  const [fontSize, setFontSize] = useState<FontSize>(() => {
    try {
      const saved = window.localStorage.getItem(STORAGE_KEY);
      return saved === 'large' ? 'large' : 'normal';
    } catch {
      return 'normal';
    }
  });

  useEffect(() => {
    const root = document.documentElement;
    if (fontSize === 'large') {
      root.classList.add('sedno-large');
    } else {
      root.classList.remove('sedno-large');
    }

    try {
      window.localStorage.setItem(STORAGE_KEY, fontSize);
    } catch {
      // Ignore storage errors (e.g. private browsing restrictions).
    }
  }, [fontSize]);

  const toggleFontSize = () => {
    setFontSize((prev) => (prev === 'normal' ? 'large' : 'normal'));
  };

  return { fontSize, toggleFontSize };
}
