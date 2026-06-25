import type { Config } from "tailwindcss";

export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Plus Jakarta Sans"', "Inter", "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ['"JetBrains Mono"', "ui-monospace", "monospace"],
      },
      colors: {
        bg: "rgb(var(--bg) / <alpha-value>)",
        surface: "rgb(var(--surface) / <alpha-value>)",
        elevated: "rgb(var(--elevated) / <alpha-value>)",
        border: "rgb(var(--border) / <alpha-value>)",
        fg: "rgb(var(--fg) / <alpha-value>)",
        muted: "rgb(var(--muted) / <alpha-value>)",
        brand: {
          DEFAULT: "rgb(var(--brand) / <alpha-value>)",
          soft: "rgb(var(--brand-soft) / <alpha-value>)",
          2: "rgb(var(--brand-2) / <alpha-value>)",
        },
        accent: "rgb(var(--accent) / <alpha-value>)",
        ok: "rgb(var(--ok) / <alpha-value>)",
        warn: "rgb(var(--warn) / <alpha-value>)",
        danger: "rgb(var(--danger) / <alpha-value>)",
        // Domain-semantic node colors (data-meaningful, theme-independent)
        problem: "#dc3545",
        subproblem: "#fd7e14",
        solution: "#198754",
        root: "#6c757d",
      },
      boxShadow: {
        glow: "0 0 0 1px rgb(var(--brand) / 0.25), 0 8px 40px -8px rgb(var(--brand) / 0.45)",
        "glow-2": "0 0 0 1px rgb(var(--brand-2) / 0.25), 0 8px 40px -8px rgb(var(--brand-2) / 0.45)",
        card: "0 1px 0 0 rgb(255 255 255 / 0.04) inset, 0 12px 40px -16px rgb(0 0 0 / 0.6)",
        "card-hover": "0 1px 0 0 rgb(255 255 255 / 0.06) inset, 0 24px 60px -24px rgb(0 0 0 / 0.7)",
      },
      keyframes: {
        shimmer: { "100%": { transform: "translateX(100%)" } },
        float: {
          "0%,100%": { transform: "translateY(0)" },
          "50%": { transform: "translateY(-6px)" },
        },
        "pulse-ring": {
          "0%": { boxShadow: "0 0 0 0 rgb(var(--brand) / 0.5)" },
          "70%": { boxShadow: "0 0 0 12px rgb(var(--brand) / 0)" },
          "100%": { boxShadow: "0 0 0 0 rgb(var(--brand) / 0)" },
        },
        pulseGlow: {
          "0%,100%": { opacity: "0.7", transform: "scale(1)", boxShadow: "0 0 0px rgb(96 165 250 / 0)" },
          "50%": { opacity: "1", transform: "scale(1.06)", boxShadow: "0 0 28px rgb(96 165 250 / 0.35)" },
        },
        fadeSlideUp: {
          from: { opacity: "0", transform: "translateY(18px) scale(0.98)" },
          to: { opacity: "1", transform: "translateY(0) scale(1)" },
        },
        floatNode: {
          "0%,100%": { transform: "translateY(0)" },
          "50%": { transform: "translateY(-12px)" },
        },
        livePulse: {
          "0%,100%": { opacity: "1", transform: "scale(1)" },
          "50%": { opacity: "0.45", transform: "scale(1.12)" },
        },
        gridMove: {
          "0%": { backgroundPosition: "0px 0px" },
          "100%": { backgroundPosition: "64px 64px" },
        },
        floatingOrb: {
          "0%,100%": { transform: "translateY(0)" },
          "50%": { transform: "translateY(-24px)" },
        },
        glowSweep: {
          "0%": { transform: "translateX(-130%)" },
          "100%": { transform: "translateX(230%)" },
        },
        aurora: {
          "0%,100%": { transform: "translate3d(0,0,0) rotate(0deg)", opacity: "0.55" },
          "50%": { transform: "translate3d(3%,-3%,0) rotate(8deg)", opacity: "0.8" },
        },
        scanline: {
          "0%": { transform: "translateY(-100%)" },
          "100%": { transform: "translateY(100%)" },
        },
      },
      animation: {
        shimmer: "shimmer 1.6s infinite",
        float: "float 6s ease-in-out infinite",
        "pulse-ring": "pulse-ring 2s infinite",
        "pulse-glow": "pulseGlow 3s ease-in-out infinite",
        "fade-slide-up": "fadeSlideUp 0.5s cubic-bezier(0.16,1,0.3,1) both",
        "float-node": "floatNode 4s ease-in-out infinite",
        "live-pulse": "livePulse 2s ease-in-out infinite",
        "grid-move": "gridMove 24s linear infinite",
        "floating-orb": "floatingOrb 12s ease-in-out infinite",
        "glow-sweep": "glowSweep 1.1s ease",
        aurora: "aurora 18s ease-in-out infinite",
        scanline: "scanline 6s linear infinite",
      },
    },
  },
  plugins: [],
} satisfies Config;
