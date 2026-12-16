// Captures "plates" of the REAL UI (production build + MOCK_PRETTY data) for the promo video: whole screens, single elements
// (rows, cards, steps) to animate on their own, and their rectangles. Usage: npm run build && node tools/readme/plates.mjs → tools/readme/plates/
import { spawn } from "node:child_process"; import { createRequire } from "node:module"; import { setTimeout as sleep } from "node:timers/promises"; import { mkdirSync, writeFileSync } from "node:fs";
const require = createRequire(import.meta.url);
let chromium; for (const m of ["playwright-core", "playwright"]) { try { ({ chromium } = require(m)); break; } catch { /* */ } }
const OUT = new URL("./plates/", import.meta.url).pathname; mkdirSync(OUT, { recursive: true });
const MOCK = 4060, WEB = 3700, env = { ...process.env, MOCK_PRETTY: "1", MOCK_PORT: String(MOCK), BACKEND_URL: `http://127.0.0.1:${MOCK}`, BACKEND_API_KEY: "plates", PORT: String(WEB), HOSTNAME: "127.0.0.1" };
const procs = [spawn("node", ["tools/mock-api/server.mjs"], { env, stdio: "ignore" }), spawn("npx", ["next", "start", "-p", String(WEB), "-H", "127.0.0.1"], { env, stdio: "ignore" })];
for (let i = 0; i < 60; i++) { try { if ((await fetch(`http://127.0.0.1:${WEB}/`)).ok) break; } catch { /* */ } await sleep(500); }
const B = `http://127.0.0.1:${WEB}`, meta = {};
const b = await chromium.launch({ executablePath: process.env.CHROME_PATH ?? "/usr/bin/google-chrome", args: ["--no-sandbox", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"] });
const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, colorScheme: "dark", reducedMotion: "no-preference" });
await ctx.addInitScript(() => { try { localStorage.setItem("theme", "dark"); localStorage.setItem("speak.v1", JSON.stringify({ engine: "kokoro" })); localStorage.setItem("call.fakestt", "1"); } catch { /* */ } });
const p = await ctx.newPage();
const rect = async (sel) => p.locator(sel).first().evaluate((e) => { const r = e.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; });
const full = async (name) => { await p.screenshot({ path: `${OUT}${name}.png` }); console.log("plate", name); };
const el = async (sel, name, i = 0) => { const l = p.locator(sel).nth(i); meta[name] = await l.evaluate((e) => { const r = e.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; }); await l.screenshot({ path: `${OUT}${name}.png` }); };
const go = async (r, wait = 1600) => { await p.goto(B + r, { waitUntil: "networkidle" }); await p.waitForTimeout(wait); };

// Home + approval
await go("/"); await full("home"); meta.homeAsk = await rect(".xneeds2 .xask"); meta.homeAllow = await rect(".xneeds2 .xask .btn.primary");
await el(".xneeds2 .xask", "ask");
await p.click(".xneeds2 .xask .btn.primary"); await p.waitForTimeout(320); await el(".xneeds2 .xask", "ask-allowed");
// Chat, collapsed then opened
await go("/c/ch-1"); await full("chat"); meta.turn = await rect(".xturn-h");
await p.click(".xturn-h"); await p.waitForTimeout(900); await full("chat-open");
meta.steps = []; const ns = await p.locator(".xsteps .xstep").count();
for (let i = 0; i < ns; i++) { await el(".xsteps .xstep", `step-${i}`, i); meta.steps.push(meta[`step-${i}`]); }
// Memory
await go("/memory"); await full("memory"); meta.mem = [];
for (let i = 0; i < 5; i++) { await el(".xgroup .xrow", `mem-${i}`, i); meta.mem.push(meta[`mem-${i}`]); }
// Tasks: typing, the task chat, the new row glowing
await go("/tasks"); await full("tasks"); meta.composer = await rect(".xcomposer");
const said = "Every Friday at 5pm, review my week"; meta.typing = [];
for (let k = 0; k <= said.length; k += 3) { await p.fill("textarea[aria-label='Describe a task']", said.slice(0, k)); await p.waitForTimeout(80); await el(".xcomposer", `comp-${k}`); meta.typing.push(k); }
await p.fill("textarea[aria-label='Describe a task']", said); await p.waitForTimeout(80); await el(".xcomposer", `comp-full`);
await p.click("button[aria-label='Create task']"); await p.waitForTimeout(3000); await full("taskchat");
await p.keyboard.press("Escape"); await p.waitForTimeout(1400); await p.waitForTimeout(150); await full("tasks-new");
meta.taskRows = await p.locator(".xgroup .xrow").evaluateAll((es) => es.map((e) => { const r = e.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height, fresh: e.classList.contains("fresh") }; }));
// Connectors
await go("/connectors"); await full("connectors"); meta.cards = [];
for (let i = 0; i < 6; i++) { await el(".xcards .xcard", `card-${i}`, i); meta.cards.push(meta[`card-${i}`]); }
// Activity
await go("/settings/activity", 2200); await full("activity");
// The call, minimised: the pill, then the pill asking
await go("/c/ch-1"); await p.click("button[aria-label='Start a call']"); await p.waitForTimeout(1800);
await p.click("button[aria-label^='Minimise the call']"); await p.waitForTimeout(900); await el(".xpill", "pill"); await full("chat-pill");
await p.evaluate(() => { window.__stt.final("deploy the portfolio please"); window.__stt.partial(""); });
await p.waitForSelector(".xpill .r.yes", { timeout: 6000 }); await p.waitForTimeout(500); await el(".xpill", "pill-ask");
// Phone: the same app at 390×844, plus the call screen while it talks
const m = await b.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 3, colorScheme: "dark", isMobile: true, hasTouch: true });
await m.addInitScript(() => { try { localStorage.setItem("theme", "dark"); localStorage.setItem("speak.v1", JSON.stringify({ engine: "kokoro" })); localStorage.setItem("call.fakestt", "1"); } catch { /* */ } });
const q = await m.newPage();
for (const [r, n] of [["/", "m-home"], ["/c/ch-1", "m-chat"], ["/tasks", "m-tasks"], ["/memory", "m-memory"]]) { await q.goto(B + r, { waitUntil: "networkidle" }); await q.waitForTimeout(1500); await q.screenshot({ path: `${OUT}${n}.png` }); console.log("plate", n); }
await q.goto(B + "/c/ch-1", { waitUntil: "networkidle" }); await q.waitForTimeout(1200);
await q.click("button[aria-label='Start a call']"); await q.waitForTimeout(2200); await q.screenshot({ path: `${OUT}m-call.png` }); console.log("plate m-call");
writeFileSync(`${OUT}meta.json`, JSON.stringify(meta, null, 1));
await b.close(); procs.forEach((x) => x.kill()); process.exit(0);
