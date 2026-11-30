import type { Config } from "tailwindcss";
export default {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        night: { 950: "#08090B", 900: "#0D0F12", 850: "#121418", 800: "#171A1F", 700: "#20242B", 600: "#2C313A" },
        sand: { 50: "#FBF7F0", 100: "#F3EADB", 200: "#E6D5B8", 300: "#D4B98F" },
        ember: { 300: "#FCD34D", 400: "#F5B544", 500: "#E8992F", 600: "#C97A1A" },
        // legacy names kept so older class names still resolve
        brand: { 50: "rgba(245,181,68,0.08)", 100: "rgba(245,181,68,0.18)", 500: "#F5B544", 600: "#E8992F", 700: "#F5B544" },
        ink: { 900: "#F4EFE6", 700: "rgba(244,239,230,0.78)", 500: "rgba(244,239,230,0.5)", 300: "rgba(244,239,230,0.25)", 100: "rgba(255,255,255,0.08)" },
      },
      fontFamily: {
        sans: ["var(--font-sans)", "ui-sans-serif", "system-ui", "Segoe UI", "Roboto", "Arial"],
        display: ["var(--font-display)", "Georgia", "serif"],
      },
      keyframes: {
        rise: { "0%": { opacity: "0", transform: "translateY(14px)" }, "100%": { opacity: "1", transform: "none" } },
        shimmer: { "0%": { backgroundPosition: "-200% 0" }, "100%": { backgroundPosition: "200% 0" } },
      },
      animation: {
        rise: "rise .7s cubic-bezier(.2,.7,.2,1) both",
        shimmer: "shimmer 2.2s linear infinite",
      },
    },
  },
  plugins: [],
} satisfies Config;
