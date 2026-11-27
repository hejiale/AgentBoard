/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  corePlugins: {
    preflight: false,
  },
  theme: {
    extend: {
      colors: {
        ink: '#14211c',
        paper: '#f5f2e9',
        panel: '#fffdf7',
        line: '#e2dccd',
        accent: '#2c7a63',
        'accent-soft': '#e4efe9',
        amber: '#b8792f',
        danger: '#b04a3f',
        muted: '#5f6f68',
      },
      fontFamily: {
        sans: [
          'Segoe UI Variable Display',
          'Segoe UI',
          'Microsoft YaHei UI',
          'Microsoft YaHei',
          'system-ui',
          'sans-serif',
        ],
        mono: ['Cascadia Code', 'Cascadia Mono', 'Consolas', 'monospace'],
      },
      boxShadow: {
        card: '0 1px 0 rgba(20, 33, 28, 0.04), 0 12px 32px -24px rgba(20, 33, 28, 0.35)',
      },
    },
  },
  plugins: [],
};