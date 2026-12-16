/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        background: '#F6F8F6',
        foreground: '#202A23',
        card: '#FFFFFF',
        'card-foreground': '#202A23',
        popover: '#FFFFFF',
        'popover-foreground': '#202A23',
        primary: '#197A3B',
        'primary-foreground': '#FFFFFF',
        secondary: '#E3EFE7',
        'secondary-foreground': '#145545',
        muted: '#F1F6F3',
        'muted-foreground': '#536158',
        accent: '#FFF8E8',
        'accent-foreground': '#8A5200',
        destructive: '#B44230',
        'destructive-foreground': '#FFFFFF',
        border: '#DCE4DC',
        input: '#DCE4DC',
        ring: '#197A3B',
        hxy: {
          green: '#197A3B',
          deep: '#145545',
          soft: '#E3EFE7',
          ink: '#202A23',
          muted: '#536158',
          line: '#DCE4DC',
          gold: '#8A5200',
          'gold-soft': '#FFF8E8',
          danger: '#B44230',
          'danger-soft': '#FFF2F0',
          warn: '#AF6900',
          'warn-soft': '#FFF8E8',
          info: '#2F6B94',
          'info-soft': '#F0F6FB',
        },
      },
      fontFamily: {
        sans: ['"PingFang SC"', '"Microsoft YaHei"', '"Noto Sans SC"', 'system-ui', '-apple-system', 'sans-serif'],
      },
      borderRadius: {
        xl: '14px',
        '2xl': '18px',
        '3xl': '22px',
      },
      boxShadow: {
        card: '0 4px 16px rgba(23, 64, 52, 0.045)',
        float: '0 12px 36px rgba(15, 45, 36, 0.12)',
        phone: '0 32px 70px rgba(12, 36, 26, 0.20)',
      },
      keyframes: {
        'fade-up': {
          '0%': { opacity: '0', transform: 'translateY(8px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        'sheet-up': {
          '0%': { opacity: '0', transform: 'translateY(24px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        'soft-pulse': {
          '0%, 100%': { opacity: '1' },
          '50%': { opacity: '0.55' },
        },
      },
      animation: {
        'fade-up': 'fade-up 280ms cubic-bezier(0.22, 1, 0.36, 1) both',
        'sheet-up': 'sheet-up 260ms cubic-bezier(0.22, 1, 0.36, 1) both',
        'soft-pulse': 'soft-pulse 2.4s ease-in-out infinite',
      },
    },
  },
  plugins: [],
}
