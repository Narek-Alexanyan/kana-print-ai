import type { NextConfig } from "next";
import createNextIntlPlugin from "next-intl/plugin";

// The demo engine API (services/engine-api). Uploads go /api/* -> engine through rewrites; next-intl's proxy
// skips /api, so the 10 MB proxy body limit does not apply to uploads.
const ENGINE_URL = process.env.ENGINE_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  reactCompiler: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${ENGINE_URL}/api/:path*` }];
  },
};

const withNextIntl = createNextIntlPlugin("./src/i18n/request.ts");
export default withNextIntl(nextConfig);
