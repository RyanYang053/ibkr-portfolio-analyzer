import path from "node:path";
import type { NextConfig } from "next";

const development = process.env.NODE_ENV === "development";

// The UI is a set of static files served by the Python app, the desktop shell or GitHub Pages.
const config: NextConfig = {
  basePath: process.env.NEXT_PUBLIC_BASE_PATH || undefined,
  trailingSlash: true,
  images: { unoptimized: true },
  outputFileTracingRoot: path.join(__dirname, "../.."),
  ...(development
    ? {
        // `npm run web:dev` next to a running `python start.py --demo`.
        async rewrites() {
          const api = process.env.API_URL ?? "http://127.0.0.1:8321/api";
          return [{ source: "/api/:path*", destination: `${api}/:path*` }];
        },
        skipTrailingSlashRedirect: true,
      }
    : { output: "export" }),
};

export default config;
