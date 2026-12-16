// Renders banner.html to ../../../docs/assets/banner-{dark,light}.png (2x). Usage: node tools/readme/banner.mjs
import { createRequire } from "node:module";
import http from "node:http"; import { readFileSync } from "node:fs"; import { extname, join } from "node:path";
const require = createRequire(import.meta.url);
let chromium; for (const m of ["playwright-core", "playwright"]) { try { ({ chromium } = require(m)); break; } catch { /* */ } }
const dir = new URL(".", import.meta.url).pathname, OUT = new URL("../../../docs/assets/", import.meta.url).pathname;
const srv = http.createServer((q, r) => { try { const f = join(dir, q.url.split("#")[0].split("?")[0]); const body = readFileSync(f); r.writeHead(200, { "content-type": extname(f) === ".js" ? "text/javascript" : "text/html" }); r.end(body); } catch { r.writeHead(404); r.end(); } }).listen(4777);
const b = await chromium.launch({ executablePath: process.env.CHROME_PATH ?? "/usr/bin/google-chrome", args: ["--no-sandbox"] });
const p = await b.newPage({ viewport: { width: 1280, height: 400 }, deviceScaleFactor: 2 });
for (const t of ["dark", "light"]) { await p.goto(`http://127.0.0.1:4777/banner.html#${t}`); await p.reload(); await p.waitForTimeout(400); await p.screenshot({ path: `${OUT}banner-${t}.png` }); }
await b.close(); srv.close();
