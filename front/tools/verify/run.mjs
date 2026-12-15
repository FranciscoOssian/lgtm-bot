// Orchestrates: mock API → built Next server → browser smoke (desktop + mobile). Usage: npm run build && npm run verify
// Needs `playwright-core` (npm i -D playwright-core, or NODE_PATH) and a Chrome/Chromium (CHROME_PATH, default /usr/bin/google-chrome).
import { spawn } from "node:child_process";
import { setTimeout as sleep } from "node:timers/promises";

const MOCK = 4010, WEB = 3100;
const env = { ...process.env, MOCK_PORT: String(MOCK), BACKEND_URL: `http://127.0.0.1:${MOCK}`, BACKEND_API_KEY: "verify", PORT: String(WEB), HOSTNAME: "127.0.0.1" };
const procs = [];
const start = (cmd, args) => { const p = spawn(cmd, args, { env, stdio: ["ignore", "inherit", "inherit"] }); procs.push(p); return p; };
const stopAll = () => procs.forEach((p) => p.kill());
process.on("exit", stopAll);

async function waitFor(url, tries = 60) {
  for (let i = 0; i < tries; i++) { try { if ((await fetch(url)).status < 500) return; } catch { /* not up yet */ } await sleep(500); }
  throw new Error("timeout waiting for " + url);
}

for (const port of [MOCK, WEB]) { if (await fetch(`http://127.0.0.1:${port}/`).then(() => true, () => false)) { console.error(`port ${port} is already in use; stop the other process first`); process.exit(2); } }
start("node", ["tools/mock-api/server.mjs"]);
start("npx", ["next", "start", "-p", String(WEB), "-H", "127.0.0.1"]);
await waitFor(`http://127.0.0.1:${MOCK}/api/home`); await waitFor(`http://127.0.0.1:${WEB}/`);
const smoke = spawn("node", ["tools/verify/smoke.mjs"], { env: { ...env, BASE_URL: `http://127.0.0.1:${WEB}` }, stdio: "inherit" });
const code = await new Promise((r) => smoke.on("exit", r));
stopAll(); process.exit(code ?? 1);
