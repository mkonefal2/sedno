/** @type {import('tailwindcss').Config} */
export default {
  darkMode: 'class',
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        serif: ['"Newsreader"', 'Georgia', '"Times New Roman"', 'serif'],
        sans: ['"Inter"', 'system-ui', '-apple-system', 'BlinkMacSystemFont', 'sans-serif'],
        mono: ['"IBM Plex Mono"', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'monospace'],
      },
      colors: {
        paper: {
          bg: '#F7F5F0',
          card: '#FFFFFF',
          border: '#E6E2D8',
          ink: '#1C1B19',
          muted: '#646059',
          accent: '#2F5D50',
          'accent-hover': '#244A40',
        },
        night: {
          bg: '#141413',
          card: '#1C1C1A',
          border: '#2C2B28',
          ink: '#EAE6DF',
          muted: '#9B968D',
          accent: '#5E9E8B',
        },
        profile: {
          agencja: '#2F5D50',
          centrum: '#7B8C8D',
          liberalne: '#4A6FA5',
          konserwatywne: '#9E5A4B',
          branzowe: '#9A7B4F',
        },
      },
    },
  },
  plugins: [],
};
