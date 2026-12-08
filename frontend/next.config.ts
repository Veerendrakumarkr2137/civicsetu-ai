import type { NextConfig } from "next";

const api = process.env.CIVIC_API_ORIGIN ?? "http://127.0.0.1:8000";
const config: NextConfig = {
  distDir: process.env.CIVIC_NEXT_OUTPUT_DIRECTORY ?? ".next",
  poweredByHeader: false,
  devIndicators: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${api}/api/:path*` }];
  },
  async headers() {
    return [{ source: "/:path*", headers: [
      { key: "X-Frame-Options", value: "DENY" },
      { key: "X-Content-Type-Options", value: "nosniff" },
      { key: "Referrer-Policy", value: "same-origin" },
      { key: "Permissions-Policy", value: "camera=(self), microphone=(self), geolocation=(self)" },
    ] }];
  },
};

export default config;
