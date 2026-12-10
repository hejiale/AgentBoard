/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  corePlugins: {
    preflight: false,
  },
  theme: {
    extend: {
      colors: {
        ink: '#e6efe9',
        paper: '#0d1210',
        panel: '#141b17',
        shell: '#080e0b',
        line: '#263029',
        accent: '#57bf9c',
        'accent-soft': '#17322a',
        amber: '#d99a4e',
        danger: '#e07364',
        muted: '#93a49c',
        wash: 'rgba(255, 255, 255, 0.045)',
        'wash-strong': 'rgba(255, 255, 255, 0.08)',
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
        card: 'inset 0 1px 0 rgba(255, 255, 255, 0.03), 0 18px 40px -32px rgba(0, 0, 0, 0.9)',
      },
    },
  },
  plugins: [],
};