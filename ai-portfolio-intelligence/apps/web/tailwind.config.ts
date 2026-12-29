import type { Config } from "tailwindcss";

const token = (name: string) => `rgb(var(--${name}) / <alpha-value>)`;

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        page: token("page"),
        card: token("card"),
        sunken: token("sunken"),
        ink: token("ink"),
        muted: token("muted"),
        line: token("line"),
        accent: token("accent"),
        button: token("button"),
        link: token("link"),
        up: token("up"),
        down: token("down"),
        warn: token("warn"),
      },
      fontFamily: { sans: ["system-ui", "-apple-system", "Segoe UI", "PingFang SC", "Microsoft YaHei", "sans-serif"] },
      boxShadow: { pop: "0 12px 40px rgb(0 0 0 / .18), 0 2px 6px rgb(0 0 0 / .08)" },
    },
  },
  plugins: [],
};

export default config;
