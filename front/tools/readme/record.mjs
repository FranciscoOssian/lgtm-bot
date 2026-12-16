// Records the real UI (production build + MOCK_PRETTY) doing the promo's flows, to compare motion. Usage: node tools/readme/record.mjs out.mp4
import { spawn, execFileSync } from "node:child_process"; import { createRequire } from "node:module"; import { setTimeout as sleep } from "node:timers/promises"; import { readdirSync, rmSync } from "node:fs";
const require = createRequire(import.meta.url);
let chromium; for (const m of ["playwright-core", "playwright"]) { try { ({ chromium } = require(m)); break; } catch { /* */ } }
const MOCK = 4030, WEB = 3300, out = process.argv[2] ?? "/tmp/real-ui.mp4", dir = "/tmp/rec";
const env = { ...process.env, MOCK_PRETTY: "1", MOCK_PORT: String(MOCK), BACKEND_URL: `http://127.0.0.1:${MOCK}`, BACKEND_API_KEY: "rec", PORT: String(WEB), HOSTNAME: "127.0.0.1" };
const procs = [spawn("node", ["tools/mock-api/server.mjs"], { env, stdio: "ignore" }), spawn("npx", ["next", "start", "-p", String(WEB), "-H", "127.0.0.1"], { env, stdio: "ignore" })];
for (let i = 0; i < 60; i++) { try { if ((await fetch(`http://127.0.0.1:${WEB}/`)).ok) break; } catch { /* */ } await sleep(500); }
rmSync(dir, { recursive: true, force: true });
const B = `http://127.0.0.1:${WEB}`, b = await chromium.launch({ executablePath: "/usr/bin/google-chrome", args: ["--no-sandbox"] });
const ctx = await b.newContext({ viewport: { width: 1280, height: 760 }, colorScheme: "dark", recordVideo: { dir, size: { width: 1280, height: 760 } } });
await ctx.addInitScript(() => { try { localStorage.setItem("theme", "dark"); } catch { /* */ } });
const p = await ctx.newPage();
await p.goto(B + "/"); await p.waitForTimeout(2200);
await p.goto(B + "/c/ch-1"); await p.waitForTimeout(1200);
await p.locator(".xturn-h").first().click(); await p.waitForTimeout(1400); await p.locator(".xturn-h").first().click(); await p.waitForTimeout(500);
await p.fill("textarea[aria-label=Message]", "Deploy the portfolio, please approve"); await p.waitForTimeout(400); await p.click("button[aria-label=Send]");
await p.waitForSelector(".xask"); await p.waitForTimeout(1400);
await p.hover(".xask .btn.primary"); await p.waitForTimeout(300); await p.click(".xask .btn.primary"); await p.waitForTimeout(2600);
await p.goto(B + "/tasks"); await p.waitForTimeout(1500);
await p.fill("textarea[aria-label='Describe a task']", "Every Friday at 5pm, review my week"); await p.waitForTimeout(300); await p.click("button[aria-label='Create task']"); await p.waitForTimeout(3200);
await p.keyboard.press("Escape"); await p.waitForTimeout(2400);
await p.goto(B + "/settings/activity"); await p.waitForTimeout(2400);
await p.close(); await ctx.close(); await b.close(); procs.forEach((x) => x.kill());
const f = readdirSync(dir).find((x) => x.endsWith(".webm"));
execFileSync("ffmpeg", ["-y", "-v", "error", "-i", `${dir}/${f}`, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30", out]); console.log("wrote", out);
process.exit(0);
