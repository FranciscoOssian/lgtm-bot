#!/usr/bin/env node
/** Download the live contract from a running backend into ../docs/api/openapi.v1.json (keeps the old one as .previous.json).
 *    BACKEND_URL / BACKEND_API_KEY come from the environment or .env.local.   npm run api:pull
 *  (The backend can also write the snapshot offline: `python back/scripts/export_openapi.py`.) */
import { copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";

const env = (k, d) => {
  if (process.env[k]) return process.env[k];
  for (const f of [".env.local", ".env"]) if (existsSync(f)) { const m = readFileSync(f, "utf8").match(new RegExp(`^${k}=(.+)$`, "m")); if (m) return m[1].trim(); }
  return d;
};
const base = env("BACKEND_URL", "http://127.0.0.1:8000").replace(/\/+$/, "");
const key = env("BACKEND_API_KEY", "");
const out = "../docs/api/openapi.v1.json";
const res = await fetch(`${base}/api/openapi.json`, { headers: { "X-API-Key": key } }).catch((e) => { console.error(`Could not reach ${base}: ${e.message}`); process.exit(1); });
if (!res.ok) { console.error(`${base}/api/openapi.json -> HTTP ${res.status}${res.status === 401 ? " (wrong BACKEND_API_KEY?)" : ""}`); process.exit(1); }
const sortKeys = (v) => Array.isArray(v) ? v.map(sortKeys) : v && typeof v === "object" ? Object.fromEntries(Object.keys(v).sort().map((k) => [k, sortKeys(v[k])])) : v;
const spec = JSON.stringify(sortKeys(await res.json()), null, 2); // same ordering as back/scripts/export_openapi.py
mkdirSync("../docs/api", { recursive: true });
const prev = existsSync(out) ? readFileSync(out, "utf8") : null;
if (prev && prev !== spec + "\n") copyFileSync(out, "../docs/api/openapi.v1.previous.json");
writeFileSync(out, spec + "\n");
console.log(`Saved ${out}. Compare: npm run api:diff`);
