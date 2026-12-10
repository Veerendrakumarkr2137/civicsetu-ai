import { defineConfig, devices } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { resolve } from "node:path";

const root = resolve(process.cwd(), "..");
const python = process.env.CIVIC_PYTHON ?? (process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python");
const api = "http://127.0.0.1:8109";
const web = "http://127.0.0.1:3109";
const runData = `.data/playwright/${randomUUID()}`;
const start = "npm run start -- --hostname 127.0.0.1 --port 3109";

export default defineConfig({
  testDir: "./tests",
  workers: 1,
  timeout: 90_000,
  use: {
    ...devices["Desktop Chrome"],
    channel: process.env.CIVIC_PW_CHANNEL || undefined,
    launchOptions: { args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"] },
    geolocation: { latitude: 13.03, longitude: 77.57, accuracy: 10 },
    permissions: ["geolocation"],
    baseURL: web,
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
  webServer: [{
    command: `"${python}" -m backend.demo_server --port 8109 --fixtures`,
    cwd: root,
    url: api + "/api/health",
    env: {
      CIVIC_DATABASE_URL: `sqlite:///${runData}/civicsetu.db`,
      CIVIC_EVIDENCE_DIR: `${runData}/evidence`,
    },
    timeout: 100_000,
  }, {
    command: process.env.CIVIC_PW_PREBUILT === "1" ? start : `npm run build && ${start}`,
    url: web,
    env: { CIVIC_API_ORIGIN: api, CIVIC_NEXT_OUTPUT_DIRECTORY: ".next-playwright", NEXT_TELEMETRY_DISABLED: "1" },
    timeout: 150_000,
  }],
});
