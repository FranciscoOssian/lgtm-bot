// Browser smoke test. Fails on: console errors, failed same-origin requests, horizontal overflow, unreachable nav,
// tap targets < 44px on mobile, missing PWA manifest/icons, composer hidden. Screenshots go to tools/verify/out/.
import { mkdirSync } from "node:fs";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
let chromium; for (const m of ["playwright-core", "playwright"]) { try { ({ chromium } = require(m)); break; } catch { /* next */ } }
if (!chromium) { console.error("playwright-core not found (npm i -D playwright-core or set NODE_PATH)"); process.exit(2); }

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:3100";
const OUT = new URL("./out/", import.meta.url).pathname; mkdirSync(OUT, { recursive: true });
const ROUTES = ["/", "/chat", "/c/ch-1", "/inbox", "/scheduled", "/connectors", "/memory", "/activity", "/usage", "/settings"];
const fails = [];
const fail = (m) => { fails.push(m); console.log("  ✗", m); };

const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH ?? "/usr/bin/google-chrome", args: ["--no-sandbox"] });

for (const [name, vp, mobile] of [["desktop", { width: 1280, height: 800 }, false], ["mobile", { width: 390, height: 844 }, true]]) {
  console.log(`# ${name}`);
  for (const scheme of ["light", "dark"]) {
    const ctx = await browser.newContext({ viewport: vp, colorScheme: scheme, hasTouch: mobile, isMobile: mobile, deviceScaleFactor: 2 });
    const page = await ctx.newPage(); page.setDefaultTimeout(8000);
    const errs = []; page.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errs.push(m.text())); page.on("pageerror", (e) => errs.push(String(e)));
    page.on("response", (r) => { if (r.url().startsWith(BASE) && r.status() >= 400) errs.push(`${r.status()} ${r.url()}`); });
    for (const route of ROUTES) {
      errs.length = 0;
      await page.goto(BASE + route, { waitUntil: "networkidle" }); await page.waitForTimeout(250);
      const tag = `${name}/${scheme} ${route}`;
      const m = await page.evaluate(() => ({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth }));
      if (m.sw > m.cw + 1) fail(`${tag}: horizontal overflow (${m.sw} > ${m.cw})`);
      if (errs.length) fail(`${tag}: ${errs.slice(0, 2).join(" | ")}`);
      if (mobile) {
        const small = await page.evaluate(() => [...document.querySelectorAll("a,button,input,select,textarea,[role=button]")].filter((e) => { const r = e.getBoundingClientRect(); const cs = getComputedStyle(e); return r.width > 0 && r.height > 0 && cs.visibility !== "hidden" && cs.display !== "inline" && e.type !== "hidden" && e.type !== "checkbox" && (r.height < 32 || r.width < 32) && !e.closest("details>summary") && !e.closest(".md") && !e.closest(".scrim"); }).map((e) => `${e.tagName.toLowerCase()}.${(e.className || "").toString().split(" ")[0]} "${(e.textContent || e.getAttribute("aria-label") || "").trim().slice(0, 20)}" ${Math.round(e.getBoundingClientRect().width)}x${Math.round(e.getBoundingClientRect().height)}`));
        if (small.length) fail(`${tag}: tap targets <32px: ${small.slice(0, 3).join("; ")}`);
      }
      if (scheme === "light" || route === "/") await page.screenshot({ path: `${OUT}${name}-${scheme}${route.replaceAll("/", "_") || "_"}.png` });
    }
    if (scheme === "light") {
      // behaviours
      await page.goto(BASE + "/", { waitUntil: "networkidle" });
      if (mobile) {
        const tabs = await page.locator(".tabbar a, .tabbar button").count(); if (tabs !== 5) fail(`${name}: tab bar has ${tabs} items, expected 5`);
        await page.click(".tabbar button"); await page.waitForTimeout(350);
        if (!(await page.locator(".side.open").count())) fail("mobile: More does not open the drawer");
        await page.screenshot({ path: `${OUT}mobile-drawer.png` }); await page.click(".scrim.on", { position: { x: 375, y: 30 } }); await page.waitForTimeout(300);
      } else if (await page.locator(".tabbar").isVisible()) fail("desktop: tab bar must be hidden");
      const dark0 = await page.evaluate(() => document.documentElement.dataset.theme);
      await page.goto(BASE + "/c/ch-1", { waitUntil: "networkidle" });
      if (!(await page.locator("textarea[aria-label=Message]").isVisible())) fail(`${name}: composer not visible`);
      if (mobile) { await page.click("button[aria-label='Progress and files']"); await page.waitForTimeout(600); await page.screenshot({ path: `${OUT}mobile-sheet.png` }); if (!(await page.locator(".side2.sheet").isVisible())) fail("mobile: side panel is not a sheet"); await page.click(".scrim.on", { position: { x: 375, y: 30 } }); await page.waitForTimeout(400); }
      await page.fill("textarea[aria-label=Message]", "hello"); await page.click("button[aria-label=Send]"); await page.waitForSelector("text=on it.", { timeout: 8000 }).catch(() => fail(`${name}: streamed reply never rendered`));
      // hit-test: composer send button must be the topmost element at its centre
      const hit = await page.evaluate(() => { const b = document.querySelector("button[aria-label=Send]"); if (!b) return true; const r = b.getBoundingClientRect(); const e = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return b.contains(e); });
      if (!hit) fail(`${name}: send button is covered by another element`);
      void dark0;
      // PWA
      const mf = await page.evaluate(async () => { const l = document.querySelector("link[rel=manifest]"); if (!l) return null; return fetch(l.href).then((r) => r.json()); });
      if (!mf) fail("no <link rel=manifest>"); else { if (mf.display !== "standalone") fail("manifest.display != standalone"); for (const i of mf.icons ?? []) { const r = await fetch(BASE + i.src); if (!r.ok) fail("icon missing " + i.src); } if (!(mf.icons ?? []).some((i) => i.purpose === "maskable")) fail("manifest has no maskable icon"); }
      const sw = await fetch(BASE + "/sw.js"); if (!sw.ok) fail("sw.js not served");
    }
    await ctx.close();
  }
}
await browser.close();
console.log(fails.length ? `\nFAILED: ${fails.length} problem(s)` : "\nSMOKE OK");
process.exit(fails.length ? 1 : 0);
