/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        obsidian: {
          950: '#06070a',
          900: '#0b0d13',
          850: '#0f121a',
          800: '#141824',
          750: '#1a1f2e',
          700: '#22293d',
          600: '#2f3852',
        },
        gold: {
          100: '#fcf8eb',
          200: '#f5eccd',
          300: '#ead79e',
          400: '#dfc06e',
          500: '#c5a059',
          600: '#d4af37',
          700: '#a3802e',
          800: '#755b20',
          900: '#483814',
        },
        vellum: {
          50: '#faf8f5',
          100: '#f4f1ea',
          200: '#e7e2d6',
          300: '#d5cec0',
          400: '#b8afa0',
          500: '#948a7b',
          600: '#6f6658',
        },
        academic: {
          crimson: '#8a252c',
          emerald: '#1e5e49',
          sapphire: '#1f3d68',
          amber: '#8c591c',
        }
      },
      fontFamily: {
        serif: ['"Cinzel"', '"Playfair Display"', 'Georgia', 'Cambria', 'serif'],
        sans: ['"Inter"', 'system-ui', '-apple-system', 'sans-serif'],
        mono: ['"JetBrains Mono"', '"Fira Code"', 'ui-monospace', 'monospace'],
      },
      boxShadow: {
        'academic-sm': '0 2px 8px -2px rgba(0, 0, 0, 0.5), 0 0 0 1px rgba(197, 160, 89, 0.12)',
        'academic-md': '0 8px 24px -4px rgba(0, 0, 0, 0.6), 0 0 0 1px rgba(197, 160, 89, 0.18)',
        'academic-lg': '0 16px 36px -6px rgba(0, 0, 0, 0.7), 0 0 0 1px rgba(212, 175, 55, 0.25)',
        'gold-glow': '0 0 15px rgba(212, 175, 55, 0.2)',
      },
    },
  },
  plugins: [],
}
