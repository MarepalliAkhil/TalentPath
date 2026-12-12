import type { Config } from 'tailwindcss';
import plugin from 'tailwindcss/plugin';
import brand from '../shared/brand.json';

/*
 * Design tokens (docs/DESIGN.md). Every colour is a CSS variable so one class works in light mode, dark
 * mode and on a photo:
 *   --t-<name>  the theme value (brand.json in light mode, src/index.css `.dark` in dark mode);
 *   --c-<name>  what utilities read: the theme value, except text colours directly on a background
 *               photo, which `.on-photo` swaps for light ones (glass, inputs and badges switch back).
 * `white` is the surface colour (white, or deep navy in dark mode); `snow` is always white.
 */
const kebab = (key: string) => key.replace(/[A-Z]/g, (m) => `-${m.toLowerCase()}`);
const rgb = (hex: string) => {
  const n = parseInt(hex.slice(1), 16);
  return `${(n >> 16) & 255} ${(n >> 8) & 255} ${n & 255}`;
};

const palette: Record<string, string> = { ...brand.colors, white: '#FFFFFF', indigo: '#3B3F9E' };
const names = Object.keys(palette).map(kebab);
const colors = Object.fromEntries(names.map((name) => [name, `rgb(var(--c-${name}) / <alpha-value>)`]));
const themeVars = Object.fromEntries(Object.entries(palette).map(([key, hex]) => [`--t-${kebab(key)}`, rgb(hex)]));
const useVars = Object.fromEntries(names.map((name) => [`--c-${name}`, `var(--t-${name})`]));

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  // Code such as `!field.required` looks like the class `!field` to the scanner, which would make every
  // glass surface's text colour !important. Never generate it.
  blocklist: ['!field', '!glass', '!table'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: { ...colors, snow: '#FFFFFF', night: '#061824' },
      fontFamily: {
        sans: ['"Inter Variable"', 'Inter', '"Segoe UI Variable Text"', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        display: ['"Plus Jakarta Sans Variable"', '"Plus Jakarta Sans"', '"Inter Variable"', 'ui-sans-serif', 'system-ui', 'sans-serif'],
      },
      boxShadow: {
        card: '0 1px 2px rgb(8 14 28 / 0.08)',
        glass: '0 18px 48px -18px rgb(8 14 28 / 0.45), 0 2px 6px rgb(8 14 28 / 0.08)',
        lift: '0 24px 56px -20px rgb(8 14 28 / 0.55)',
        glow: '0 0 0 1px rgb(var(--c-primary) / 0.35), 0 12px 32px -12px rgb(var(--c-primary) / 0.55)',
        // The lime accent glow: primary buttons on hover, reached milestones (Prompt 13).
        'glow-lime': '0 0 0 1px rgb(var(--glow-lime) / 0.6), 0 10px 28px -8px rgb(var(--glow-lime) / 0.75)',
      },
      // Glass corners: 20 px for cards and panels (xl2), 12 px for controls (xl).
      borderRadius: { xl2: '1.25rem', xl: '0.75rem' },
      keyframes: {
        sheet: { from: { transform: 'translateY(16px)', opacity: '0' }, to: { transform: 'none', opacity: '1' } },
        menu: { from: { transform: 'translateY(-8px)', opacity: '0' }, to: { transform: 'none', opacity: '1' } },
        shimmer: { from: { transform: 'translateX(-100%)' }, to: { transform: 'translateX(100%)' } },
        float: { '0%, 100%': { transform: 'translateY(0)' }, '50%': { transform: 'translateY(-6px)' } },
        toast: { from: { transform: 'translateY(12px)', opacity: '0' }, to: { transform: 'none', opacity: '1' } },
        bob: { '0%, 100%': { transform: 'translateY(0)' }, '50%': { transform: 'translateY(-10px)' } },
        sparkle: {
          '0%': { transform: 'scale(0) rotate(0deg)', opacity: '0' },
          '40%': { transform: 'scale(1.15) rotate(25deg)', opacity: '1' },
          '100%': { transform: 'scale(1) rotate(45deg)', opacity: '0.9' },
        },
        pulse: { '0%, 100%': { transform: 'scale(1)', opacity: '0.55' }, '50%': { transform: 'scale(1.6)', opacity: '0' } },
      },
      animation: {
        shimmer: 'shimmer 1.6s ease-in-out infinite',
        float: 'float 4.5s ease-in-out infinite',
        toast: 'toast 0.28s ease-out both',
        bob: 'bob 7s ease-in-out infinite',
        sparkle: 'sparkle 0.9s ease-out both',
        ring: 'pulse 2.4s ease-out infinite',
      },
    },
  },
  plugins: [plugin(({ addBase }) => addBase({ ':root': { ...themeVars, ...useVars } }))],
} satisfies Config;
