import type { NextConfig } from "next";

const configuredApi = process.env.CIVIC_API_ORIGIN?.trim().replace(/\/+$/, "");
const hostedOnVercel = process.env.VERCEL === "1" && process.env.VERCEL_ENV !== "development";
let api = configuredApi || "http://127.0.0.1:8000";
if (hostedOnVercel) {
  const origin = URL.canParse(api) ? new URL(api) : undefined;
  if (origin?.protocol !== "https:" || origin.username || origin.password ||
    origin.pathname !== "/" || origin.search || origin.hash ||
    ["localhost", "localhost.", "[::1]"].includes(origin.hostname) || origin.hostname.startsWith("127.")) {
    throw new Error("Set CIVIC_API_ORIGIN to the hosted CivicSetu API's HTTPS origin in the Vercel project settings.");
  }
  api = origin.origin;
}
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
