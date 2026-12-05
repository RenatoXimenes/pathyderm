/** @type {import('tailwindcss').Config} */

/*
 * Minimal design system
 * ---------------------
 * One neutral scale + one accent + three muted semantic colors.
 * Every legacy Tailwind palette used across the codebase is mapped onto
 * these few scales, so the whole UI shares a single restrained palette
 * without touching component logic.
 */

// Neutral (cool gray) — backgrounds, text, borders
const neutral = {
  50: '#fafafa',
  100: '#f4f4f5',
  200: '#e4e4e7',
  300: '#d4d4d8',
  400: '#a1a1aa',
  500: '#71717a',
  600: '#52525b',
  700: '#3f3f46',
  800: '#27272a',
  900: '#18181b',
  950: '#0f0f11',
};

// Accent (single calm blue) — primary actions, focus, selection
const accent = {
  50: '#f0f5ff',
  100: '#e0eaff',
  200: '#c7d7fe',
  300: '#a4bcfd',
  400: '#7896f8',
  500: '#4f6ef2',
  600: '#3b55e0',
  700: '#3044c4',
  800: '#2a3a9c',
  900: '#28367b',
  950: '#1a2148',
};

// Semantic — used sparingly for status only
const danger = {
  50: '#fdf3f3',
  100: '#fbe5e5',
  200: '#f7cfcf',
  300: '#f0adad',
  400: '#e57d7d',
  500: '#d75656',
  600: '#c23d3d',
  700: '#a23131',
  800: '#862c2c',
  900: '#702929',
  950: '#3d1212',
};

const success = {
  50: '#f2f8f5',
  100: '#e0efe7',
  200: '#c3dfd1',
  300: '#99c7b1',
  400: '#68a98b',
  500: '#478d6e',
  600: '#357257',
  700: '#2c5c48',
  800: '#264a3b',
  900: '#203d31',
  950: '#10221b',
};

const warning = {
  50: '#fcf8f0',
  100: '#f8eedb',
  200: '#f0dbb4',
  300: '#e6c283',
  400: '#dba356',
  500: '#d28a38',
  600: '#bb6f2d',
  700: '#9b5527',
  800: '#7e4526',
  900: '#673a22',
  950: '#381c0f',
};

module.exports = {
  content: [
    "./src/**/*.{js,jsx,ts,tsx}",
  ],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        // Neutrals
        slate: neutral,
        gray: neutral,
        zinc: neutral,
        neutral: neutral,
        stone: neutral,
        judicial: neutral,
        // Single accent (all decorative hues collapse into it)
        accent,
        blue: accent,
        indigo: accent,
        violet: accent,
        purple: accent,
        sky: accent,
        cyan: accent,
        fuchsia: accent,
        pink: accent,
        // Semantic
        red: danger,
        rose: danger,
        green: success,
        emerald: success,
        teal: success,
        lime: success,
        amber: warning,
        yellow: warning,
        orange: warning,
      },
      fontFamily: {
        sans: ['Inter', 'ui-sans-serif', 'system-ui', '-apple-system', 'BlinkMacSystemFont', '"Segoe UI"', 'Roboto', '"Helvetica Neue"', 'Arial', 'sans-serif'],
        // Serif headings removed for a single, consistent typeface
        serif: ['Inter', 'ui-sans-serif', 'system-ui', '-apple-system', 'BlinkMacSystemFont', '"Segoe UI"', 'Roboto', 'sans-serif'],
      },
      // Flat surfaces: borders instead of shadows; only overlays get a soft lift
      boxShadow: {
        sm: 'none',
        DEFAULT: 'none',
        md: '0 2px 8px -2px rgb(0 0 0 / 0.06)',
        lg: '0 8px 24px -8px rgb(0 0 0 / 0.12)',
        xl: '0 12px 32px -12px rgb(0 0 0 / 0.16)',
        '2xl': '0 16px 40px -16px rgb(0 0 0 / 0.20)',
        inner: 'none',
        none: 'none',
      },
      dropShadow: {
        sm: '0 0 #0000',
        DEFAULT: '0 0 #0000',
        md: '0 0 #0000',
        lg: '0 0 #0000',
        xl: '0 0 #0000',
        '2xl': '0 0 #0000',
      },
      // One consistent radius family
      borderRadius: {
        sm: '4px',
        DEFAULT: '6px',
        md: '6px',
        lg: '8px',
        xl: '10px',
        '2xl': '12px',
        '3xl': '14px',
      },
      keyframes: {
        shimmer: {
          '0%': { transform: 'translateX(-100%)' },
          '100%': { transform: 'translateX(100%)' },
        },
      },
      animation: {
        shimmer: 'shimmer 2s infinite',
      },
    },
  },
  plugins: [
    require('@tailwindcss/typography'),
  ],
}
