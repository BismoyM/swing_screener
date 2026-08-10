/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        bg: { primary: '#0D0D1A', secondary: '#13131F', glass: 'rgba(255,255,255,0.03)' },
        text: { primary: '#F0F0F8', secondary: '#8A8AA8', muted: '#4A4A6A' },
        border: 'rgba(255,255,255,0.06)',
        gain: '#00D4AA',
        loss: '#FF4757',
        warn: '#FFB547',
        accent: '#7C6EFA',
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
        mono: ['JetBrains Mono', 'Fira Code', 'monospace'],
      }
    }
  },
  plugins: []
}
