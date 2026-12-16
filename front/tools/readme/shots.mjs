// README screenshots from the real UI (production build) against the mock API with realistic data (MOCK_PRETTY=1).
// Usage: npm run build && node tools/readme/shots.mjs   → ../docs/assets/*.png
import { spawn } from "node:child_process";
import { createRequire } from "node:module";
import { setTimeout as sleep } from "node:timers/promises";
const require = createRequire(import.meta.url);
let chromium; for (const m of ["playwright-core", "playwright"]) { try { ({ chromium } = require(m)); break; } catch { /* next */ } }
const MOCK = 4020, WEB = 3200, OUT = new URL("../../../docs/assets/", import.meta.url).pathname;
const env = { ...process.env, MOCK_PRETTY: "1", MOCK_PORT: String(MOCK), BACKEND_URL: `http://127.0.0.1:${MOCK}`, BACKEND_API_KEY: "shots", PORT: String(WEB), HOSTNAME: "127.0.0.1" };
const procs = [spawn("node", ["tools/mock-api/server.mjs"], { env, stdio: "inherit" }), spawn("npx", ["next", "start", "-p", String(WEB), "-H", "127.0.0.1"], { env, stdio: "ignore" })];
process.on("exit", () => procs.forEach((p) => p.kill()));
for (let i = 0; i < 60; i++) { try { if ((await fetch(`http://127.0.0.1:${WEB}/`)).ok) break; } catch { /* */ } await sleep(500); }
const B = `http://127.0.0.1:${WEB}`;
const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH ?? "/usr/bin/google-chrome", args: ["--no-sandbox", "--font-render-hinting=none"] });

async function shoot(theme, vp, mobile, list) {
  const ctx = await browser.newContext({ viewport: vp, colorScheme: theme, deviceScaleFactor: 2, isMobile: mobile, hasTouch: mobile });
  await ctx.addInitScript((t) => { try { localStorage.setItem("theme", t); } catch { /* */ } }, theme);
  const page = await ctx.newPage();
  for (const [name, route, act] of list) {
    await page.goto(B + route, { waitUntil: "networkidle" }); await page.waitForTimeout(700);
    if (act) { await act(page); await page.waitForTimeout(700); }
    await page.screenshot({ path: `${OUT}${name}.png` }); console.log("shot", name);
  }
  await ctx.close();
}
const D = { width: 1440, height: 900 }, M = { width: 390, height: 844 };
const openTurn = async (p) => { await p.locator(".xturn-h").first().click(); };
for (const theme of ["dark", "light"]) {
  await shoot(theme, D, false, [
    [`home-${theme}`, "/"], [`chat-${theme}`, "/c/ch-1"], [`chat-steps-${theme}`, "/c/ch-1", openTurn], [`tasks-${theme}`, "/tasks"],
    [`connectors-${theme}`, "/connectors"], [`memory-${theme}`, "/memory"], [`activity-${theme}`, "/settings/activity"], [`autonomy-${theme}`, "/settings/autonomy"],
    [`task-chat-${theme}`, "/tasks", async (p) => { await p.fill("textarea[aria-label='Describe a task']", "Every Friday at 5pm, review my week"); await p.click("button[aria-label='Create task']"); await p.waitForTimeout(2500); }],
  ]);
  await shoot(theme, M, true, [[`m-home-${theme}`, "/"], [`m-chat-${theme}`, "/c/ch-1"], [`m-tasks-${theme}`, "/tasks"]]);
}
await browser.close(); procs.forEach((p) => p.kill()); process.exit(0);
