import type { Config } from "tailwindcss";

export default {
  content: [
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
    "./components/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        ink: "#17231d",
        leaf: {
          50: "#f2f8f4",
          100: "#dfede3",
          500: "#3f7d58",
          600: "#316747",
          700: "#28533a"
        }
      },
      boxShadow: {
        card: "0 1px 2px rgba(15, 42, 28, 0.05), 0 10px 30px rgba(15, 42, 28, 0.05)"
      }
    },
  },
  plugins: [],
} satisfies Config;

