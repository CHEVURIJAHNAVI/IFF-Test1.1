/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        mono: ['ui-monospace', 'SFMono-Regular', 'Menlo', 'Monaco', 'Consolas', 'monospace'],
      },
      colors: {
        // Existing shell and other personas use these compatibility names.
        navy: { DEFAULT: '#711C3A', hover: '#59142C', sidebar: '#711C3A', 2: '#8D4961', active: 'rgba(255,255,255,0.16)' },
        teal: { DEFAULT: '#711C3A', dark: '#59142C', bg: '#F8F4F5', border: '#E3D1D8', accent: '#F5E4EA' },
        amber: {
          DEFAULT: '#D97706',
          bg: '#FFFBEB',
          border: '#FDE68A',
          dark: '#92400E',
        },
        danger: {
          DEFAULT: '#DC2626',
          bg: '#FEF2F2',
          border: '#FECACA',
          dark: '#991B1B',
        },
        ok: {
          DEFAULT: '#15803D',
          bg: '#ECFDF5',
          border: '#BBF7D0',
        },
        canvas: '#FFFFFF',
        line: '#E3D1D8',
        ink: '#222222',
        muted: '#666666',
        subtle: '#FAF9FA',
        wine: { DEFAULT: '#711C3A', hover: '#59142C', mid: '#8D4961', soft: '#AA7689', pale: '#C6A4B0' },
        rosewash: '#F8F4F5',
        roseedge: '#E3D1D8',
      },
    },
  },
  plugins: [],
};
