/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        pitch: {
          950: '#070C17',
          900: '#0B1222',
          850: '#0F182D',
          800: '#13203A',
          700: '#1E2F50',
          600: '#2A3E66',
        },
        emerald: {
          450: '#22C58B',
        },
      },
      fontFamily: {
        sans: ['Inter', 'ui-sans-serif', 'system-ui', '-apple-system', 'Segoe UI', 'Roboto', 'sans-serif'],
      },
    },
  },
  plugins: [],
};
