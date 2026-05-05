import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: ["class", "[data-theme='dark']"],
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // 蓝象 AI 极光色板
        "bg-void": "var(--bg-void)",
        "bg-near": "var(--bg-near)",
        "bg-card": "var(--bg-card)",
        "bg-elev": "var(--bg-elev)",
        "text-primary": "var(--text-primary)",
        "text-secondary": "var(--text-secondary)",
        "text-tertiary": "var(--text-tertiary)",
        "text-faint": "var(--text-faint)",
        cyan: { DEFAULT: "#4DD6FF", deep: "#1A8FB8" },
        violet: { DEFAULT: "#8B5CF6", deep: "#6D28D9" },
        magenta: "#E879F9",
        emerald: "#34D399",
        amber: "#FBBF24",
        rose: "#FB7185",
      },
      fontFamily: {
        display: ["Space Grotesk", "Noto Serif SC", "sans-serif"],
        serif: ["Noto Serif SC", "serif"],
        mono: ["JetBrains Mono", "SF Mono", "monospace"],
        sans: ["Inter", "PingFang SC", "sans-serif"],
      },
      backgroundImage: {
        "grad-aurora": "linear-gradient(135deg, #4DD6FF 0%, #8B5CF6 100%)",
        "grad-hero": "linear-gradient(135deg, #4DD6FF 0%, #8B5CF6 50%, #E879F9 100%)",
      },
      boxShadow: {
        "glow-cyan": "0 0 40px rgba(77,214,255,0.35)",
        "glow-violet": "0 0 40px rgba(139,92,246,0.35)",
        "glow-emerald": "0 0 24px rgba(52,211,153,0.30)",
        "glow-rose": "0 0 24px rgba(251,113,133,0.30)",
      },
    },
  },
  plugins: [],
};

export default config;
