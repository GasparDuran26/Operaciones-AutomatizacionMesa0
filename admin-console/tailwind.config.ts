import type { Config } from "tailwindcss";

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#14171C",
        panel: "#1C2128",
        line: "#2A2F38",
        paper: "#E7E9EC",
        muted: "#8B93A1",
        signal: "#4FB8AE",
        pending: "#E8A33D",
        danger: "#D96C5F",
      },
      fontFamily: {
        sans: ["'IBM Plex Sans'", "system-ui", "sans-serif"],
        mono: ["'IBM Plex Mono'", "ui-monospace", "monospace"],
      },
    },
  },
  plugins: [],
} satisfies Config;
