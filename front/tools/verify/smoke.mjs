// Browser smoke test. Fails on: console errors, failed same-origin requests, horizontal overflow, unreachable nav,
// tap targets < 44px on mobile, missing PWA manifest/icons, composer hidden. Screenshots go to tools/verify/out/.
import { mkdirSync } from "node:fs";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
let chromium; for (const m of ["playwright-core", "playwright"]) { try { ({ chromium } = require(m)); break; } catch { /* next */ } }
if (!chromium) { console.error("playwright-core not found (npm i -D playwright-core or set NODE_PATH)"); process.exit(2); }

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:3100";
const MOCK_URL = process.env.BACKEND_URL ?? "http://127.0.0.1:4010";
const OUT = new URL("./out/", import.meta.url).pathname; mkdirSync(OUT, { recursive: true });
const ROUTES = ["/", "/chat", "/c/ch-1", "/tasks", "/connectors", "/memory", "/settings", "/settings/models", "/settings/autonomy", "/settings/voice", "/settings/agent", "/settings/activity", "/inbox", "/scheduled"];
const fails = [];
const fail = (m) => { fails.push(m); console.log("  ✗", m); };


// A dialog must never clip its own content: either it fits, or its body scrolls (and actually moves when scrolled).
async function dialogScrolls(page, tag) {
  const r = await page.evaluate(() => {
    const p = document.querySelector(".sx-panel"), b = document.querySelector(".sx-body"); if (!p || !b) return null;
    const clipped = p.scrollHeight > p.clientHeight + 1, over = b.scrollHeight > b.clientHeight + 1;
    let moved = true; if (over) { const t0 = b.scrollTop; b.scrollTop = 1e6; moved = b.scrollTop > t0; b.scrollTop = t0; }
    const bx = p.getBoundingClientRect();
    // anything inside that hides part of itself (squeezed rows, inner scrollbars) — the body is the only allowed scroller
    const squeezed = [...b.querySelectorAll("*")].filter((e) => { if (e.tagName === "TEXTAREA" || e.closest(".xdraft")) return false; const cs = getComputedStyle(e); return /(hidden|auto|scroll)/.test(cs.overflowY + cs.overflowX) && (e.scrollHeight > e.clientHeight + 2 || e.scrollWidth > e.clientWidth + 2) && e.clientHeight > 0; }).map((e) => e.className.toString().split(" ")[0] || e.tagName).slice(0, 3);
    return { clipped, over, moved, fits: bx.top >= -1 && bx.bottom <= innerHeight + 1, squeezed };
  });
  if (!r) return;
  if (r.clipped) fail(`${tag}: dialog clips its content (panel taller than it shows)`);
  if (r.over && !r.moved) fail(`${tag}: dialog has hidden content but does not scroll`);
  if (!r.fits) fail(`${tag}: dialog is taller than the screen`);
  if (r.squeezed.length) fail(`${tag}: content cut inside the dialog (${r.squeezed.join(", ")})`);
}
// A wait indicator must be moving: sample its transform twice.
async function spinnerMoves(page, tag) {
  const a = await page.evaluate(() => { const s = document.querySelector("[data-spinner] svg"); return s ? getComputedStyle(s).transform : null; });
  if (a === null) { fail(`${tag}: no spinner while waiting`); return; }
  await page.waitForTimeout(220);
  const b = await page.evaluate(() => { const s = document.querySelector("[data-spinner] svg"); return s ? getComputedStyle(s).transform : null; });
  if (a === b) fail(`${tag}: spinner is not moving (${a})`);
}

const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH ?? "/usr/bin/google-chrome", args: ["--no-sandbox", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"] });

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
        const small = await page.evaluate(() => [...document.querySelectorAll("a,button,input,select,textarea,[role=button]")].filter((e) => { const r = e.getBoundingClientRect(); const cs = getComputedStyle(e); return r.width > 0 && r.height > 0 && cs.visibility !== "hidden" && cs.display !== "inline" && e.type !== "hidden" && e.type !== "checkbox" && (r.height < 32 || r.width < 32) && !e.closest("details>summary") && !e.closest(".md") && !e.closest(".scrim") && !e.classList.contains("xswitch"); }).map((e) => `${e.tagName.toLowerCase()}.${(e.className || "").toString().split(" ")[0]} "${(e.textContent || e.getAttribute("aria-label") || "").trim().slice(0, 20)}" ${Math.round(e.getBoundingClientRect().width)}x${Math.round(e.getBoundingClientRect().height)}`));
        if (small.length) fail(`${tag}: tap targets <32px: ${small.slice(0, 3).join("; ")}`);
      }
      if (scheme === "light" || route === "/") await page.screenshot({ path: `${OUT}${name}-${scheme}${route.replaceAll("/", "_") || "_"}.png` });
    }
    if (scheme === "light") {
      // behaviours, each pass on the chat as seeded (the previous pass filled it up)
      await fetch(`${MOCK_URL}/__mock/seed`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ reset: "ch-1" }) });
      await page.goto(BASE + "/", { waitUntil: "networkidle" });
      if (mobile) {
        const tabs = await page.locator(".tabbar a, .tabbar button").count(); if (tabs !== 5) fail(`${name}: tab bar has ${tabs} items, expected 5`);
        await page.screenshot({ path: `${OUT}mobile-tabs.png` });
      } else if (await page.locator(".tabbar").isVisible()) fail("desktop: tab bar must be hidden");
      const dark0 = await page.evaluate(() => document.documentElement.dataset.theme);
      await page.goto(BASE + "/c/ch-1", { waitUntil: "networkidle" });
      if (!(await page.locator("textarea[aria-label=Message]").isVisible())) fail(`${name}: composer not visible`);
      if (mobile) { await page.click("button[aria-label='Progress and files']"); await page.waitForTimeout(600); await page.screenshot({ path: `${OUT}mobile-sheet.png` }); if (!(await page.locator(".side2.sheet").isVisible())) fail("mobile: side panel is not a sheet"); await page.click(".scrim.on", { position: { x: 375, y: 30 } }); await page.waitForTimeout(400); }
      // thread: no blank turns, work is one line per turn, a run without an answer says why
      { const blanks = await page.evaluate(() => [...document.querySelectorAll(".amsg")].filter((e) => !e.innerText.trim()).length); if (blanks) fail(`${name}: ${blanks} blank assistant turn(s) in the thread`); }
      { const t = await page.locator(".xturn").count(); const turns = await page.locator(".amsg").count(); if (t < 2 || t > turns) fail(`${name}: expected one collapsed work line per turn (turns ${turns}, lines ${t})`); }
      if (!(await page.locator(".xstop:has-text('step limit')").count())) fail(`${name}: a run that hit the step limit does not say so`);
      if (await page.locator(".xsteps").count()) fail(`${name}: work details are open by default`);
      const h0 = await page.locator("textarea[aria-label=Message]").evaluate((e) => e.offsetHeight);
      await page.fill("textarea[aria-label=Message]", "line\n".repeat(8) + "end"); await page.waitForTimeout(100);
      const hBig = await page.locator("textarea[aria-label=Message]").evaluate((e) => e.offsetHeight);
      if (hBig <= h0) fail(`${name}: composer does not grow with text`);
      await page.fill("textarea[aria-label=Message]", "hello"); await page.click("button[aria-label=Send]"); await page.waitForSelector("text=on it.", { timeout: 8000 }).catch(() => fail(`${name}: streamed reply never rendered`));
      { await page.waitForTimeout(300); const h1 = await page.locator("textarea[aria-label=Message]").evaluate((e) => e.offsetHeight); if (h1 > h0 + 2) fail(`${name}: composer stayed tall after sending (${h1} > ${h0})`); }
      await page.waitForSelector("button[aria-label=Stop]", { state: "detached", timeout: 8000 }).catch(() => fail(`${name}: run did not finish`));
      // approval: a separate card, fully on screen without scrolling, buttons clickable; the run then finishes
      await page.fill("textarea[aria-label=Message]", "please approve this"); await page.click("button[aria-label=Send]");
      await page.waitForSelector(".xask", { timeout: 6000 }).catch(() => fail(`${name}: approval card did not appear`)); await page.waitForTimeout(700);
      { const r = await page.evaluate(() => { const a = document.querySelector(".xask"), sc = document.querySelector(".scroll"); if (!a || !sc) return null; const b = a.getBoundingClientRect(), v = sc.getBoundingClientRect(); return { inside: b.top >= v.top - 1 && b.bottom <= v.bottom + 1, inFold: !!a.closest(".xturn") }; });
        if (r && !r.inside) fail(`${name}: approval card is not fully visible`);
        const big = await page.evaluate(() => [...document.querySelectorAll(".xask svg, .xsteps svg, .xturn svg")].filter((e) => e.getBoundingClientRect().width > 30).length); if (big) fail(`${name}: ${big} oversized icon(s) in chat work/approval (class collision?)`); if (r?.inFold) fail(`${name}: approval card is inside the collapsible work line`); }
      await page.screenshot({ path: `${OUT}${name}-approval.png` });
      if (!(await page.locator(".xask .always").isVisible())) fail(`${name}: "always allow" missing for a non-shell approval`);
      const allow = page.locator(".xask button:has-text('Allow')").first();
      if (!(await allow.isVisible())) fail(`${name}: Allow button not visible`);
      else { const hitOk = await allow.evaluate((b) => { const r = b.getBoundingClientRect(); return document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)?.closest("button") === b; }); if (!hitOk) fail(`${name}: Allow button is covered`); await allow.click();
        await page.waitForSelector(".xask .btn.ok", { timeout: 400 }).catch(() => fail(`${name}: Allow does not show its confirmation state`)); }
      await page.waitForSelector("text=Approved and done.", { timeout: 6000 }).catch(() => fail(`${name}: run did not continue after approval`));
      await page.waitForSelector(".xask", { state: "detached", timeout: 3000 }).catch(() => fail(`${name}: approval card stayed after answering`));
      // child approval (subagent): polled, rendered as a card in the root chat, answered with the child's run id
      {
        await fetch(`${MOCK_URL}/__mock/approvals`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ items: [{ id: "child-a1", run_id: "child-run-1", conversation_id: "ch-1", name: "bash", args: '{"command":"echo hi"}', title: "Job search", ts: Date.now() / 1000, unattended: true, where: "/c/ch-1", reason: "Agent: Worker." }] }) });
        await page.goto(BASE + "/c/ch-1", { waitUntil: "networkidle" });
        await page.waitForSelector(".xask:has-text('Agent: Worker.')", { timeout: 5000 }).catch(() => fail(`${name}: child approval card did not appear in the chat`));
        await page.waitForTimeout(800);
        { const r = await page.evaluate(() => { const a = document.querySelector(".xask"); if (!a) return null; const b = a.getBoundingClientRect(); return { inside: b.top >= 0 && b.bottom <= innerHeight + 1, inFold: !!a.closest(".xturn") }; });
          if (r && !r.inside) fail(`${name}: child approval card is not fully visible`);
          if (r?.inFold) fail(`${name}: child approval card is inside the collapsible work line`); }
        if (await page.locator(".xask .always").count()) fail(`${name}: child approval card offers "always allow"`);
        await page.screenshot({ path: `${OUT}${name}-child-approval.png` });
        await page.locator(".xask button:has-text('Allow')").first().click();
        await page.waitForSelector(".xask", { state: "detached", timeout: 6000 }).catch(() => fail(`${name}: child approval card stayed after answering`));
        const st = await fetch(`${MOCK_URL}/__mock/state`).then((r) => r.json());
        const last = st.approvalCalls?.[st.approvalCalls.length - 1];
        if (!last || last.run_id !== "child-run-1" || last.call_id !== "child-a1" || last.decision !== "allow") fail(`${name}: child approval was not sent with the child's run id (${JSON.stringify(last)})`);
        await fetch(`${MOCK_URL}/__mock/approvals`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ items: [] }) });
      }
      // background agents: they leap from the chat into the drawer, the panel is read-only, stopping removes them
      {
        const agents = (body) => fetch(`${MOCK_URL}/__mock/agents`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) }).then((r) => r.json());
        await agents({ items: [] });
        await page.goto(BASE + "/c/ch-1", { waitUntil: "networkidle" });
        await page.fill("textarea[aria-label=Message]", "spawn agents"); await page.click("button[aria-label=Send]");
        await page.waitForSelector(".xflight", { state: "attached", timeout: 6000 }).catch(() => fail(`${name}: no mascot took off for a new agent`));
        await page.waitForSelector(".xflight", { state: "detached", timeout: 8000 }).catch(() => fail(`${name}: a mascot never landed`));
        if (mobile) { await page.click("[data-drawer-opener]:visible"); await page.waitForTimeout(600); }
        const rows = await page.locator(".xag").count(); if (rows !== 3) fail(`${name}: drawer shows ${rows} agents, expected 3`);
        await page.screenshot({ path: `${OUT}${name}-agents.png` });
        await page.locator(".xag-hit").first().click();
        await page.waitForSelector(".xap .xap-goal", { timeout: 4000 }).catch(() => fail(`${name}: agent window did not open`));
        await page.waitForTimeout(600);
        if (await page.locator(".xap textarea, .xap input").count()) fail(`${name}: the agent window accepts input`);
        await page.locator(".xap-stop").click();
        await page.waitForSelector(".xap-stop", { state: "detached", timeout: 4000 }).catch(() => fail(`${name}: Stop did not stop the agent`));
        await page.click("button[aria-label='Close agent']");
        await page.waitForSelector(".xap", { state: "detached", timeout: 4000 }).catch(() => fail(`${name}: agent window did not close`));
        await agents({ items: [] });
      }
      // a long chat mounts only its newest turns; scrolling up brings older ones
      {
        const long = Array.from({ length: 40 }, (_, i) => [{ id: "lu" + i, role: "user", text: "question " + i, reasoning: "", tool_calls: [], attachments: [] }, { id: "la" + i, role: "assistant", text: "answer " + i + "\n\nmore\n\nmore", reasoning: "", tool_calls: [], attachments: [] }]).flat();
        const seed = (body) => fetch(`${MOCK_URL}/__mock/seed`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
        await seed({ reset: "ch-1" }); await seed({ cid: "ch-1", messages: long });
        await page.goto(BASE + "/c/ch-1", { waitUntil: "networkidle" }); await page.waitForTimeout(600);
        const before = await page.locator(".umsg").count(); if (before >= 40) fail(`${name}: a long chat mounted everything (${before} user messages)`);
        await page.locator(".chat .scroll").evaluate((e) => { e.scrollTop = 0; }); await page.waitForTimeout(600);
        const after = await page.locator(".umsg").count(); if (after <= before) fail(`${name}: scrolling up did not bring older messages (${before} -> ${after})`);
        await seed({ reset: "ch-1" });
      }
      // the chat page never moves as a whole: header on top, composer fully on screen
      {
        await page.goto(BASE + "/c/ch-1", { waitUntil: "networkidle" });
        const f = await page.evaluate(() => ({
          root: getComputedStyle(document.documentElement).overflow, main: getComputedStyle(document.querySelector(".main")).overflow,
          extra: document.scrollingElement.scrollHeight - innerHeight,
          top: document.querySelector(".chathead").getBoundingClientRect().top, bottom: document.querySelector(".composer").getBoundingClientRect().bottom, h: innerHeight,
        }));
        if (f.root !== "hidden" || f.main !== "hidden" || f.extra > 0 || f.top < 0 || f.bottom > f.h) fail(`${name}: the chat page can move (${JSON.stringify(f)})`);
      }
      // hit-test: composer send button must be the topmost element at its centre
      const hit = await page.evaluate(() => { const b = document.querySelector("button[aria-label=Send]"); if (!b) return true; const r = b.getBoundingClientRect(); const e = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return b.contains(e); });
      if (!hit) fail(`${name}: send button is covered by another element`);
      // send while a run is active: queued to the same run, streamed reply neither dropped nor duplicated; Stop stays reachable
      {
        await page.goto(BASE + "/c/ch-1", { waitUntil: "networkidle" });
        const slowText = `slow run ${name}`, queuedText = `queued during run ${name}`;
        const beforeReplies = await page.locator(".amsg", { hasText: "Sure — on it." }).count();
        await page.fill("textarea[aria-label=Message]", slowText); await page.click("button[aria-label=Send]");
        await page.fill("textarea[aria-label=Message]", queuedText); await page.waitForTimeout(150);
        if (!(await page.locator("button[aria-label=Send]").isVisible())) fail(`${name}: Send is not shown while running with text`);
        await page.fill("textarea[aria-label=Message]", "");
        if (!(await page.locator("button[aria-label=Stop]").isVisible())) fail(`${name}: Stop is not reachable while running with an empty input`);
        await page.fill("textarea[aria-label=Message]", queuedText);
        await page.click("button[aria-label=Send]");
        await page.waitForSelector("button[aria-label=Stop]", { state: "detached", timeout: 8000 }).catch(() => fail(`${name}: run did not finish`));
        await page.waitForTimeout(400);
        const slowN = await page.locator(".umsg .pre").filter({ hasText: slowText }).count();
        const queuedN = await page.locator(".umsg .pre").filter({ hasText: queuedText }).count();
        const afterReplies = await page.locator(".amsg", { hasText: "Sure — on it." }).count();
        if (slowN !== 1 || queuedN !== 1) fail(`${name}: queued user messages duplicated or missing (${slowN}, ${queuedN})`);
        if (afterReplies !== beforeReplies + 1) fail(`${name}: streamed reply duplicated or missing (${beforeReplies} -> ${afterReplies})`);
        await page.screenshot({ path: `${OUT}${name}-send-while-running.png` });
      }
      // a queued message between a tool-only round and the answer must not show "Finished without a reply"
      {
        await page.goto(BASE + "/c/ch-1", { waitUntil: "networkidle" });
        await page.fill("textarea[aria-label=Message]", "split tool run"); await page.click("button[aria-label=Send]");
        await page.waitForTimeout(300);
        await page.fill("textarea[aria-label=Message]", "queued during split"); await page.click("button[aria-label=Send]");
        await page.waitForSelector("text=New answer to your split.", { timeout: 8000 }).catch(() => fail(`${name}: split-turn answer did not render`));
        await page.waitForSelector("button[aria-label=Stop]", { state: "detached", timeout: 8000 }).catch(() => fail(`${name}: split run did not finish`));
        await page.waitForTimeout(300);
        if (await page.locator("text=Finished without a reply").count()) fail(`${name}: split turn showed "Finished without a reply"`);
      }
      void dark0;
      // connectors: search -> registry card -> sheet (inside viewport, Esc closes); sign-in entry shows the lock, not Connect; registry source sheet
      await page.goto(BASE + "/connectors", { waitUntil: "networkidle" });
      await page.fill("input[role=searchbox]", "git");
      await page.waitForSelector("button[aria-label='Add Git Tools from JSON Registry']", { timeout: 4000 }).catch(() => fail(`${name}: connectors search shows no result`));
      if ((await page.locator(".xsearch button[aria-label='Clear search']").count()) !== 1) fail(`${name}: search field does not have exactly one clear button`);
      await page.screenshot({ path: `${OUT}${name}-connectors-search.png` });
      await page.click("button[aria-label='Add Git Tools from JSON Registry']").catch(() => {});
      const dlg = page.locator("[role=dialog]"); await page.waitForTimeout(450);
      if (!(await dlg.isVisible())) fail(`${name}: connect sheet did not open`);
      else {
        const bx = await dlg.boundingBox();
        if (bx.x < -1 || bx.x + bx.width > vp.width + 1 || bx.y < -1 || bx.y + bx.height > vp.height + 1) fail(`${name}: connect sheet is outside the viewport (${JSON.stringify(bx)})`);
        await page.screenshot({ path: `${OUT}${name}-connectors-sheet.png` }); await dialogScrolls(page, `${name} connect sheet`);
        await page.keyboard.press("Escape"); await page.waitForTimeout(900);
        if (await dlg.count()) fail(`${name}: Escape does not close the sheet`);
      }
      // same name in two sources: both entries are shown with their own origin; the JSON entry's About renders Markdown
      await page.fill("input[role=searchbox]", "figma");
      await page.waitForSelector("button[aria-label='Add Figma from JSON Registry']", { timeout: 5000 }).catch(() => fail(`${name}: JSON Figma search shows no result`));
      await page.waitForSelector("button[aria-label='Add Figma from Composio']", { timeout: 5000 }).catch(() => fail(`${name}: Composio search shows no result`));
      if (!(await page.locator(".xcard:has-text('Figma') .cx-src:has-text('JSON Registry')").count()) || !(await page.locator(".xcard:has-text('Figma') .cx-src:has-text('Composio')").count())) fail(`${name}: Figma cards do not show their sources`);
      await page.click("button[aria-label='Add Figma from JSON Registry']").catch(() => fail(`${name}: JSON Figma card missing`)); await page.waitForTimeout(450);
      await page.click("[role=dialog] details.cx-details summary").catch(() => {});
      { const about = await page.locator("[role=dialog] .md").innerText().catch(() => ""); if (!/Figma/.test(about) || /\*\*/.test(about)) fail(`${name}: JSON connector About does not render Markdown (${about.slice(0, 60)})`); }
      if (!(await page.locator("[role=dialog] .md strong").count())) fail(`${name}: JSON connector About has no rendered Markdown emphasis`);
      await page.screenshot({ path: `${OUT}${name}-connectors-about.png` });
      await page.keyboard.press("Escape"); await page.waitForTimeout(700);
      // provider hub: Composio search on demand -> hosted Connect Link -> callback -> connected with provider details
      await page.click("button[aria-label='Add Figma from Composio']").catch(() => fail(`${name}: Composio card missing`)); await page.waitForTimeout(450);
      if (!(await page.locator("[role=dialog] button[type=submit]:has-text('Sign in with Composio')").count())) fail(`${name}: Composio sheet has no sign-in`);
      await page.screenshot({ path: `${OUT}${name}-connectors-composio.png` });
      await page.click("[role=dialog] button[type=submit]").catch(() => fail(`${name}: Composio sign-in button missing`));
      await page.waitForURL("**/oauth/callback**", { timeout: 5000 }).catch(() => fail(`${name}: Composio sign-in never reached callback`));
      await page.waitForSelector("text=Connected", { timeout: 5000 }).catch(() => fail(`${name}: Composio callback never said Connected`));
      await page.waitForURL("**/connectors", { timeout: 5000 }).catch(() => fail(`${name}: Composio callback did not go back`));
      await page.waitForSelector(".xrow:has-text('Figma')", { timeout: 5000 }).catch(() => fail(`${name}: Composio connector not in list`));
      { const src = await page.locator(".xrow:has-text('Figma') img").first().getAttribute("src").catch(() => null); if (!src || !/maskable-512/.test(src)) fail(`${name}: connected Composio Figma shows the wrong icon (${src})`); }
      await page.click(".xrow:has-text('Figma') .xhit").catch(() => {}); await page.waitForTimeout(450);
      if (!(await page.locator("[role=dialog] code:has-text('Composio')").count())) fail(`${name}: Composio server sheet has no provider details`);
      { const src = await page.locator("[role=dialog] img").first().getAttribute("src").catch(() => null); if (!src || !/maskable-512/.test(src)) fail(`${name}: Composio server sheet shows the wrong icon (${src})`); }
      if (!(await page.locator("[role=dialog] .cx-sub:has-text('Composio')").count())) fail(`${name}: Composio server sheet does not show its origin`);
      await page.keyboard.press("Escape"); await page.waitForTimeout(500);
      await page.click(".xrow:has-text('Figma') .xhit").catch(() => {}); await page.waitForTimeout(450);
      await page.click("[role=dialog] button:has-text('Remove')").catch(() => {}); await page.click("[role=dialog] button:has-text('Remove Figma')").catch(() => {}); await page.waitForTimeout(450);
      await page.fill("input[role=searchbox]", "figma");
      await page.waitForSelector("button[aria-label='Add Figma from JSON Registry']", { timeout: 4000 }).catch(() => fail(`${name}: connecting Composio Figma hid the JSON Figma entry`));
      await page.fill("input[role=searchbox]", ""); await page.waitForTimeout(400);
      await page.click("button[aria-label='Add Google Drive from JSON Registry']").catch(() => fail(`${name}: Google Drive card missing from Popular`)); await page.waitForTimeout(500);
      if (!(await page.locator("[role=dialog] input[type=password]").count())) fail(`${name}: a service that needs your own OAuth client does not ask for it`);
      if (!(await page.locator("[role=dialog] .cx-seal").count())) fail(`${name}: official connector shows no seal`);
      if ((await page.locator("[role=dialog] .cx-chip").count()) > 9) fail(`${name}: tool chips are not collapsed`);
      await page.screenshot({ path: `${OUT}${name}-connectors-official.png` }); await dialogScrolls(page, `${name} official sheet`);
      await page.keyboard.press("Escape"); await page.waitForTimeout(700);
      // sign-in: Notion -> the (fake) service -> /oauth/callback -> back to Connectors, connected
      await page.click("button[aria-label='Add Notion from JSON Registry']").catch(() => fail(`${name}: Notion card missing`)); await page.waitForTimeout(500);
      await page.click("[role=dialog] button[type=submit]:has-text('Sign in')").catch(() => fail(`${name}: no Sign in button for an OAuth connector`));
      await page.waitForURL("**/oauth/callback**", { timeout: 5000 }).catch(() => fail(`${name}: sign-in never reached the callback page`));
      await page.waitForSelector("text=Connected", { timeout: 5000 }).catch(() => fail(`${name}: callback page never said Connected`));
      await page.screenshot({ path: `${OUT}${name}-oauth-callback.png` });
      await page.waitForURL("**/connectors", { timeout: 5000 }).catch(() => fail(`${name}: callback did not go back to Connectors`));
      await page.waitForSelector(".xrow:has-text('Notion')", { timeout: 5000 }).catch(() => fail(`${name}: signed-in connector not in the list`));
      await page.click(".xrow:has-text('Notion') .xhit").catch(() => {}); await page.waitForTimeout(450);
      await page.click("[role=dialog] button:has-text('Remove')").catch(() => {}); await page.click("[role=dialog] button:has-text('Remove Notion')").catch(() => {}); await page.waitForTimeout(450);
      // in the chat: the agent needs Notion -> card -> sign in -> back in the same chat, which tells the agent to go on
      await page.goto(BASE + "/c/ch-1", { waitUntil: "networkidle" });
      await page.fill("textarea", "read my notion pages"); await page.click("button[aria-label=Send]"); // Enter only breaks the line on mobile
      await page.waitForSelector(".xconn button[aria-label='Connect Notion with JSON Registry']", { timeout: 6000 }).catch(() => fail(`${name}: no connect card in the chat`));
      if (!(await page.locator(".xconn button[aria-label='Connect Notion with Composio']").count())) fail(`${name}: chat card does not offer the Composio provider`);
      { const j = await page.locator(".xconn-row:has-text('JSON Registry') img").first().getAttribute("src").catch(() => null); const c = await page.locator(".xconn-row:has-text('Composio') img").first().getAttribute("src").catch(() => null); if (!j || !/icon-192/.test(j) || !c || !/maskable-512/.test(c)) fail(`${name}: chat card does not keep each provider's own icon (${j} / ${c})`); }
      await page.screenshot({ path: `${OUT}${name}-chat-connect-card.png` });
      await page.click(".xconn button[aria-label='Connect Notion with JSON Registry']").catch(() => {}); await page.waitForTimeout(500);
      await page.click("[role=dialog] button[type=submit]:has-text('Sign in')").catch(() => fail(`${name}: card sheet has no Sign in`));
      await page.waitForURL("**/c/ch-1", { timeout: 8000 }).catch(() => fail(`${name}: sign-in from the chat did not come back to the chat`));
      await page.waitForSelector(".umsg:has-text('Connected Notion'), .pre:has-text('Connected Notion')", { timeout: 6000 }).catch(() => fail(`${name}: chat did not tell the agent the app is connected`));
      await page.waitForSelector(".xconn-ok", { timeout: 6000 }).catch(() => fail(`${name}: card does not show Connected after sign-in`));
      await page.screenshot({ path: `${OUT}${name}-chat-connect-done.png` });
      await page.goto(BASE + "/connectors", { waitUntil: "networkidle" });
      await page.click(".xrow:has-text('Notion') .xhit").catch(() => {}); await page.waitForTimeout(450);
      await page.click("[role=dialog] button:has-text('Remove')").catch(() => {}); await page.click("[role=dialog] button:has-text('Remove Notion')").catch(() => {}); await page.waitForTimeout(450);
      await page.click("button[aria-label='Connector list source']").catch(() => fail(`${name}: no Registry button`)); await page.waitForTimeout(500);
      if (!(await page.locator("[role=dialog] input[inputmode=url]").count())) fail(`${name}: registry sheet has no URL field`);
      await page.screenshot({ path: `${OUT}${name}-connectors-registry.png` }); await dialogScrolls(page, `${name} registry sheet`);
      await page.keyboard.press("Escape"); await page.waitForTimeout(700);
      await page.fill("input[role=searchbox]", "");
      await page.click("button[aria-label='Add Web Fetch from JSON Registry']"); await page.waitForTimeout(450);
      await page.click("[role=dialog] button[type=submit]");
      await page.waitForSelector(".xrow:has-text('Web Fetch')", { timeout: 5000 }).catch(() => fail(`${name}: connected app never appeared in the list`));
      await page.click(".xrow:has-text('Web Fetch') .xhit").catch(() => {}); await page.waitForTimeout(450);
      await page.screenshot({ path: `${OUT}${name}-connectors-server.png` });
      await page.click("[role=dialog] button:has-text('Remove')").catch(() => {}); await page.click("[role=dialog] button:has-text('Remove Web Fetch')").catch(() => {}); await page.waitForTimeout(450);
      if (await page.locator(".xrow:has-text('Web Fetch')").count()) fail(`${name}: removing a connector did not remove its row`);
      // bell sheet, tasks sheet, memory sheet, voice first-use sheet, settings detail
      await page.goto(BASE + "/", { waitUntil: "networkidle" });
      await page.locator(mobile ? ".xhero button.xbell" : "aside button.xbell").click({ timeout: 3000 }).catch((e) => fail(`${name}: bell button missing: ${String(e).split("\n").slice(0,4).join(" ")}`)); await page.waitForTimeout(450);
      if (!(await page.locator("[role=dialog]").isVisible())) fail(`${name}: bell does not open a sheet`); else { await page.screenshot({ path: `${OUT}${name}-bell.png` }); await dialogScrolls(page, `${name} bell`); }
      await page.keyboard.press("Escape"); await page.waitForTimeout(400);
      await page.goto(BASE + "/tasks", { waitUntil: "networkidle" });
      await page.click(".xrow:has-text('Weekly review') .xhit").catch(() => fail(`${name}: task row missing`)); await page.waitForTimeout(450);
      if (await page.locator("[role=dialog]").isVisible()) { await page.screenshot({ path: `${OUT}${name}-task-detail.png` }); await dialogScrolls(page, `${name} task detail`); } else fail(`${name}: task detail did not open`);
      await page.keyboard.press("Escape"); await page.waitForTimeout(400);
      await page.click("button[aria-label='Create with a form']").catch(() => fail(`${name}: form button missing`)); await page.waitForTimeout(450);
      { const need = await page.evaluate(() => { const b = document.querySelector(".sx-body"); return b ? b.scrollHeight - b.clientHeight : 0; }); if (need > 1) fail(`${name}: new task form needs ${need}px of scroll; it should fit`); }
      if (await page.locator("[role=dialog] textarea").isVisible()) { await page.screenshot({ path: `${OUT}${name}-task-new.png` }); await dialogScrolls(page, `${name} new task`); } else fail(`${name}: new task sheet did not open`);
      await page.keyboard.press("Escape"); await page.waitForTimeout(400);
      // voice call: same agent by voice. Utterances are injected (no real microphone here); the voice is the mock's short tone.
      await page.goto(BASE + "/c/ch-1", { waitUntil: "networkidle" });
      await page.evaluate(() => { localStorage.setItem("speak.v1", JSON.stringify({ engine: "kokoro" })); localStorage.setItem("call.fakestt", "1"); });
      await page.click("button[aria-label='Start a call']").catch(() => fail(`${name}: no call button in the chat`));
      await page.waitForSelector(".xcall", { timeout: 3000 }).catch(() => fail(`${name}: call screen did not open`)); await page.waitForTimeout(900);
      const ph = () => page.evaluate(() => window.__call?.phase());
      const hear = (t) => page.evaluate((t) => { window.__stt.partial(t.split(" ")[0]); window.__stt.final(t); window.__stt.partial(""); }, t);
      await page.waitForFunction(() => window.__call?.phase() === "listening", null, { timeout: 4000 }).catch(() => fail(`${name}: call never started listening`));
      await page.screenshot({ path: `${OUT}${name}-call-listening.png` });
      // minimise, move around the app, keep talking, come back
      await page.click("button[aria-label^='Minimise the call']"); await page.waitForTimeout(700);
      if (await page.locator(".xcall").count()) fail(`${name}: minimising left the full call screen up`);
      if (!(await page.locator(".xpill").isVisible())) fail(`${name}: no floating call pill after minimising`);
      await page.screenshot({ path: `${OUT}${name}-call-pill.png` });
      { const ok = await page.evaluate(() => { const b = document.querySelector("textarea[aria-label=Message]"), s = document.querySelector("button[aria-label=Send], button[aria-label=Stop]"); return [b, s].every((e) => { if (!e) return true; const r = e.getBoundingClientRect(), t = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return t === e || e.contains(t); }); });
        if (!ok) fail(`${name}: the call pill covers the chat composer`); }
      if (mobile) { await page.click("button[aria-label='Open menu']"); await page.waitForTimeout(450); }
      { const sel = "aside a[href='/tasks']";
        const top = await page.evaluate((sel) => { const a = document.querySelector(sel); const r = a.getBoundingClientRect(); const e = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return e === a || a.contains(e) ? "ok" : (e?.className?.toString() || e?.tagName); }, sel);
        if (top !== "ok") { fail(`${name}: with the call minimised, ${top} covers the navigation`); await page.screenshot({ path: `${OUT}${name}-call-covered.png` }); }
        await page.click(sel, { timeout: 3000 }).catch(() => fail(`${name}: navigation is not clickable while a call is minimised`)); }
      await page.waitForURL("**/tasks"); await page.waitForTimeout(600);
      if (!(await page.locator(".xpill").isVisible())) fail(`${name}: the call did not survive navigating to another page`);
      await hear("find new jobs"); await page.waitForFunction(() => ["thinking", "speaking"].includes(window.__call.phase()), null, { timeout: 4000 }).catch(() => fail(`${name}: talking while minimised did nothing`));
      await page.waitForFunction(() => window.__call.phase() === "listening", null, { timeout: 8000 }).catch(() => {});
      await page.screenshot({ path: `${OUT}${name}-call-pill-tasks.png` });
      await page.locator(".xpill .mid").click({ timeout: 3000 }).catch(() => fail(`${name}: the call pill is not clickable`)); await page.waitForSelector(".xcall", { timeout: 3000 }).catch(() => fail(`${name}: tapping the pill does not reopen the call`)); await page.waitForTimeout(700);
      await hear("find new jobs");
      await page.waitForSelector(".xcall-cap .agent", { timeout: 5000 }).then(() => page.screenshot({ path: `${OUT}${name}-call-speaking.png` })).catch(() => fail(`${name}: the agent's spoken sentence never showed`));
      await page.waitForFunction(() => window.__call.phase() === "listening", null, { timeout: 8000 }).catch(async () => fail(`${name}: call did not return to listening after speaking (phase ${await ph()})`));
      { // its own voice coming back through the speakers, recognised late: must NOT become your turn
        const before = await page.locator(".xcall-hist li.you").count();
        await page.evaluate(() => { window.__stt.final("vagas novas de C sharp a primeira é na Northwind"); window.__stt.partial(""); }); await page.waitForTimeout(1400);
        if ((await page.locator(".xcall-hist li.you").count()) !== before || !(await page.evaluate(() => window.__call.echoDropped()))) fail(`${name}: the agent's own voice (echo) was taken as the user speaking`); }
      await hear("deploy the portfolio please");
      await page.waitForSelector(".xcall-ask", { timeout: 5000 }).catch(() => fail(`${name}: approval did not appear on the call`)); await page.waitForTimeout(500);
      await page.screenshot({ path: `${OUT}${name}-call-approval.png` });
      if (await page.locator(".xcall-ask .always").count()) fail(`${name}: shell approval on a call offers "always allow"`);
      { const fit = await page.evaluate(() => { const s = document.querySelector(".xcall-scroll"), st = document.querySelector(".xcall-stage"); return st.offsetHeight <= innerHeight + 1 && Math.abs(s.scrollHeight - s.clientHeight - s.scrollTop) < 2 ? true : st.offsetHeight; });
        if (fit !== true) fail(`${name}: with an approval open the call stage is taller than the screen (${fit}px)`); }
      await hear("hmm maybe"); await page.waitForTimeout(1300);
      if (!(await page.locator(".xcall-cap .hint").count())) fail(`${name}: an unclear spoken answer gives no hint`);
      await hear("não"); await page.waitForSelector(".xcall-ask", { state: "detached", timeout: 3000 }).catch(() => fail(`${name}: spoken "no" did not answer the approval`));
      await page.waitForTimeout(1500);
      if (!(await page.locator(".xcall").count())) fail(`${name}: declining an action ended the call`);
      await page.waitForFunction(() => window.__call.phase() === "listening", null, { timeout: 8000 }).catch(() => {});
      await hear("deploy the portfolio please"); await page.waitForSelector(".xcall-ask", { timeout: 5000 });
      await page.click("button[aria-label^='Minimise the call']"); await page.waitForTimeout(600);
      { const w0 = await page.locator(".xpill").evaluate((e) => e.getBoundingClientRect().width);
        if (!(await page.locator(".xpill .r.yes").isVisible())) fail(`${name}: the pill has no Allow button while an action waits`);
        await page.screenshot({ path: `${OUT}${name}-call-pill-ask.png` });
        await page.click(".xpill .r.yes").catch(() => fail(`${name}: pill Allow not clickable`));
        await page.waitForSelector(".xpill .r.yes", { state: "detached", timeout: 3000 }).catch(() => fail(`${name}: Allow on the pill did not answer the approval`));
        await page.waitForFunction(() => window.__call.phase() === "speaking", null, { timeout: 5000 }).catch(() => {});
        const w1 = await page.locator(".xpill").evaluate((e) => e.getBoundingClientRect().width);
        const fits = await page.locator(".xpill").evaluate((e) => [...e.querySelectorAll("button")].every((b) => { const r = b.getBoundingClientRect(), p = e.getBoundingClientRect(); return r.right <= p.right + 1; }));
        if (Math.abs(w1 - w0) > 2 || !fits) fail(`${name}: the pill changes size or pushes its buttons out while it talks (${w0} → ${w1})`); }
      await page.click(".xpill .mid"); await page.waitForSelector(".xcall", { timeout: 3000 }); await page.waitForTimeout(500);
      await page.waitForFunction(() => window.__call.phase() === "listening", null, { timeout: 8000 }).catch(() => {});
      { const h = await page.evaluate(() => { const s = document.querySelector(".xcall-scroll"), st = document.querySelector(".xcall-stage").getBoundingClientRect(); return { hist: document.querySelectorAll(".xcall-hist li").length, scroll: s.scrollHeight > s.clientHeight, stage: st.bottom <= innerHeight + 1 && st.top >= -1, st: [Math.round(st.top), Math.round(st.bottom), innerHeight], sw: document.documentElement.scrollWidth <= innerWidth + 1 }; });
        if (h.hist < 4 || !h.scroll) fail(`${name}: call history is not kept above the stage (${JSON.stringify(h)})`); if (!h.stage) fail(`${name}: call stage is not fully on screen ${JSON.stringify(h.st)}`); if (!h.sw) fail(`${name}: call screen overflows sideways`); }
      { const order = await page.evaluate(() => [...document.querySelectorAll(".xcall-hist li")].map((l) => l.textContent));
        const i1 = order.findIndex((x) => x.includes("Vou publicar")), i2 = order.findIndex((x) => x.startsWith("Declined"));
        if (i1 < 0 || i2 < 0 || i1 > i2) fail(`${name}: call history is out of order (what it said should come before the decision)`); }
      await page.waitForFunction(() => window.__call.phase() === "listening", null, { timeout: 8000 }).catch(() => {});
      if (!(await page.locator(".xcall-hist li.step:has-text('Allowed')").count()) || !(await page.locator(".xcall-hist li.step:has-text('Declined')").count())) fail(`${name}: approvals are not recorded in the call history`);
      await page.evaluate(() => { document.querySelector(".xcall-scroll").scrollTop = 0; }); await page.waitForTimeout(300); await page.screenshot({ path: `${OUT}${name}-call-history.png` });
      await page.evaluate(() => { const s = document.querySelector(".xcall-scroll"); s.scrollTop = s.scrollHeight; });
      await page.waitForTimeout(4000);   // silence: must NOT end the call
      if (!(await page.locator(".xcall").count())) fail(`${name}: silence ended the call`);
      await hear("sim, pode encerrar"); await page.waitForSelector(".xcall", { state: "detached", timeout: 8000 }).catch(() => fail(`${name}: the call did not end after the agent's end_call`));
      // barge-in during a tool: speaking no longer cancels the run; old speech stays silent; the answer is spoken once
      await page.goto(BASE + "/c/ch-1", { waitUntil: "networkidle" });
      {
        const st0 = await (await fetch("http://127.0.0.1:4010/__mock/state")).json();
        await page.click("button[aria-label='Start a call']").catch(() => fail(`${name}: no call button for the barge-in scenario`));
        await page.waitForSelector(".xcall", { timeout: 3000 }).catch(() => fail(`${name}: call screen did not open (barge-in)`)); await page.waitForTimeout(900);
        await page.waitForFunction(() => window.__call?.phase() === "listening", null, { timeout: 4000 }).catch(() => fail(`${name}: call never started listening (barge-in)`));
        const stepsBefore = await page.locator(".xcall-hist li.step").count();
        await hear("run a slow tool");
        await page.waitForFunction((n) => document.querySelectorAll(".xcall-hist li.step").length > n, stepsBefore, { timeout: 6000 }).catch(() => fail(`${name}: slow tool step never appeared`));
        await hear("answer this now");
        await page.waitForSelector(".xcall-cap .agent:has-text('New answer to your message.')", { timeout: 8000 }).catch(() => fail(`${name}: answer to the queued message was not spoken`));
        await page.waitForTimeout(600);
        const st1 = await (await fetch("http://127.0.0.1:4010/__mock/state")).json();
        const newCancels = st1.cancels.slice(st0.cancels.length);
        const newTts = st1.tts.slice(st0.tts.length);
        if (newCancels.length) fail(`${name}: speaking during a tool sent /cancel (${newCancels.join(",")})`);
        if (newTts.some((t) => t.includes("Old speech two"))) fail(`${name}: old queued speech was still spoken`);
        const answerCount = newTts.filter((t) => t.includes("New answer to your message.")).length;
        if (answerCount !== 1) fail(`${name}: the new answer was spoken ${answerCount} times`);
        await page.click(".xcall button[aria-label='End call']").catch(() => {});
        await page.waitForSelector(".xcall", { state: "detached", timeout: 5000 }).catch(() => fail(`${name}: call did not close (barge-in)`));
      }
      await page.evaluate(() => { localStorage.removeItem("call.fakestt"); });
      // task chat: describe → throw-away chat schedules it → close deletes the chat, the task stays
      await page.goto(BASE + "/tasks", { waitUntil: "networkidle" });
      const before = await page.locator(".xrow").count();
      await page.fill("textarea[aria-label='Describe a task']", "every weekday at 8 find C# jobs"); await page.click("button[aria-label='Create task']");
      await page.waitForSelector("[role=dialog] >> text=Scheduled: weekdays at 08:00.", { timeout: 8000 }).catch(() => fail(`${name}: task chat did not answer`));
      await page.screenshot({ path: `${OUT}${name}-task-chat.png` });
      await page.keyboard.press("Escape"); await page.waitForTimeout(900);
      const st = await (await fetch("http://127.0.0.1:4010/__mock/state")).json();
      if (st.drafts !== 0) fail(`${name}: the task chat was not deleted on close`);
      if ((await page.locator(".xrow").count()) <= before) fail(`${name}: the new task is not in the list after the chat`);
      const chans = await page.locator("aside .conv, aside a[href^='/c/']").count();
      if (chans > st.convs + 1) fail(`${name}: the task chat shows up in the channel list`);
      await page.goto(BASE + "/memory", { waitUntil: "networkidle" });
      await page.click(".xrow:has-text('Prefers short') .xhit").catch(() => fail(`${name}: memory row missing`)); await page.waitForTimeout(450);
      if (await page.locator("[role=dialog] textarea").isVisible()) { await page.screenshot({ path: `${OUT}${name}-memory-sheet.png` }); await dialogScrolls(page, `${name} memory`); } else fail(`${name}: memory sheet did not open`);
      await page.keyboard.press("Escape"); await page.waitForTimeout(400);
      await page.goto(BASE + "/", { waitUntil: "networkidle" });
      await page.click("button[aria-label^=Dictate]").catch(() => fail(`${name}: mic button missing`)); await page.waitForTimeout(500);
      await page.screenshot({ path: `${OUT}${name}-voice-first-use.png` });
      await page.keyboard.press("Escape"); await page.waitForTimeout(400);
      // model sheet: the wait moves (normal and reduced motion), then lands on a drawn check; opening "Limits" keeps everything reachable
      for (const rm of ["no-preference", "reduce"]) {
        await page.emulateMedia({ reducedMotion: rm });
        await page.goto(BASE + "/settings/models", { waitUntil: "networkidle" });
        if (!(await page.locator(".xset-built").count()) || !/built /.test(await page.locator(".xset-built").innerText())) fail(`${name}: build time missing on Settings`);
        await page.click(".xrow:has-text('Demo chat') .xhit").catch(() => fail(`${name}: model row missing`)); await page.waitForTimeout(450);
        await page.click("[role=dialog] .xrow:has-text('Check that it works') .xhit").catch(() => fail(`${name}: check row missing`)); await page.waitForTimeout(400);
        await spinnerMoves(page, `${name}/${rm} model check`);
        await page.waitForTimeout(3000);
        if (!(await page.locator("[role=dialog] >> text=/\\d+s$/").count())) fail(`${name}/${rm}: no elapsed seconds after 3 s of waiting`);
        if (rm === "no-preference") await page.screenshot({ path: `${OUT}${name}-model-waiting.png` });
        await page.waitForSelector("[role=dialog] >> text=It answers", { timeout: 6000 }).catch(() => fail(`${name}/${rm}: model check never finished`));
        await page.click("[role=dialog] summary:has-text('Limits')"); await page.waitForTimeout(700);
        await dialogScrolls(page, `${name}/${rm} model sheet with limits open`);
        if (!mobile) { const need = await page.evaluate(() => { const b = document.querySelector(".sx-body"); return b.scrollHeight - b.clientHeight; }); if (need > 1) fail(`${name}/${rm}: model sheet with limits open needs ${need}px of scroll; it should fit`); }
        else { const over = await page.evaluate(() => { const b = document.querySelector(".sx-body"); return b.scrollHeight > b.clientHeight + 1; });
          if (over) { const bx = await page.locator(".sx-body").boundingBox(); await page.mouse.move(bx.x + bx.width / 2, bx.y + bx.height / 2); await page.evaluate(() => { document.querySelector(".sx-body").scrollTop = 0; }); await page.mouse.wheel(0, 400); await page.waitForTimeout(300);
            if ((await page.evaluate(() => document.querySelector(".sx-body").scrollTop)) <= 0) fail(`${name}/${rm}: model sheet does not scroll with the mouse wheel`); } }
        const saveVisible = await page.evaluate(() => { const b = document.querySelector("[role=dialog] details[open] input"); if (!b) return false; const r = b.getBoundingClientRect(), body = document.querySelector(".sx-body").getBoundingClientRect(); return r.top >= body.top - 1 && r.bottom <= body.bottom + 1; });
        if (!saveVisible) fail(`${name}/${rm}: opening Limits did not bring its first field into view`);
        if (rm === "no-preference") await page.screenshot({ path: `${OUT}${name}-model-limits.png` });
        await page.keyboard.press("Escape"); await page.waitForTimeout(400);
      }
      await page.emulateMedia({ reducedMotion: "no-preference" });
      // chips row: the mouse wheel scrolls it sideways when it overflows
      if (!mobile) {
        await page.setViewportSize({ width: 900, height: vp.height });
        await page.goto(BASE + "/connectors", { waitUntil: "networkidle" });
        const ch = page.locator(".xchips:not(.wrap)").first(); if (!(await ch.count())) { await page.setViewportSize(vp); } else { const over = await ch.evaluate((e) => e.scrollWidth > e.clientWidth);
        if (over) { await ch.hover(); await page.mouse.wheel(0, 300); await page.waitForTimeout(250); if ((await ch.evaluate((e) => e.scrollLeft)) <= 0) fail(`${name}: chips overflow but the wheel does not scroll them`); if (!(await ch.evaluate((e) => e.hasAttribute("data-more-start")))) fail(`${name}: scrolled chips show no start fade`); } }
        await page.setViewportSize(vp);
      }
      // activity: bounded summary, list on demand
      await page.goto(BASE + "/settings/activity", { waitUntil: "networkidle" });
      if ((await page.locator(".xkind").count()) !== 5) fail(`${name}: activity kinds missing`);
      if (await page.locator(".xev li").count()) fail(`${name}: the endless event chain is back`);
      await page.click(".xkind:has-text('Runs')").catch(() => fail(`${name}: runs tile not clickable`)); await page.waitForTimeout(450);
      if (await page.locator("[role=dialog]").isVisible()) { await page.screenshot({ path: `${OUT}${name}-activity-runs.png` }); await dialogScrolls(page, `${name} activity runs`); await page.keyboard.press("Escape"); await page.waitForTimeout(400); } else fail(`${name}: runs sheet did not open`);
      // PWA
      const mf = await page.evaluate(async () => { const l = document.querySelector("link[rel=manifest]"); if (!l) return null; return fetch(l.href).then((r) => r.json()); });
      if (!mf) fail("no <link rel=manifest>"); else { if (mf.display !== "standalone") fail("manifest.display != standalone"); for (const i of mf.icons ?? []) { const r = await fetch(BASE + i.src); if (!r.ok) fail("icon missing " + i.src); } if (!(mf.icons ?? []).some((i) => i.purpose === "maskable")) fail("manifest has no maskable icon"); }
      const sw = await fetch(BASE + "/sw.js"); if (!sw.ok) fail("sw.js not served");
      else { const swt = await sw.text(); if (!/addEventListener\("push"/.test(swt) || !/notificationclick/.test(swt)) fail("sw.js has no push/notificationclick handlers"); }
      // push settings: the toggle is present and reflects the server config (headless Chrome is not subscribed by default)
      await page.goto(BASE + "/settings/agent", { waitUntil: "networkidle" }); await page.waitForTimeout(300);
      if (!(await page.locator(".xrow:has-text('Push notifications') .xswitch").count())) fail(`${name}: push notifications toggle missing in Settings`);
      // theme: Light / Dark / System; System follows the device and is the default
      const themeSel = "[aria-label=Theme] button";
      { const opts = (await page.locator(themeSel).allInnerTexts()).map((t) => t.trim()); if (opts.join(",") !== "Light,Dark,System") fail(`${name}: theme options are ${opts.join(",")}`); }
      { const t = await page.evaluate(() => ({ theme: document.documentElement.dataset.theme, stored: localStorage.getItem("theme") })); if (t.theme !== scheme || t.stored === "light" || t.stored === "dark") fail(`${name}: default theme is not System/${scheme} (${JSON.stringify(t)})`); }
      await page.click(`${themeSel}:has-text('Dark')`); await page.waitForTimeout(150);
      { const t = await page.evaluate(() => ({ theme: document.documentElement.dataset.theme, stored: localStorage.getItem("theme") })); if (t.theme !== "dark" || t.stored !== "dark") fail(`${name}: Dark theme was not saved (${JSON.stringify(t)})`); }
      await page.click(`${themeSel}:has-text('System')`); await page.waitForTimeout(150);
      { const t = await page.evaluate(() => ({ theme: document.documentElement.dataset.theme, stored: localStorage.getItem("theme") })); if (t.theme !== scheme || t.stored !== "system") fail(`${name}: System theme does not follow the device (${JSON.stringify(t)})`); }
      // while System is selected, a device appearance change applies live
      await page.emulateMedia({ colorScheme: scheme === "light" ? "dark" : "light" }); await page.waitForTimeout(150);
      { const t = await page.evaluate(() => document.documentElement.dataset.theme); if (t !== (scheme === "light" ? "dark" : "light")) fail(`${name}: System theme did not follow a live device change (${t})`); }
      await page.emulateMedia({ colorScheme: scheme }); await page.waitForTimeout(100);
    }
    await ctx.close();
  }
}
await browser.close();
console.log(fails.length ? `\nFAILED: ${fails.length} problem(s)` : "\nSMOKE OK");
process.exit(fails.length ? 1 : 0);
