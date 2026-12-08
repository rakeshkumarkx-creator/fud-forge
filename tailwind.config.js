/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./app/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      fontFamily: { mono: ['JetBrains Mono','monospace'], display: ['Geist','sans-serif'] },
      colors: {
        neon: { DEFAULT: '#00FF88', dim: '#00CC6A' },
        cyber: { bg: '#050A06', panel: '#0A1410', border: '#1A3328' }
      },
      animation: { 'pulse-slow': 'pulse 3s cubic-bezier(0.4,0,0.6,1) infinite' }
    }
  },
  plugins: [],
}
