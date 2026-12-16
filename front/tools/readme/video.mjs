// Films video.html (needs plates/: node tools/readme/plates.mjs) frame by frame (deterministic render(t)) → JPEG frames → MP4. Usage: node tools/readme/video.mjs [out.mp4] [--stills 1.5,4.8,...]
import { createRequire } from "node:module"; import http from "node:http"; import { readFileSync, writeFileSync, mkdirSync, rmSync } from "node:fs"; import { extname, join } from "node:path"; import { execFileSync } from "node:child_process";
const require = createRequire(import.meta.url);
let chromium; for (const m of ["playwright-core", "playwright"]) { try { ({ chromium } = require(m)); break; } catch { /* */ } }
const dir = new URL(".", import.meta.url).pathname;
const args = process.argv.slice(2), stillsArg = args.indexOf("--stills"), out = args[0] && !args[0].startsWith("--") ? args[0] : "/tmp/lgtm-bot.mp4";
const srv = http.createServer((q, r) => { try { const f = join(dir, q.url.split("?")[0]); const b = readFileSync(f); r.writeHead(200, { "content-type": { ".js": "text/javascript", ".png": "image/png", ".json": "application/json" }[extname(f)] ?? "text/html" }); r.end(b); } catch { r.writeHead(404); r.end(); } }).listen(4778);
const b = await chromium.launch({ executablePath: process.env.CHROME_PATH ?? "/usr/bin/google-chrome", args: ["--no-sandbox", "--font-render-hinting=none"] });
const p = await b.newPage({ viewport: { width: 1920, height: 1080 } });
await p.goto("http://127.0.0.1:4778/video.html"); await p.waitForFunction(() => window.ready, null, { timeout: 120000 });
writeFileSync(join(dir, "events.json"), JSON.stringify({ dur: await p.evaluate(() => window.DUR), scenes: await p.evaluate(() => window.SCENES), events: await p.evaluate(() => window.EVENTS) }));
if (stillsArg >= 0) {
  for (const t of args[stillsArg + 1].split(",").map(Number)) { await p.evaluate((t) => window.render(t), t); await p.screenshot({ path: `/tmp/still-${t}.jpg`, type: "jpeg", quality: 92 }); }
} else {
  const FPS = 30, N = Math.round((await p.evaluate(() => window.DUR)) * FPS), tmp = "/tmp/vframes"; rmSync(tmp, { recursive: true, force: true }); mkdirSync(tmp);
  for (let i = 0; i < N; i++) { await p.evaluate((t) => window.render(t), i / FPS); await p.screenshot({ path: `${tmp}/${String(i).padStart(5, "0")}.jpg`, type: "jpeg", quality: 92 }); if (i % 150 === 0) console.log("frame", i, "/", N); }
  execFileSync("ffmpeg", ["-y", "-v", "error", "-framerate", String(FPS), "-i", `${tmp}/%05d.jpg`, "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out + ".tmp.mp4"]);
  execFileSync("mv", [out + ".tmp.mp4", out]); console.log("wrote", out);
}
await b.close(); srv.close();
